"""Line-oriented offline adapter around the public stream_tool API.

Protocol: one JSON object per stdin line ``{ "op": string, "payload": any }``,
one response line ``{ "ok": true, "data": ... }`` or
``{ "ok": false, "error": string }``. No HTTP listener is ever opened.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from tools.cfg_tool_probe import (
    OP_QUERY_BASIC_INFO,
    cmd_payload,
    decode_basic_info,
    find_speaker_ports,
    frame,
    parse_reply,
)
from misp.tuning import apply_tuning, document_bytes, load_stream, normalize_document, validate

MAX_PROJECT_BYTES = 16 * 1024 * 1024
SPEAKER_PROBE_TIMEOUT = 1.2
SPEAKER_MAX_REPLY_BYTES = 64 * 1024


def save_stream(path: str, output: str, document: dict[str, Any]) -> dict[str, Any]:
    """Persist config value changes into a new stream.bin without touching topology.

    - Unmodified physical blocks are never encoded or written.
    - Modified blocks patch only changed fields into original block bytes.
    - Shared physical blocks (descriptor aliases) are written once per block.
    - Topology and config-slot references must match the source binding.
    """
    if not isinstance(path, (str, os.PathLike)) or not isinstance(output, (str, os.PathLike)):
        raise ValueError("stream paths must be strings")
    source = Path(path)
    destination = Path(output)
    if source.resolve() == destination.resolve():
        raise ValueError("output must differ from source stream")
    raw = source.read_bytes()
    if normalize_document(document)["device"]["sourceSha256"] != hashlib.sha256(raw).hexdigest():
        raise ValueError("source stream SHA-256 does not match document")
    data, _, result = apply_tuning(raw, document)
    _atomic_write(destination, data, restrict=True)
    return result


def _project_path(raw: Any) -> Path:
    """Validate a user-selected Studio project path (only absolute .json)."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("project path must be a non-empty string")
    if "\x00" in raw:
        raise ValueError("project path is invalid")
    path = Path(raw)
    if not path.is_absolute():
        raise ValueError("project path must be absolute")
    # Reject NTFS alternate data streams and trailing names Windows would silently strip.
    if ":" in path.name or raw != raw.rstrip(" ."):
        raise ValueError("project path is invalid")
    if path.suffix.lower() != ".json" or path.name.lower() == ".json":
        raise ValueError("Studio projects must use the .json extension")
    return Path(os.path.abspath(path))


def _read_project_file(target: Path) -> dict[str, Any]:
    try:
        info = os.lstat(target)
    except FileNotFoundError:
        raise ValueError(f"project file does not exist: {target}") from None
    except OSError as error:
        raise ValueError(f"cannot read project file: {error}") from None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise ValueError("project path must be a regular .json file")
    if info.st_size > MAX_PROJECT_BYTES:
        raise ValueError("project file is too large")
    try:
        raw = target.read_bytes()
    except OSError as error:
        raise ValueError(f"cannot read project file: {error}") from None
    if len(raw) > MAX_PROJECT_BYTES:
        raise ValueError("project file is too large")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("project file is not valid UTF-8") from None

    def reject_constant(token: str) -> Any:
        raise ValueError(f"invalid JSON number {token}")

    try:
        document = json.loads(text, parse_constant=reject_constant)
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid project JSON: {error.msg} (line {error.lineno}, column {error.colno})") from None
    return normalize_document(document)


def read_project(path: str) -> dict[str, Any]:
    target = _project_path(path)
    return _read_project_file(target)


