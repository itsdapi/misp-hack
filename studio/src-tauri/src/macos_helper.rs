//! macOS elevated hardware job launcher.
//!
//! Apple's authorization dialog cannot reliably hand USB devices to the
//! helper. Start the helper with `sudo` inside an Apple Terminal window and
//! wait for its exit status before reporting completion.

use std::fs::{self, File, OpenOptions};
use std::io::{Read, Seek, SeekFrom, Write};
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use crate::HARDWARE_JOB_TIMEOUT_MS;

const POLL_INTERVAL: Duration = Duration::from_millis(500);
const WINDOW_CHECK_INTERVAL: Duration = Duration::from_secs(2);
const MAX_LOG_TAIL: u64 = 8192;

const OPEN_WINDOW_SCRIPT: &str = r#"on run argv
  set commandText to item 1 of argv
  tell application "Terminal"
    activate
    set t to do script commandText
    set ttyName to tty of t
    repeat with w in windows
      if tty of selected tab of w is ttyName then return ((id of w) as text) & linefeed & ttyName
    end repeat
    error "Cannot identify the hardware terminal window"
  end tell
end run"#;

const CHECK_WINDOW_SCRIPT: &str = r#"on run argv
  set wid to (item 1 of argv) as integer
  set targetTTY to item 2 of argv
  tell application "Terminal"
    if not (exists window id wid) then return "gone"
    set w to window id wid
    repeat with currentTab in tabs of w
      if tty of currentTab is targetTTY then return "alive"
    end repeat
    return "gone"
  end tell
end run"#;

const CLOSE_WINDOW_SCRIPT: &str = r#"on run argv
  set wid to (item 1 of argv) as integer
  set targetTTY to item 2 of argv
  tell application "Terminal"
    repeat 20 times
      if not (exists window id wid) then return "gone"
      set w to window id wid
      if (count of tabs of w) is not 1 then return "foreign"
      if tty of selected tab of w is not targetTTY then return "foreign"
      if not busy of selected tab of w then
        close w
        return "closed"
      end if
      delay 0.25
    end repeat
    return "busy"
  end tell
end run"#;

/// Quote one argument for a POSIX shell. Single quotes disable every form of
/// expansion, and embedded single quotes are closed, escaped, and reopened.
fn shell_quote(value: &str) -> String {
    let mut quoted = String::with_capacity(value.len() + 2);
    quoted.push('\'');
    for ch in value.chars() {
        if ch == '\'' {
            quoted.push_str("'\\''");
        } else {
            quoted.push(ch);
        }
    }
    quoted.push('\'');
    quoted
}

struct LaunchScript {
    cwd: String,
    command: Vec<String>,
    status_file: String,
    rc_file: String,
    term_log: String,
}

fn render_script(spec: &LaunchScript) -> String {
    let command = spec
        .command
        .iter()
        .map(|argument| shell_quote(argument))
        .collect::<Vec<_>>()
        .join(" ");
    let cwd = shell_quote(&spec.cwd);
    let status_file = shell_quote(&spec.status_file);
    let rc_file = shell_quote(&spec.rc_file);
    let term_log = shell_quote(&spec.term_log);
    format!(
        "#!/bin/sh\nset -u\nstatus_file={status_file}\nrc_file={rc_file}\nterm_log={term_log}\nwrite_status() {{\n  printf '%s\\n' \"$1\" > \"$status_file.tmp\"\n  /bin/mv -f -- \"$status_file.tmp\" \"$status_file\"\n}}\non_interrupt() {{\n  write_status 130\n  exit 130\n}}\ntrap on_interrupt INT TERM\n: > \"$term_log\"\n(\n  cd -- {cwd} || {{\n    printf '%s\\n' 125 > \"$rc_file\"\n    exit 125\n  }}\n  /usr/bin/sudo -- {command}\n  rc=$?\n  printf '%s\\n' \"$rc\" > \"$rc_file\"\n) 2>&1 | /usr/bin/tee -a \"$term_log\"\nrc=$(/bin/cat \"$rc_file\" 2>/dev/null)\ncase \"$rc\" in\n  ''|*[!0-9]*) rc=1 ;;\nesac\nwrite_status \"$rc\"\nexit \"$rc\"\n"
    )
}

