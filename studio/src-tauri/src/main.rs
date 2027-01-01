#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
//! Offline Tauri shell for MISP Studio.
//!
//! The frontend calls `invoke("studio_request", { request: { op, payload } })`.
//! Every request is forwarded to the Python worker over stdin/stdout as one
//! JSON line; the worker replies with one JSON line
//! `{ "ok": true, "data": ... }` or `{ "ok": false, "error": "..." }`.
//! No HTTP/WebSocket listener is created by this shell or the worker.
mod diagnostics;
#[cfg(target_os = "macos")]
mod macos_helper;

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

const WORKER_TIMEOUT: Duration = Duration::from_secs(120);

fn failure(message: impl Into<String>) -> Value {
    json!({ "ok": false, "error": message.into() })
}

/// Accept only the shared `{ ok, data }` / `{ ok: false, error }` envelope.
fn parse_worker_response(line: &str) -> Value {
    let Ok(value) = serde_json::from_str::<Value>(line) else {
        return failure("worker returned invalid JSON");
    };
    let Some(object) = value.as_object() else {
        return failure("worker returned an invalid response");
    };
    match object.get("ok") {
        Some(Value::Bool(true)) if object.contains_key("data") => value,
        Some(Value::Bool(false)) => {
            let message = object
                .get("error")
                .and_then(Value::as_str)
                .filter(|text| !text.is_empty())
                .unwrap_or("worker reported an unknown error");
            failure(message)
        }
        _ => failure("worker returned an invalid response"),
    }
}

fn worker_path() -> Result<(PathBuf, Vec<String>), String> {
    if cfg!(debug_assertions) {
        let python = std::env::var_os("MISP_PYTHON").unwrap_or_else(|| "python".into());
        let root = std::env::var_os("MISP_ROOT")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../.."));
        let root = root.canonicalize().unwrap_or(root);
        if !root.join("misp").join("worker.py").is_file() {
            return Err(format!(
                "Python worker not found under {} (set MISP_ROOT or build the sidecar)",
                root.display()
            ));
        }
        return Ok((PathBuf::from(python), vec!["-m".into(), "misp.worker".into()]));
    }

    if let Some(path) = std::env::var_os("MISP_WORKER") {
        let path = PathBuf::from(path);
        if !path.is_file() {
            return Err(format!(
                "MISP_WORKER does not point to an existing file: {}",
                path.display()
            ));
        }
        return Ok((path, Vec::new()));
    }
    let exe = std::env::current_exe().map_err(|error| format!("cannot locate executable: {error}"))?;
    let directory = exe
        .parent()
        .ok_or_else(|| "cannot locate executable directory".to_string())?;
    let file_name = format!("misp-worker{}", std::env::consts::EXE_SUFFIX);
    let mut candidates = vec![directory.join(&file_name)];
    // Allows `cargo build --release` runs from the repository without installing.
    let packaging = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../packaging");
    candidates.push(packaging.join(&file_name));
    #[cfg(all(target_os = "windows", target_arch = "x86_64"))]
    candidates.push(packaging.join("misp-worker-x86_64-pc-windows-msvc.exe"));
    for candidate in &candidates {
        if candidate.is_file() {
            return Ok((candidate.clone(), Vec::new()));
        }
    }
    Err(format!(
        "bundled worker sidecar not found next to the executable ({})",
        candidates[0].display()
    ))
}

fn worker_command() -> Result<Command, String> {
    let (program, args) = worker_path()?;
    let mut command = Command::new(&program);
    command.args(args);
    if cfg!(debug_assertions) {
        let root = std::env::var_os("MISP_ROOT")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../.."));
        command.current_dir(root.canonicalize().unwrap_or(root));
    } else if let Some(directory) = program.parent() {
        command.current_dir(directory);
    }
    command
        .env("PYTHONUTF8", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // CREATE_NO_WINDOW: the one-shot sidecar must never flash a console.
        command.creation_flags(0x0800_0000);
    }
    Ok(command)
}

