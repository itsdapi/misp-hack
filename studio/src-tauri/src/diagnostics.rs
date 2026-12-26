use serde_json::{json, Value};
use std::fs::{self, OpenOptions};
use std::io::{self, Write};
use std::sync::Mutex;
use std::time::{Instant, SystemTime, UNIX_EPOCH};
use tauri::{AppHandle, Manager};

const MAX_FILE_BYTES: u64 = 2 * 1024 * 1024;
const MAX_ERROR_CHARS: usize = 32 * 1024;
static LOG_LOCK: Mutex<()> = Mutex::new(());

pub fn record(app: &AppHandle, action: &str, started: Instant, response: &Value) {
    let error = response.get("error").and_then(Value::as_str).map(limit_error);
    let import_error = response
        .pointer("/data/importError")
        .and_then(Value::as_str)
        .map(limit_error);
    let event = json!({
        "timestamp_ms": SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_millis() as u64,
        "pid": std::process::id(),
        "version": app.package_info().version.to_string(),
        "debug": cfg!(debug_assertions),
        "action": action,
        "duration_ms": started.elapsed().as_millis() as u64,
        "ok": response["ok"].as_bool().unwrap_or(false),
        "error": error,
        "import_error": import_error,
        "code": response.get("code"),
        "exit_code": response.pointer("/data/exitCode"),
    });
    if let Err(error) = append(app, &event.to_string()) {
        eprintln!("Could not write desktop diagnostics: {error}");
    }
}

fn limit_error(text: &str) -> String {
    match text.char_indices().nth(MAX_ERROR_CHARS) {
        Some((end, _)) => format!("{}…", &text[..end]),
        None => text.to_owned(),
    }
}

fn append(app: &AppHandle, event: &str) -> io::Result<()> {
    let directory = app.path().app_local_data_dir().map_err(io::Error::other)?;
    let _guard = LOG_LOCK
        .lock()
        .map_err(|_| io::Error::other("desktop diagnostics lock was poisoned"))?;
    fs::create_dir_all(&directory)?;
    let path = directory.join("desktop.log");
    if fs::metadata(&path).is_ok_and(|metadata| {
        metadata.len().saturating_add(event.len() as u64 + 1) > MAX_FILE_BYTES
    }) {
        let previous = directory.join("desktop.previous.log");
        match fs::remove_file(&previous) {
            Ok(()) => {}
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
        }
        fs::rename(&path, previous)?;
    }
    let mut file = OpenOptions::new().create(true).append(true).open(path)?;
    file.write_all(format!("{event}\n").as_bytes())
}