fn build_dev_command(root: &str, python: &str, job: &str) -> Vec<String> {
    vec![
        "/usr/bin/env".into(),
        format!("MISP_ROOT={root}"),
        "PYTHONUTF8=1".into(),
        "PYTHONIOENCODING=utf-8".into(),
        python.into(),
        "-m".into(),
        "misp.hardware_helper".into(),
        job.into(),
    ]
}

fn build_release_command(helper: &str, job: &str) -> Vec<String> {
    vec![
        "/usr/bin/env".into(),
        "PYTHONUTF8=1".into(),
        "PYTHONIOENCODING=utf-8".into(),
        helper.into(),
        job.into(),
    ]
}

fn is_executable_file(path: &Path) -> bool {
    fs::metadata(path)
        .map(|metadata| metadata.is_file() && metadata.permissions().mode() & 0o111 != 0)
        .unwrap_or(false)
}

fn resolve_python(raw: &str, root: &Path) -> Result<String, String> {
    if raw.is_empty() {
        return Err("MISP_PYTHON is empty".into());
    }
    let path = Path::new(raw);
    if path.is_absolute() {
        return Ok(raw.to_string());
    }
    if raw.contains('/') {
        return root
            .join(path)
            .to_str()
            .map(str::to_owned)
            .ok_or_else(|| "resolved Python path is not valid UTF-8".into());
    }
    if let Some(paths) = std::env::var_os("PATH") {
        for directory in std::env::split_paths(&paths) {
            let candidate = directory.join(path);
            if is_executable_file(&candidate) {
                return candidate
                    .to_str()
                    .map(str::to_owned)
                    .ok_or_else(|| "resolved Python path is not valid UTF-8".into());
            }
        }
    }
    Ok(raw.to_string())
}

fn prepare_invocation(job: &Path) -> Result<(PathBuf, Vec<String>), (String, &'static str)> {
    let job_text = job
        .to_str()
        .ok_or_else(|| ("Job path is not valid UTF-8.".to_string(), "invalid_job"))?;
    if cfg!(debug_assertions) {
        let python_raw = match std::env::var_os("MISP_PYTHON") {
            Some(value) => value
                .to_str()
                .ok_or_else(|| ("MISP_PYTHON is not valid UTF-8.".to_string(), "helper_missing"))?
                .to_string(),
            None => "python".to_string(),
        };
        let root_os = std::env::var_os("MISP_ROOT")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../.."));
        let root = root_os.canonicalize().unwrap_or(root_os);
        if !root.join("misp").join("hardware_helper.py").is_file() {
            return Err((
                format!(
                    "Python hardware helper not found under {} (set MISP_ROOT).",
                    root.display()
                ),
                "helper_missing",
            ));
        }
        let root_text = root.to_str().ok_or_else(|| {
            ("MISP_ROOT is not valid UTF-8.".to_string(), "helper_missing")
        })?;
        let python = resolve_python(&python_raw, &root).map_err(|message| (message, "helper_missing"))?;
        return Ok((root.clone(), build_dev_command(root_text, &python, job_text)));
    }

    let executable = std::env::current_exe()
        .map_err(|error| (format!("cannot locate executable: {error}"), "launch_failed"))?;
    let directory = executable.parent().ok_or_else(|| {
        ("cannot locate executable directory".to_string(), "launch_failed")
    })?;
    let helper = directory.join("misp-hardware-helper");
    if !is_executable_file(&helper) {
        return Err((
            format!(
                "Bundled hardware helper not found or not executable next to the executable ({}).",
                helper.display()
            ),
            "helper_missing",
        ));
    }
    let helper_text = helper
        .to_str()
        .ok_or_else(|| ("Bundled hardware helper path is not valid UTF-8.".to_string(), "helper_missing"))?;
    Ok((directory.to_path_buf(), build_release_command(helper_text, job_text)))
}

fn random_token() -> String {
    let mut bytes = [0u8; 12];
    if let Ok(mut file) = File::open("/dev/urandom") {
        if file.read_exact(&mut bytes).is_ok() {
            let mut token = String::with_capacity(bytes.len() * 2);
            for byte in bytes {
                token.push_str(&format!("{byte:02x}"));
            }
            return token;
        }
    }
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_nanos())
        .unwrap_or(0);
    format!("{:x}{:x}", std::process::id(), nanos)
}