fn request_worker(op: &str, payload: &Value) -> Value {
    let mut command = match worker_command() {
        Ok(command) => command,
        Err(error) => return failure(format!("worker start failed: {error}")),
    };
    let mut child = match command.spawn() {
        Ok(child) => child,
        Err(error) => return failure(format!("worker start failed: {error}")),
    };

    let mut line = match serde_json::to_vec(&json!({ "op": op, "payload": payload })) {
        Ok(line) => line,
        Err(error) => {
            let _ = child.kill();
            let _ = child.wait();
            return failure(format!("worker request encoding failed: {error}"));
        }
    };
    line.push(b'\n');
    if let Some(mut stdin) = child.stdin.take() {
        if let Err(error) = stdin.write_all(&line).and_then(|_| stdin.flush()) {
            drop(stdin);
            let _ = child.kill();
            let _ = child.wait();
            return failure(format!("worker request write failed: {error}"));
        }
        // Dropping stdin closes the pipe so the worker sees EOF after one request.
    }

    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    let (sender, receiver) = mpsc::channel();
    thread::spawn(move || {
        let mut output = String::new();
        if let Some(stdout) = stdout {
            let mut reader = BufReader::new(stdout);
            let _ = reader.read_line(&mut output);
        }
        let mut errors = String::new();
        if let Some(mut stderr) = stderr {
            let mut bytes = Vec::new();
            let _ = stderr.read_to_end(&mut bytes);
            errors = String::from_utf8_lossy(&bytes).into_owned();
        }
        let _ = sender.send((output, errors));
    });

    let (output, errors) = match receiver.recv_timeout(WORKER_TIMEOUT) {
        Ok(result) => result,
        Err(_) => {
            let _ = child.kill();
            let _ = child.wait();
            return failure("worker timed out");
        }
    };
    let status = child.wait();
    if output.trim().is_empty() {
        let detail = if errors.trim().is_empty() {
            format!("worker exited without a response ({status:?})")
        } else {
            format!("worker exited without a response:\n{}", errors.trim())
        };
        return failure(detail);
    }
    parse_worker_response(output.trim())
}

#[tauri::command]
async fn studio_request(app: tauri::AppHandle, request: Value) -> Value {
    let started = Instant::now();
    let Some(op) = request.get("op").and_then(Value::as_str).map(str::to_owned) else {
        return failure("request.op must be a string");
    };
    if op.trim().is_empty() {
        return failure("request.op must be a string");
    }
    if !request.is_object()
        || !request
            .get("payload")
            .map(|payload| payload.is_object() || payload.is_null())
            .unwrap_or(true)
    {
        return failure("request.payload must be an object");
    }
    let payload = request.get("payload").cloned().unwrap_or_else(|| json!({}));
    let background_usb_check = op == "check_device" && payload["background"] == true;
    let worker_op = op.clone();
    let response = tauri::async_runtime::spawn_blocking(move || request_worker(&worker_op, &payload))
        .await
        .unwrap_or_else(|error| failure(format!("worker task failed: {error}")));
    if !background_usb_check {
        diagnostics::record(&app, &op, started, &response);
    }
    response
}

const HARDWARE_JOB_TIMEOUT_MS: u32 = 30 * 60 * 1000;
const MAX_JOB_BYTES: u64 = 256 * 1024;
const MAX_PROGRESS_BYTES: u64 = 4 * 1024 * 1024;

fn failure_with_code(code: &str, message: impl Into<String>) -> Value {
    json!({ "ok": false, "error": message.into(), "code": code })
}

fn validate_job_file(job_path: &str) -> Result<PathBuf, String> {
    if job_path.trim().is_empty() || job_path.contains('\0') {
        return Err("job path is invalid".into());
    }
    let path = PathBuf::from(job_path);
    if !path.is_absolute() {
        return Err("job path must be absolute".into());
    }
    if path.file_name().and_then(|name| name.to_str()) != Some("job.json") {
        return Err("job file must be named job.json".into());
    }
    let metadata = std::fs::metadata(&path).map_err(|error| format!("job file not found: {error}"))?;
    if !metadata.is_file() || metadata.len() > MAX_JOB_BYTES {
        return Err("job file is invalid or too large".into());
    }
    Ok(path)
}