def _atomic_write(target: Path, payload: bytes, *, restrict: bool) -> None:
    parent = target.parent
    if not parent.is_dir():
        raise ValueError(f"output directory does not exist: {parent}")
    try:
        fd, temp_name = tempfile.mkstemp(prefix=".misp-write-", suffix=".tmp", dir=parent)
    except OSError as error:
        raise ValueError(f"cannot create file in {parent}: {error}") from None
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            if restrict:
                _restrict_owner(temp_name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    except BaseException as error:
        try:
            temp.unlink()
        except OSError:
            pass
        if isinstance(error, OSError):
            raise ValueError(f"cannot write file: {error}") from None
        raise


def write_project(path: str, document: dict[str, Any]) -> dict[str, Any]:
    target = _project_path(path)
    document = normalize_document(document)
    if os.path.lexists(target):
        info = os.lstat(target)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise ValueError("project path exists and is not a regular file")
        # Never clobber a file that is not a valid Studio project.
        try:
            _read_project_file(target)
        except ValueError:
            raise ValueError("refusing to overwrite an existing file that is not a valid Studio project") from None
    _atomic_write(target, document_bytes(document), restrict=True)
    return {"path": str(target)}


def _restrict_owner(path: str) -> None:
    """Restrict a freshly created file to the current user only."""
    if os.name != "nt":
        os.chmod(path, 0o600)
        return
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.ULONG)]
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    advapi32.GetSecurityDescriptorDacl.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    advapi32.GetSecurityDescriptorDacl.restype = wintypes.BOOL
    advapi32.SetNamedSecurityInfoW.argtypes = [
        wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    advapi32.SetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    sid_string = wintypes.LPWSTR()
    sd = ctypes.c_void_p()
    try:
        size = wintypes.DWORD(0)
        advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        if not size.value or not advapi32.GetTokenInformation(token, 1, buffer, size.value, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        # TOKEN_USER starts with SID_AND_ATTRIBUTES whose first field is the SID pointer.
        sid_pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        if not advapi32.ConvertSidToStringSidW(sid_pointer, ctypes.byref(sid_string)):
            raise ctypes.WinError(ctypes.get_last_error())
        sddl = f"D:P(A;;FA;;;{sid_string.value})"
        if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(sd), None):
            raise ctypes.WinError(ctypes.get_last_error())
        present = wintypes.BOOL()
        defaulted = wintypes.BOOL()
        dacl = ctypes.c_void_p()
        if not advapi32.GetSecurityDescriptorDacl(sd, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)):
            raise ctypes.WinError(ctypes.get_last_error())
        # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION
        status = advapi32.SetNamedSecurityInfoW(path, 1, 0x00000004 | 0x80000000, None, None, dacl, None)
        if status != 0:
            raise ctypes.WinError(status)
    finally:
        if sid_string:
            kernel32.LocalFree(sid_string)
        if sd:
            kernel32.LocalFree(sd)
        if token:
            kernel32.CloseHandle(token)