fn create_launch_dir() -> Result<PathBuf, String> {
    let base = if Path::new("/private/tmp").is_dir() {
        PathBuf::from("/private/tmp")
    } else {
        std::env::temp_dir()
    };
    if base.to_str().is_none() {
        return Err("temporary directory path is not valid UTF-8".into());
    }
    for _ in 0..16 {
        let directory = base.join(format!("misp-hw-{}", random_token()));
        match fs::DirBuilder::new().mode(0o700).create(&directory) {
            Ok(()) => return Ok(directory),
            Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(format!("cannot create private launcher directory: {error}")),
        }
    }
    Err("cannot create private launcher directory".into())
}

struct LaunchFiles {
    directory: PathBuf,
    keep: bool,
}

impl LaunchFiles {
    fn new(directory: PathBuf) -> Self {
        Self { directory, keep: false }
    }

    fn path(&self, name: &str) -> String {
        self.directory.join(name).to_string_lossy().into_owned()
    }
}

impl Drop for LaunchFiles {
    fn drop(&mut self) {
        if !self.keep {
            let _ = fs::remove_dir_all(&self.directory);
        }
    }
}

fn write_launch_script(files: &LaunchFiles, script: &str) -> Result<PathBuf, String> {
    let path = files.directory.join("launch.sh");
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o700)
        .open(&path)
        .map_err(|error| format!("cannot create private launcher script: {error}"))?;
    file.write_all(script.as_bytes())
        .map_err(|error| format!("cannot write private launcher script: {error}"))?;
    file.sync_all()
        .map_err(|error| format!("cannot flush private launcher script: {error}"))?;
    Ok(path)
}