/// Resolve the elevated helper program and its arguments for a job path.
#[cfg(windows)]
fn hardware_helper_program(job: &Path) -> Result<(PathBuf, String, PathBuf), String> {
    let job_arg = quote_windows_arg(&job.to_string_lossy());
    if cfg!(debug_assertions) {
        let python = std::env::var_os("MISP_PYTHON")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("python"));
        let root = std::env::var_os("MISP_ROOT")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../.."));
        let root = root.canonicalize().unwrap_or(root);
        return Ok((python, format!("-m misp.hardware_helper {job_arg}"), root));
    }
    let exe = std::env::current_exe().map_err(|error| format!("cannot locate executable: {error}"))?;
    let directory = exe
        .parent()
        .ok_or_else(|| "cannot locate executable directory".to_string())?;
    let file_name = format!("misp-hardware-helper{}", std::env::consts::EXE_SUFFIX);
    let mut candidates = vec![directory.join(&file_name)];
    let packaging = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../packaging");
    candidates.push(packaging.join(&file_name));
    #[cfg(all(target_os = "windows", target_arch = "x86_64"))]
    candidates.push(packaging.join("misp-hardware-helper-x86_64-pc-windows-msvc.exe"));
    for candidate in candidates {
        if candidate.is_file() {
            let cwd = candidate.parent().unwrap_or(directory).to_path_buf();
            return Ok((candidate, job_arg, cwd));
        }
    }
    Err(format!(
        "bundled hardware helper not found next to the executable ({})",
        directory.join(file_name).display()
    ))
}

#[cfg(windows)]
fn quote_windows_arg(arg: &str) -> String {
    if !arg.is_empty() && !arg.chars().any(|ch| ch.is_whitespace() || ch == '"') {
        return arg.to_string();
    }
    let mut result = String::from("\"");
    let mut backslashes = 0usize;
    for ch in arg.chars() {
        if ch == '\\' {
            backslashes += 1;
        } else if ch == '"' {
            result.push_str(&"\\".repeat(backslashes * 2 + 1));
            result.push('"');
            backslashes = 0;
        } else {
            if backslashes > 0 {
                result.push_str(&"\\".repeat(backslashes));
                backslashes = 0;
            }
            result.push(ch);
        }
    }
    result.push_str(&"\\".repeat(backslashes * 2));
    result.push('"');
    result
}