def _probe_result(
    state: str,
    *,
    ports: list[str] | None = None,
    info: dict[str, Any] | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {"state": state, "ports": list(ports or []), "info": info}
    if error:
        result["error"] = error
    return result


def _is_busy_error(error: BaseException) -> bool:
    if isinstance(error, PermissionError):
        return True
    if isinstance(error, OSError):
        if getattr(error, "winerror", None) in (5, 32):
            return True
        if error.errno in (errno.EACCES, errno.EPERM, errno.EBUSY):
            return True
    text = str(error).lower()
    return any(token in text for token in ("access is denied", "permission denied", "busy", "in use"))


def _probe_serial_port(port: str, timeout: float | None = None) -> dict[str, Any]:
    """Send only QUERY_BASIC_INFO and read until the fixed deadline, then close."""
    if timeout is None:
        timeout = SPEAKER_PROBE_TIMEOUT
    try:
        import serial
    except ImportError:
        return _probe_result("error", error="pyserial is not installed")
    deadline = time.monotonic() + timeout
    ser = None
    try:
        try:
            ser = serial.Serial(port, 115200, timeout=0.05, write_timeout=0.3)
        except Exception as error:
            if _is_busy_error(error):
                return _probe_result("busy", error=f"cannot open {port}: {error}")
            return _probe_result("error", error=f"cannot open {port}: {error}")
        try:
            ser.write(frame(cmd_payload(OP_QUERY_BASIC_INFO), sq=0x01))
            flush = getattr(ser, "flush", None)
            if callable(flush):
                flush()
        except Exception as error:
            return _probe_result("error", error=f"serial write failed: {error}")
        raw = bytearray()
        while time.monotonic() < deadline:
            try:
                chunk = ser.read(4096)
            except Exception as error:
                return _probe_result("error", error=f"serial read failed: {error}")
            if not chunk:
                continue
            raw.extend(chunk)
            if len(raw) > SPEAKER_MAX_REPLY_BYTES:
                return _probe_result("silent", error="reply exceeded limit")
            for _channel, _sequence, payload in parse_reply(bytes(raw)):
                info = decode_basic_info(payload)
                if info is not None:
                    return _probe_result("ready", info=info)
        return _probe_result("silent")
    finally:
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass


def probe_speaker(payload: Any = None) -> dict[str, Any]:
    """Read-only connection check for the speaker USB CDC port (3654:4655) only."""
    if payload not in (None, {}):
        raise ValueError("probe_speaker accepts no parameters; ports are discovered from USB 3654:4655")
    try:
        ports = list(find_speaker_ports())
    except SystemExit as error:
        message = error.code if isinstance(error.code, str) and error.code else "serial discovery unavailable"
        return _probe_result("error", error=message)
    except Exception as error:
        return _probe_result("error", error=f"serial discovery failed: {error}")
    if not ports:
        return _probe_result("not_found")
    if len(ports) > 1:
        return _probe_result("multiple", ports=ports)
    result = _probe_serial_port(ports[0])
    result["ports"] = ports
    return result


def dispatch(request: dict[str, Any]) -> Any:
    if not isinstance(request, dict):
        raise ValueError("request must be a JSON object")
    operation = request.get("op")
    if not isinstance(operation, str):
        raise ValueError("request.op must be a string")
    payload = request.get("payload", {})
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ValueError("request.payload must be an object")
    if operation == "load_stream":
        return load_stream(payload["path"])
    if operation == "validate":
        return validate(payload["document"])
    if operation == "save_stream":
        return save_stream(payload["path"], payload["output"], payload["document"])
    if operation == "read_project":
        return read_project(payload["path"])
    if operation == "write_project":
        return write_project(payload["path"], payload["document"])
    if operation == "probe_speaker":
        return probe_speaker(payload)
    if operation == "check_device":
        from misp.hardware_jobs import check_device

        return check_device()
    if operation == "load_firmware":
        from misp.firmware import load_firmware

        return load_firmware(payload["path"])
    if operation == "extract_prepare":
        from misp.hardware_jobs import extract_prepare

        return extract_prepare(payload["outputDir"])
    if operation == "extract_finish":
        from misp.hardware_jobs import extract_finish

        return extract_finish(payload["jobPath"])
    if operation == "job_progress":
        from misp.hardware_jobs import read_progress

        return read_progress(payload["jobPath"])
    if operation == "preview":
        from misp.preview import run_preview

        from misp.preview_log import save_preview

        trace = []
        started = time.time()
        result = run_preview(payload["document"], payload["mode"], trace=trace)
        try:
            save_preview(payload, result, trace, started, _atomic_write)
        except Exception as error:
            result["logError"] = str(error)
            result["warnings"].append(f"Could not save preview log: {error}")
        return result
    if operation == "sound_flash_prepare":
        from misp.hardware_jobs import prepare_device_tuning

        return prepare_device_tuning(payload["document"], payload.get("workRootDir"))
    if operation == "sound_flash_finish":
        from misp.hardware_jobs import sound_flash_finish

        return sound_flash_finish(payload["jobPath"], payload.get("snapshotsRoot"))
    if operation == "create_snapshot":
        from misp import snapshots

        # Pure local software snapshot: no firmware build and no hardware access.
        return snapshots.save_snapshot(
            document=payload["document"],
            kind="manual",
            note=payload.get("name", ""),
            root_dir=payload.get("rootDir"),
        )
    if operation == "list_snapshots":
        from misp import snapshots

        return snapshots.list_snapshots(payload.get("rootDir"))
    if operation == "load_snapshot":
        from misp import snapshots

        return snapshots.load_snapshot(payload["snapshotId"], root_dir=payload.get("rootDir"))
    if operation == "update_snapshot_note":
        from misp import snapshots

        return snapshots.update_note(
            payload["snapshotId"],
            payload.get("note", ""),
            root_dir=payload.get("rootDir"),
        )
    if operation == "delete_snapshot":
        from misp import snapshots

        return snapshots.delete_snapshot(
            payload["snapshotId"],
            root_dir=payload.get("rootDir"),
        )
    if operation == "clear_snapshots":
        from misp import snapshots

        return snapshots.clear_snapshots(
            root_dir=payload.get("rootDir"),
        )
    if operation == "latest_hardware_result":
        from misp.log_export import latest_hardware_result

        return latest_hardware_result()
    if operation == "export_logs":
        from misp.log_export import export_logs

        return export_logs(
            payload["path"],
            app_data_dir=payload.get("appDataDir"),
            misp_data_dir=payload.get("mispDataDir"),
        )
    raise ValueError("unknown operation")


def main() -> None:
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="strict")
        sys.stdout.reconfigure(encoding="utf-8", errors="strict", newline="\n")
    except (AttributeError, ValueError):
        pass
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            response = {"ok": True, "data": dispatch(json.loads(line))}
        except Exception as error:
            response = {"ok": False, "error": str(error) or error.__class__.__name__}
        try:
            print(json.dumps(response, ensure_ascii=False, allow_nan=False), flush=True)
        except BrokenPipeError:
            return


if __name__ == "__main__":
    main()