fn run_osascript(script: &str, args: &[&str]) -> Result<String, String> {
    let output = Command::new("/usr/bin/osascript")
        .arg("-e")
        .arg(script)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .output()
        .map_err(|error| format!("cannot run osascript: {error}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        let detail = stderr.trim();
        return Err(if detail.is_empty() {
            format!("osascript failed with {}", output.status)
        } else {
            format!("osascript failed: {detail}")
        });
    }
    Ok(String::from_utf8_lossy(&output.stdout).trim().to_string())
}

fn parse_open_output(output: &str) -> Result<(i64, String), String> {
    let mut lines = output.lines().map(str::trim).filter(|line| !line.is_empty());
    let window = lines
        .next()
        .ok_or_else(|| "Terminal did not return a window id".to_string())?;
    let tty = lines
        .next()
        .ok_or_else(|| "Terminal did not return a TTY".to_string())?;
    if lines.next().is_some() {
        return Err("Terminal returned unexpected output".into());
    }
    let window_id = window
        .parse::<i64>()
        .map_err(|_| "Terminal returned an invalid window id".to_string())?;
    if window_id <= 0 {
        return Err("Terminal returned an invalid window id".into());
    }
    if !tty.starts_with("/dev/tty")
        || tty.chars().any(|ch| ch.is_whitespace() || ch.is_control())
    {
        return Err("Terminal returned an invalid TTY".into());
    }
    Ok((window_id, tty.to_string()))
}

fn open_terminal_window(script_path: &Path) -> Result<(i64, String), String> {
    let script_text = script_path
        .to_str()
        .ok_or_else(|| "launcher script path is not valid UTF-8".to_string())?;
    let command = format!("/bin/sh {}", shell_quote(script_text));
    let output = run_osascript(OPEN_WINDOW_SCRIPT, &[&command])?;
    parse_open_output(&output)
}

enum WindowState {
    Alive,
    Gone,
}

fn window_state(window_id: i64, tty: &str) -> Result<WindowState, String> {
    let window = window_id.to_string();
    let output = run_osascript(CHECK_WINDOW_SCRIPT, &[&window, tty])?;
    match output.as_str() {
        "alive" => Ok(WindowState::Alive),
        "gone" | "foreign" => Ok(WindowState::Gone),
        _ => Err(format!("Terminal returned unexpected window state: {output}")),
    }
}

fn close_terminal_window(window_id: i64, tty: &str) {
    let window = window_id.to_string();
    let _ = run_osascript(CLOSE_WINDOW_SCRIPT, &[&window, tty]);
}

fn read_status(path: &Path) -> Result<Option<i32>, String> {
    let text = match fs::read_to_string(path) {
        Ok(text) => text,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(format!("cannot read launcher status: {error}")),
    };
    let code = text
        .trim()
        .parse::<i32>()
        .map_err(|_| "launcher status is invalid".to_string())?;
    Ok(Some(code))
}

fn read_log_tail(path: &Path) -> String {
    let Ok(mut file) = File::open(path) else {
        return String::new();
    };
    let length = file.metadata().map(|metadata| metadata.len()).unwrap_or(0);
    if length > MAX_LOG_TAIL {
        let _ = file.seek(SeekFrom::Start(length - MAX_LOG_TAIL));
    }
    let mut bytes = Vec::new();
    let _ = file.read_to_end(&mut bytes);
    String::from_utf8_lossy(&bytes).into_owned()
}

fn log_hint(log: &str) -> String {
    let line = log
        .lines()
        .rev()
        .map(str::trim)
        .find(|line| !line.is_empty())
        .unwrap_or("");
    if line.is_empty() {
        return String::new();
    }
    let cleaned: String = line
        .chars()
        .map(|ch| if ch.is_control() { ' ' } else { ch })
        .take(500)
        .collect();
    format!(" Last terminal output: {cleaned}")
}

fn is_sudo_auth_failure(log: &str) -> bool {
    let lower = log.to_ascii_lowercase();
    const MARKERS: &[&str] = &[
        "sorry, try again",
        "incorrect password",
        "no password was provided",
        "password is required",
        "a terminal is required",
        "no tty present",
        "authentication failure",
        "authentication failed",
    ];
    MARKERS.iter().any(|marker| lower.contains(marker))
}

fn is_authorization_failure(log: &str, exit_code: i32, result_exists: bool) -> bool {
    if result_exists {
        return false;
    }
    exit_code == 1 && is_sudo_auth_failure(log)
}

fn append_progress_error(job: &Path, message: &str) {
    let Some(directory) = job.parent() else {
        return;
    };
    let clean: String = message
        .chars()
        .map(|ch| if ch == '\n' || ch == '\r' { ' ' } else { ch })
        .collect();
    if let Ok(mut file) = OpenOptions::new()
        .create(true)
        .append(true)
        .open(directory.join("progress.log"))
    {
        let _ = writeln!(file, "[error] {clean}");
    }
}

fn launch_error(job: &Path, message: String, code: &'static str) -> (String, &'static str) {
    append_progress_error(job, &message);
    (message, code)
}

pub(crate) fn launch_elevated_job(job: &Path) -> Result<i32, (String, &'static str)> {
    let (cwd, command) =
        prepare_invocation(job).map_err(|(message, code)| launch_error(job, message, code))?;
    let directory = create_launch_dir().map_err(|message| launch_error(job, message, "launch_failed"))?;
    let mut files = LaunchFiles::new(directory);
    let status_file = files.path("status");
    let rc_file = files.path("exit-code");
    let term_log = files.path("terminal.log");
    let cwd_text = cwd
        .to_str()
        .ok_or_else(|| launch_error(job, "Working directory is not valid UTF-8.".into(), "launch_failed"))?
        .to_string();
    let spec = LaunchScript {
        cwd: cwd_text,
        command,
        status_file: status_file.clone(),
        rc_file,
        term_log: term_log.clone(),
    };
    let script = render_script(&spec);
    let script_path = write_launch_script(&files, &script)
        .map_err(|message| launch_error(job, message, "launch_failed"))?;
    let (window_id, tty) = open_terminal_window(&script_path).map_err(|error| {
        launch_error(
            job,
            format!("Could not open a Terminal window for the hardware helper: {error}"),
            "launch_failed",
        )
    })?;

    let deadline = Instant::now() + Duration::from_millis(HARDWARE_JOB_TIMEOUT_MS as u64);
    let mut next_window_check = Instant::now() + WINDOW_CHECK_INTERVAL;
    let exit_code = loop {
        match read_status(Path::new(&status_file)) {
            Ok(Some(code)) => break code,
            Ok(None) => {}
            Err(message) => {
                close_terminal_window(window_id, &tty);
                return Err(launch_error(job, message, "launch_failed"));
            }
        }
        if Instant::now() >= deadline {
            files.keep = true;
            return Err(launch_error(
                job,
                format!(
                    "Hardware job timed out after {} minutes; check the device and job log without disconnecting immediately. The Terminal window was left open.",
                    HARDWARE_JOB_TIMEOUT_MS / 60000
                ),
                "timeout",
            ));
        }
        if Instant::now() >= next_window_check {
            match window_state(window_id, &tty) {
                Ok(WindowState::Alive) => {}
                Ok(WindowState::Gone) => {
                    return Err(launch_error(
                        job,
                        "The Terminal window was closed before the hardware job finished. Check the job log and the device state; the operation may have been interrupted.".into(),
                        "window_closed",
                    ));
                }
                // A transient automation error does not imply the helper stopped.
                // Keep polling the exit file and never close a running job.
                Err(_) => {}
            }
            next_window_check = Instant::now() + WINDOW_CHECK_INTERVAL;
        }
        thread::sleep(POLL_INTERVAL);
    };

    let terminal_log = read_log_tail(Path::new(&term_log));
    close_terminal_window(window_id, &tty);
    drop(files);
    let result_exists = job
        .parent()
        .map(|directory| directory.join("result.json").is_file())
        .unwrap_or(false);
    if is_authorization_failure(&terminal_log, exit_code, result_exists) {
        return Err(launch_error(
            job,
            "Administrator authorization failed.".into(),
            "elevation_cancelled",
        ));
    }
    if exit_code == 0 {
        if result_exists {
            return Ok(0);
        }
        return Err(launch_error(
            job,
            format!(
                "Hardware helper exited without writing result.json.{}",
                log_hint(&terminal_log)
            ),
            "launch_failed",
        ));
    }
    if result_exists {
        return Ok(exit_code);
    }
    Err(launch_error(
        job,
        format!(
            "Hardware helper did not complete (exit code {exit_code}).{}",
            log_hint(&terminal_log)
        ),
        "launch_failed",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quotes_shell_arguments() {
        assert_eq!(shell_quote("plain"), "'plain'");
        assert_eq!(shell_quote("with space"), "'with space'");
        assert_eq!(shell_quote("it's"), "'it'\\''s'");
        assert_eq!(shell_quote("double\"quote"), "'double\"quote'");
        assert_eq!(shell_quote("line\nbreak"), "'line\nbreak'");
        assert_eq!(shell_quote(""), "''");
        assert_eq!(
            shell_quote("$(printf INJECTED); `printf TICK`"),
            "'$(printf INJECTED); `printf TICK`'"
        );
    }

    #[test]
    fn shell_quoting_roundtrips_through_sh() {
        let cases = [
            "plain",
            "/tmp/with space/job.json",
            "single'quote",
            "double\"quote",
            "$(printf INJECTED); `printf TICK`",
            "line\nbreak",
            "* ? [abc]",
            "back\\slash",
        ];
        for case in cases {
            let source = format!("printf '%s' {}", shell_quote(case));
            let output = Command::new("/bin/sh").arg("-c").arg(source).output().unwrap();
            assert!(output.status.success());
            assert_eq!(String::from_utf8(output.stdout).unwrap(), case);
        }
    }

    #[test]
    fn builds_dev_and_release_commands() {
        let dev = build_dev_command("/tmp/MISP Root", "/tmp/MISP Root/python", "/tmp/a b/job.json");
        assert_eq!(
            dev,
            vec![
                "/usr/bin/env".to_string(),
                "MISP_ROOT=/tmp/MISP Root".to_string(),
                "PYTHONUTF8=1".to_string(),
                "PYTHONIOENCODING=utf-8".to_string(),
                "/tmp/MISP Root/python".to_string(),
                "-m".to_string(),
                "misp.hardware_helper".to_string(),
                "/tmp/a b/job.json".to_string(),
            ]
        );
        let release = build_release_command(
            "/Applications/MISP Studio.app/Contents/MacOS/misp-hardware-helper",
            "/tmp/a b/job.json",
        );
        assert_eq!(
            release,
            vec![
                "/usr/bin/env".to_string(),
                "PYTHONUTF8=1".to_string(),
                "PYTHONIOENCODING=utf-8".to_string(),
                "/Applications/MISP Studio.app/Contents/MacOS/misp-hardware-helper".to_string(),
                "/tmp/a b/job.json".to_string(),
            ]
        );
    }

    #[test]
    fn renders_script_with_quoted_paths() {
        let root = "/tmp/MISP Root 'quoted'";
        let python = "/tmp/MISP Root 'quoted'/.venv/bin/python";
        let job = "/tmp/user dir/it's $(printf INJECTED); `printf TICK`/job.json";
        let command = build_dev_command(root, python, job);
        let spec = LaunchScript {
            cwd: root.to_string(),
            command: command.clone(),
            status_file: "/private/tmp/misp-hw-test/status".to_string(),
            rc_file: "/private/tmp/misp-hw-test/exit-code".to_string(),
            term_log: "/private/tmp/misp-hw-test/terminal.log".to_string(),
        };
        let script = render_script(&spec);
        assert!(script.contains(&shell_quote(root)));
        assert!(script.contains(&shell_quote(python)));
        assert!(script.contains(&shell_quote(job)));
        assert!(script.contains(&shell_quote(&format!("MISP_ROOT={root}"))));
        let rendered_command = command
            .iter()
            .map(|argument| shell_quote(argument))
            .collect::<Vec<_>>()
            .join(" ");
        assert!(script.contains(&format!("/usr/bin/sudo -- {rendered_command}")));
        assert_eq!(script.matches("/usr/bin/sudo --").count(), 1);
        assert_eq!(script.matches("/bin/mv -f --").count(), 1);
    }

    #[test]
    fn rendered_script_passes_sh_syntax_check() {
        let script = render_script(&LaunchScript {
            cwd: "/tmp/MISP Root 'quoted'".to_string(),
            command: build_dev_command(
                "/tmp/MISP Root 'quoted'",
                "/tmp/MISP Root 'quoted'/python",
                "/tmp/a b/it's/job.json",
            ),
            status_file: "/private/tmp/misp-hw-test/status".to_string(),
            rc_file: "/private/tmp/misp-hw-test/exit-code".to_string(),
            term_log: "/private/tmp/misp-hw-test/terminal.log".to_string(),
        });
        let mut child = Command::new("/bin/sh")
            .arg("-n")
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        child
            .stdin
            .take()
            .unwrap()
            .write_all(script.as_bytes())
            .unwrap();
        let output = child.wait_with_output().unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }

    #[test]
    fn parses_terminal_window_output() {
        assert_eq!(
            parse_open_output("123\n/dev/ttys001\n").unwrap(),
            (123, "/dev/ttys001".to_string())
        );
        assert!(parse_open_output("").is_err());
        assert!(parse_open_output("abc\n/dev/ttys001").is_err());
        assert!(parse_open_output("0\n/dev/ttys001").is_err());
        assert!(parse_open_output("123\nnot-a-tty").is_err());
        assert!(parse_open_output("123\n/dev/ttys001\nextra").is_err());
    }

    #[test]
    fn detects_sudo_authorization_failures() {
        assert!(is_sudo_auth_failure("Password:\nSorry, try again.\n"));
        assert!(is_sudo_auth_failure("sudo: a password is required"));
        assert!(is_sudo_auth_failure("sudo: no password was provided"));
        assert!(is_sudo_auth_failure("sudo: 3 incorrect password attempts"));
        assert!(is_sudo_auth_failure("sudo: a terminal is required to read the password"));
        assert!(!is_sudo_auth_failure("[error] device not found"));

        assert!(!is_authorization_failure("", 1, false));
        assert!(!is_authorization_failure("", 130, false));
        assert!(is_authorization_failure("Sorry, try again", 1, false));
        assert!(!is_authorization_failure("Sorry, try again", 0, true));
        assert!(!is_authorization_failure("[error] device not found", 2, false));
    }
}