#[cfg(target_os = "windows")]
fn launch_elevated_job(job: &Path) -> Result<i32, (String, &'static str)> {
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;
    use windows_sys::Win32::Foundation::{CloseHandle, GetLastError, HWND};
    use windows_sys::Win32::System::Threading::{GetExitCodeProcess, WaitForSingleObject};
    use windows_sys::Win32::UI::Shell::{
        ShellExecuteExW, SEE_MASK_FLAG_NO_UI, SEE_MASK_NOCLOSEPROCESS, SHELLEXECUTEINFOW,
    };

    fn wide(value: &OsStr) -> Vec<u16> {
        value.encode_wide().chain(std::iter::once(0)).collect()
    }

    let (program, parameters, directory) = hardware_helper_program(job)
        .map_err(|message| (message, "helper_missing"))?;
    let verb = wide(OsStr::new("runas"));
    let file = wide(program.as_os_str());
    let params = wide(OsStr::new(&parameters));
    let cwd = wide(directory.as_os_str());

    let mut info = SHELLEXECUTEINFOW {
        cbSize: std::mem::size_of::<SHELLEXECUTEINFOW>() as u32,
        fMask: SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI,
        hwnd: std::ptr::null_mut::<std::ffi::c_void>() as HWND,
        lpVerb: verb.as_ptr(),
        lpFile: file.as_ptr(),
        lpParameters: params.as_ptr(),
        lpDirectory: cwd.as_ptr(),
        nShow: 0,
        ..Default::default()
    };
    let launched = unsafe { ShellExecuteExW(&mut info) };
    if launched == 0 {
        let error = unsafe { GetLastError() };
        if error == 1223 {
            return Err(("Administrator elevation (UAC) was cancelled.".into(), "elevation_cancelled"));
        }
        if error == 2 {
            return Err(("Elevation helper or Python interpreter not found.".into(), "helper_missing"));
        }
        return Err((format!("Failed to launch elevated hardware job (Windows error {error})."), "launch_failed"));
    }
    if info.hProcess.is_null() {
        return Err(("Elevated process returned no handle.".into(), "launch_failed"));
    }
    let wait = unsafe { WaitForSingleObject(info.hProcess, HARDWARE_JOB_TIMEOUT_MS) };
    if wait == 0xFFFF_FFFF {
        let error = unsafe { GetLastError() };
        unsafe { CloseHandle(info.hProcess) };
        return Err((format!("Failed to wait for hardware job (Windows error {error})."), "launch_failed"));
    }
    if wait == 258 {
        // Do not terminate a process that may be mid-erase/mid-write.
        unsafe { CloseHandle(info.hProcess) };
        return Err((
            "Hardware job timed out; check the device and job log without disconnecting immediately.".into(),
            "timeout",
        ));
    }
    let mut exit_code: u32 = 0;
    let got_code = unsafe { GetExitCodeProcess(info.hProcess, &mut exit_code) };
    unsafe { CloseHandle(info.hProcess) };
    if got_code == 0 {
        let error = unsafe { GetLastError() };
        return Err((format!("Failed to read hardware job exit code (Windows error {error})."), "launch_failed"));
    }
    Ok(exit_code as i32)
}

#[cfg(target_os = "macos")]
fn launch_elevated_job(job: &Path) -> Result<i32, (String, &'static str)> {
    macos_helper::launch_elevated_job(job)
}

#[cfg(not(any(target_os = "windows", target_os = "macos")))]
fn launch_elevated_job(_job: &Path) -> Result<i32, (String, &'static str)> {
    Err(("Hardware extraction and flashing are unavailable on this platform.".into(), "unsupported_platform"))
}

#[tauri::command]
fn hardware_e2e_extract_directory() -> Result<Option<PathBuf>, String> {
    if !std::env::args_os().any(|arg| arg == "--hardware-e2e") {
        return Ok(None);
    }
    let executable = std::env::current_exe().map_err(|error| error.to_string())?;
    let directory = executable
        .parent()
        .ok_or_else(|| "cannot locate Studio installation directory".to_string())?;
    Ok(Some(directory.to_path_buf()))
}

#[tauri::command]
async fn run_hardware_job(app: tauri::AppHandle, job_path: String) -> Value {
    let started = Instant::now();
    let response = match validate_job_file(&job_path) {
        Ok(job) => match tauri::async_runtime::spawn_blocking(move || launch_elevated_job(&job)).await {
            Ok(Ok(exit_code)) => json!({ "ok": true, "data": { "jobPath": job_path, "exitCode": exit_code } }),
            Ok(Err((message, code))) => failure_with_code(code, message),
            Err(error) => failure_with_code("launch_failed", format!("Hardware job thread failed: {error}")),
        },
        Err(message) => failure_with_code("invalid_job", message),
    };
    diagnostics::record(&app, "run_hardware_job", started, &response);
    response
}

#[tauri::command]
fn read_job_progress(job_path: String) -> Value {
    let job = match validate_job_file(&job_path) {
        Ok(path) => path,
        Err(message) => return failure_with_code("invalid_job", message),
    };
    let Some(directory) = job.parent() else {
        return failure_with_code("invalid_job", "job path has no directory");
    };
    let progress_path = directory.join("progress.log");
    let result_path = directory.join("result.json");
    use std::io::{Read, Seek, SeekFrom};
    let mut lines: Vec<String> = Vec::new();
    if let Ok(metadata) = std::fs::metadata(&progress_path) {
        if metadata.is_file() {
            if let Ok(mut file) = std::fs::File::open(&progress_path) {
                let start = metadata.len().saturating_sub(MAX_PROGRESS_BYTES);
                let _ = file.seek(SeekFrom::Start(start));
                let mut bytes = Vec::new();
                if file.read_to_end(&mut bytes).is_ok() {
                    let text = String::from_utf8_lossy(&bytes);
                    lines = text.lines().map(|line| line.to_string()).collect();
                }
            }
        }
    }
    json!({
        "ok": true,
        "data": {
            "jobPath": job_path,
            "lines": lines,
            "done": result_path.is_file()
        }
    })
}

#[tauri::command]
fn write_clipboard_text(window: tauri::WebviewWindow, text: String) -> Result<bool, String> {
    #[cfg(target_os = "windows")]
    {
        use windows_sys::Win32::Foundation::{GlobalFree, ERROR_ACCESS_DENIED};
        use windows_sys::Win32::System::DataExchange::{
            CloseClipboard, EmptyClipboard, GetClipboardData, OpenClipboard, SetClipboardData,
        };
        use windows_sys::Win32::System::Memory::{
            GlobalAlloc, GlobalLock, GlobalSize, GlobalUnlock, GMEM_MOVEABLE,
        };
        use windows_sys::Win32::System::Ole::CF_UNICODETEXT;

        let hwnd = window.hwnd().map_err(|error| error.to_string())?;
        let open = || {
            for attempt in 0..8 {
                if unsafe { OpenClipboard(hwnd.0.cast()) } != 0 {
                    return Ok(());
                }
                let error = std::io::Error::last_os_error();
                if error.raw_os_error() != Some(ERROR_ACCESS_DENIED as i32) || attempt == 7 {
                    return Err(format!("OpenClipboard: {error}"));
                }
                std::thread::sleep(std::time::Duration::from_millis(15));
            }
            unreachable!()
        };
        let utf16: Vec<u16> = text
            .replace("\r\n", "\n")
            .replace('\n', "\r\n")
            .replace('\0', "\u{fffd}")
            .encode_utf16()
            .chain(std::iter::once(0))
            .collect();

        // The clipboard takes ownership of the allocation only after SetClipboardData succeeds.
        unsafe {
            let memory = GlobalAlloc(GMEM_MOVEABLE, utf16.len() * size_of::<u16>());
            if memory.is_null() {
                return Err(std::io::Error::last_os_error().to_string());
            }
            let result = (|| {
                let target = GlobalLock(memory).cast::<u16>();
                if target.is_null() {
                    return Err(std::io::Error::last_os_error().to_string());
                }
                std::ptr::copy_nonoverlapping(utf16.as_ptr(), target, utf16.len());
                GlobalUnlock(memory);

                open()?;
                let result = if EmptyClipboard() == 0 {
                    Err(format!("EmptyClipboard: {}", std::io::Error::last_os_error()))
                } else if SetClipboardData(u32::from(CF_UNICODETEXT), memory).is_null() {
                    Err(format!("SetClipboardData: {}", std::io::Error::last_os_error()))
                } else {
                    Ok(())
                };
                CloseClipboard();
                result
            })();
            if result.is_err() {
                GlobalFree(memory);
            }
            result?;

            // Reopen the clipboard so this checks the same data a paste target can read.
            open().map_err(|error| format!("Verify: {error}"))?;
            let verified = (|| {
                let data = GetClipboardData(u32::from(CF_UNICODETEXT));
                if data.is_null() {
                    return Err(format!("GetClipboardData: {}", std::io::Error::last_os_error()));
                }
                if GlobalSize(data) < utf16.len() * size_of::<u16>() {
                    return Err("Clipboard text changed before verification".into());
                }
                let source = GlobalLock(data).cast::<u16>();
                if source.is_null() {
                    return Err(format!("GlobalLock (verify): {}", std::io::Error::last_os_error()));
                }
                let matches = std::slice::from_raw_parts(source, utf16.len()) == utf16;
                GlobalUnlock(data);
                if !matches {
                    return Err("Clipboard text changed before verification".into());
                }
                Ok(true)
            })();
            CloseClipboard();
            verified
        }
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (window, text);
        Ok(false)
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            diagnostics::record(app.handle(), "startup", Instant::now(), &json!({ "ok": true }));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            studio_request,
            hardware_e2e_extract_directory,
            run_hardware_job,
            read_job_progress,
            write_clipboard_text
        ])
        .run(tauri::generate_context!())
        .expect("failed to run MISP Studio");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_valid_envelopes() {
        assert_eq!(
            parse_worker_response(r#"{"ok":true,"data":{"x":1}}"#)["data"]["x"],
            1
        );
        let error = parse_worker_response(r#"{"ok":false,"error":"bad path"}"#);
        assert_eq!(error["ok"], false);
        assert_eq!(error["error"], "bad path");
    }

    #[test]
    fn rejects_malformed_envelopes() {
        for line in ["", "not json", "[]", r#"{"ok":true}"#, r#"{"ok":"yes","data":1}"#] {
            let response = parse_worker_response(line);
            assert_eq!(response["ok"], false, "line: {line}");
            assert!(response["error"].as_str().is_some_and(|text| !text.is_empty()));
        }
    }

    #[cfg(debug_assertions)]
    #[test]
    fn forwards_project_requests_over_stdio() {
        if worker_command().is_err() {
            eprintln!("skipping stdio test: Python worker unavailable");
            return;
        }
        let band = json!({"freq": 1000, "gain_db": 0.0, "q": 0.7, "iir_type": 2});
        let document = json!({
            "format": "misp-studio", "version": 2, "name": "stdio-test",
            "device": {"model": "Xiaomi Sound Party (MDZ-39-DB)", "sourceSha256": "0".repeat(64)},
            "modes": ["standard", "bass"],
            "topology": {
                "nodes": [
                    {"id": "n-1", "type": "EQ75Media", "protocolName": "EQ75Media", "config": {"standard": "eq75_s", "bass": "eq75_b"}},
                    {"id": "n-2", "type": "EQ77Media", "protocolName": "EQ77Media", "config": {"standard": "eq77", "bass": "eq77"}},
                    {"id": "n-3", "type": "VBassMedia", "protocolName": "VBassMedia", "config": {"standard": "vb", "bass": "vb"}}
                ],
                "edges": [{"source": "n-1", "target": "n-2"}]
            },
            "configs": {
                "eq75_s": {"kind": "eq", "value": {"global_gain": 0.0, "bands": vec![band.clone(); 12]}},
                "eq75_b": {"kind": "eq", "value": {"global_gain": 0.0, "bands": vec![band.clone(); 12]}},
                "eq77": {"kind": "eq", "value": {"global_gain": 0.0, "bands": vec![band; 12]}},
                "vb": {"kind": "vbass", "value": {"is_bypass": 1, "ratio": 35, "boost": 0, "fc": 50, "keep_low_freq": 1}}
            }
        });
        let validated = request_worker("validate", &json!({"document": document}));
        assert_eq!(validated["ok"], true, "{validated}");
        assert_eq!(validated["data"]["valid"], true);

        let path = std::env::temp_dir().join(format!("misp-studio-rust-{}.json", std::process::id()));
        let _ = std::fs::remove_file(&path);
        let path_text = path.to_string_lossy().into_owned();
        let written = request_worker("write_project", &json!({"path": path_text, "document": document}));
        assert_eq!(written["ok"], true, "{written}");
        assert_eq!(written["data"]["path"], path_text);
        let read = request_worker("read_project", &json!({"path": path_text}));
        assert_eq!(read["ok"], true, "{read}");
        assert_eq!(read["data"]["name"], "stdio-test");
        let rejected = request_worker("read_project", &json!({"path": format!("{path_text}.bin")}));
        assert_eq!(rejected["ok"], false);
        let _ = std::fs::remove_file(&path);
        assert_eq!(request_worker("unknown_op", &json!({}))["ok"], false);
    }
}
