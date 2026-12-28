"""Hardware job preparation and result verification for MISP Studio.

The actual USB/SCSI access lives in the ``tools/windows_uboot.py``
CLI. This module creates restricted job files, runs read-only preflight checks
and verifies artifacts afterwards. No code here opens a device.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from misp.firmware import (
    IMAGE_SIZE,
    _absolute_dir,
    _absolute_file,
    _sha256,
)
from misp.tuning import load_stream, validate
from misp.hardware_helper import EXTRACT_JOB_FOLDER, JobError, extract_output
from tools.build_tuning import extract_import_stream_bytes

JOB_VERSION = 1
MAX_JOB_BYTES = 256 * 1024
MAX_LOG_BYTES = 4 * 1024 * 1024


def _write_json_atomic(path: Path, payload: Any) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temp = path.with_name(f".{path.name}.tmp-{secrets.token_hex(4)}")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def _read_json(path: Path, label: str) -> Any:
    try:
        info = os.lstat(path)
    except OSError:
        raise ValueError(f"{label} does not exist: {path}") from None
    if not os.path.isfile(path) or os.path.getsize(path) > MAX_JOB_BYTES:
        raise ValueError(f"{label} is invalid")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read {label}: {error}") from None


def _job_paths(job_path: Any) -> tuple[Path, dict[str, Any], Path, Path]:
    raw = _absolute_file(job_path, "job")
    job = _read_json(raw, "job file")
    from misp.sound_flash import DEVICE_TUNING_JOB_VERSION

    if not isinstance(job, dict) or (job.get("op"), job.get("version")) not in (
        ("extract", JOB_VERSION), ("sound_flash", DEVICE_TUNING_JOB_VERSION)
    ):
        raise ValueError("unsupported hardware job format")
    return raw, job, raw.parent / "progress.log", raw.parent / "result.json"


def _preflight_device() -> dict[str, Any]:
    """Read-only check that the normal-mode speaker is exported or UBOOT exists."""
    if sys.platform != "win32":
        raise ValueError("Hardware extraction and flashing are only supported on Windows.")
    try:
        from tools.windows_devices import find_uboot_paths
    except Exception as error:  # pragma: no cover - platform specific
        raise ValueError(f"Failed to load Windows device enumeration module: {error}") from None
    try:
        paths = find_uboot_paths()
    except OSError as error:
        raise ValueError(f"Failed to enumerate UBOOT disks: {error}") from None
    if len(paths) > 1:
        raise ValueError("Multiple UBOOT interfaces found; connect only one target speaker.")
    if len(paths) == 1:
        return {"ok": True, "state": "uboot"}

    try:
        from tools.windows_usbip import find_shared_speaker
    except Exception as error:  # pragma: no cover - platform specific
        raise ValueError(f"Failed to load USB/IP detection module: {error}") from None
    try:
        busid = find_shared_speaker()
    except Exception as error:
        message = str(error)
        if "Expected one shared" in message or "found 0" in message:
            raise ValueError(
                "No shared normal-mode speaker found (3654:4655). Make sure the speaker is connected directly to this PC with a USB data cable. "
                "If Windows already detects the speaker, run usbipd bind --busid <BUSID> in an administrator PowerShell and retry detection."
            ) from None
        if "connect" in message.lower() or "refused" in message.lower() or "timed out" in message.lower():
            raise ValueError(
                "Cannot reach the local usbipd-win service (127.0.0.1:3240). Check that the usbipd service is running.\n"
                f"{type(error).__name__}: {message}"
            ) from None
        raise ValueError(f"Device connection preflight failed: {message}") from None
    return {"ok": True, "state": "normal-shared", "busid": busid.rstrip(b"\0").decode("ascii")}


def check_device() -> dict[str, Any]:
    """Read-only device connection check for the maintenance dialog."""
    return _preflight_device()


def extract_prepare(output_dir: Any) -> dict[str, Any]:
    """Validate the destination and create a job for elevated extraction."""
    parent = _absolute_dir(output_dir, "output").resolve()
    _preflight_device()
    jobs = parent / EXTRACT_JOB_FOLDER
    jobs.mkdir(exist_ok=True)
    if jobs.resolve() != jobs:
        raise ValueError("Extraction job directory must not point elsewhere")
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for _ in range(8):
        job_id = secrets.token_hex(4)
        name = f"misp-firmware-{timestamp}-{job_id}"
        job_dir = jobs / name
        firmware = parent / f"{name}.bin"
        if firmware.exists():
            continue
        try:
            job_dir.mkdir(parents=False, exist_ok=False)
            break
        except FileExistsError:
            continue
    else:
        raise ValueError("Failed to create extraction job directory")
    job = {
        "version": JOB_VERSION,
        "op": "extract",
        "id": job_id,
        "createdAt": _now_ms(),
        "firmwarePath": str(firmware),
    }
    _write_json_atomic(job_dir / "job.json", job)
    (job_dir / "progress.log").write_text("", encoding="utf-8")
    return {
        "op": "extract",
        "jobPath": str(job_dir / "job.json"),
        "jobDir": str(job_dir),
        "firmwarePath": str(firmware),
        "progressPath": str(job_dir / "progress.log"),
        "resultPath": str(job_dir / "result.json"),
    }


def _record_snapshot(job_dir: Path, document: dict, kind: str, warnings: list[str], root) -> str | None:
    """Record each completed job once, even if the user later deletes its snapshot."""
    from misp import snapshots

    marker = job_dir / "snapshot-saved.json"
    try:
        if marker.exists():
            sid = _read_json(marker, "snapshot marker")["snapshotId"]
            return sid if any(item["id"] == sid for item in snapshots.list_snapshots(root)) else None
        sid = snapshots.save_snapshot(document=document, kind=kind, root_dir=root)["id"]
        _write_json_atomic(marker, {"snapshotId": sid})
        return sid
    except Exception as error:
        warnings.append(f"Hardware verification passed, but saving the local snapshot failed: {error}. Do not repeat the hardware operation.")
        return None


def extract_finish(job_path: Any, snapshots_root: Any = None) -> dict[str, Any]:
    raw, job, _progress, result_path = _job_paths(job_path)
    if job["op"] != "extract":
        raise ValueError("job is not an extraction job")
    result = _read_json(result_path, "hardware result")
    if not isinstance(result, dict):
        raise ValueError("hardware result is invalid")
    progress_text = _read_progress(raw.parent)
    if result.get("exitCode") != 0 or not result.get("success"):
        detail = result.get("error") or _tail(progress_text) or "Firmware extraction failed"
        raise ValueError(str(detail))

    try:
        firmware = extract_output(raw.parent.resolve(), job)
    except JobError as error:
        raise ValueError(str(error)) from None
    expected_sha = result.get("firmwareSha256")
    if "firmwarePath" not in job and expected_sha is None:
        # Read completed jobs from older releases without modifying their files.
        firmware = firmware.with_name("backup1.bin")
        second = firmware.with_name("backup2.bin")
        if not second.is_file() or second.stat().st_size != IMAGE_SIZE:
            raise ValueError("Older extraction result is missing a complete backup2.bin")
        expected_sha = _sha256(second.read_bytes())
    if not firmware.is_file() or firmware.stat().st_size != IMAGE_SIZE:
        raise ValueError("Extraction result is missing a complete 2 MiB firmware image")
    data = firmware.read_bytes()
    if len(data) != IMAGE_SIZE:
        raise ValueError("Extracted firmware image is not 2 MiB")
    digest = _sha256(data)
    if digest != expected_sha:
        raise ValueError("Firmware image hash mismatch with checksum; refusing to continue")
    warns = result.get("warnings") if isinstance(result.get("warnings"), list) else []
    finished = {
        "baseline": {"path": str(firmware), "size": len(data), "sha256": digest},
        "jobPath": str(raw),
        "logPath": str(raw.parent / "progress.log"),
        "normalModeRestored": result.get("normalModeRestored"),
        "warnings": [str(item) for item in warns],
    }
    stream_path = raw.parent / "stream.bin" if "firmwarePath" in job else firmware.with_name("stream.bin")
    try:
        stream = extract_import_stream_bytes(data)
        stream_path.write_bytes(stream)
        document = load_stream(str(stream_path))
        if "firmwarePath" in job:
            document["name"] = firmware.stem
        validate(document)
    except (ValueError, OSError) as error:
        return {**finished, "importError": str(error)}
    sid = _record_snapshot(raw.parent, document, "extract", finished["warnings"], snapshots_root)
    return {
        **finished,
        "snapshotId": sid,
        "snapshotSaved": sid is not None,
        "document": document,
        "source": {
            "path": str(stream_path),
            "kind": "image",
            "size": len(data),
            "sha256": digest,
        },
        "streamPath": str(stream_path),
    }


def read_progress(job_path: Any) -> dict[str, Any]:
    raw, _job, progress, result_path = _job_paths(job_path)
    lines = []
    if progress.is_file():
        size = progress.stat().st_size
        with progress.open("rb") as handle:
            if size > MAX_LOG_BYTES:
                handle.seek(size - MAX_LOG_BYTES)
            lines = handle.read().decode("utf-8", errors="replace").splitlines()
    return {
        "lines": lines,
        "done": result_path.is_file(),
    }


def _read_progress(job_dir: Path) -> str:
    path = job_dir / "progress.log"
    if not path.is_file():
        return ""
    data = path.read_bytes()[:MAX_LOG_BYTES]
    return data.decode("utf-8", errors="replace")


def _tail(text: str, limit: int = 600) -> str:
    text = text.strip()
    return text[-limit:] if len(text) > limit else text


def _now_ms() -> int:
    import time

    return int(time.time() * 1000)


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    temp = path.with_name(f".{path.name}.tmp-{secrets.token_hex(4)}")
    temp.write_bytes(data)
    os.replace(temp, path)


def _new_sound_job_dir(work_root_dir: Any) -> Path:
    from misp import sound_flash

    parent = Path(work_root_dir) if work_root_dir is not None else sound_flash.work_root() / "jobs"
    parent = parent.resolve()
    parent.mkdir(parents=True, exist_ok=True)
    for _ in range(8):
        candidate = parent / f"job-{secrets.token_hex(4)}"
        try:
            candidate.mkdir()
        except FileExistsError:
            continue
        return candidate
    raise ValueError("Failed to create flash job directory")


def prepare_device_tuning(document: Any, work_root_dir: Any = None) -> dict[str, Any]:
    from misp import sound_flash
    from misp.tuning import normalize_document

    document = normalize_document(document)
    if not document["configs"]:
        raise ValueError("The selected tuning has no supported parameters")
    if sound_flash.has_running_sound_flash_helper() is not None:
        raise ValueError("Previous flash process is still running; wait for it to exit before flashing again")
    _preflight_device()
    job_dir = _new_sound_job_dir(work_root_dir)
    request = json.dumps(document, ensure_ascii=False, allow_nan=False).encode("utf-8")
    _write_bytes_atomic(job_dir / "requested-tuning.json", request)
    job = {
        "version": sound_flash.DEVICE_TUNING_JOB_VERSION,
        "op": "sound_flash",
        "id": secrets.token_hex(8),
        "createdAt": _now_ms(),
        "jobDir": str(job_dir),
        "tuningSha256": _sha256(request),
    }
    _write_json_atomic(job_dir / "job.json", job)
    (job_dir / "progress.log").touch()
    return {
        "op": "sound_flash",
        "jobPath": str(job_dir / "job.json"),
        "jobDir": str(job_dir),
        "progressPath": str(job_dir / "progress.log"),
        "resultPath": str(job_dir / "result.json"),
    }


def _verify_device_tuning(job_dir: Path, job: dict, result: dict) -> tuple[dict, bytes, list[int]]:
    from misp import sound_flash
    from misp.firmware import build_device_sound_target

    request = (job_dir / "requested-tuning.json").read_bytes()
    if _sha256(request) != job.get("tuningSha256"):
        raise ValueError("The confirmed tuning changed during the hardware job")
    baseline = (job_dir / "baseline.bin").read_bytes()
    target = (job_dir / "target.bin").read_bytes()
    rebuilt, document = build_device_sound_target(baseline, json.loads(request))
    if target != rebuilt or _read_json(job_dir / "document.json", "applied tuning") != document:
        raise ValueError("Flashed target does not match the complete tuning rebuilt from the device baseline")
    layout = sound_flash.detect_image_layout(baseline).layout
    size = sound_flash.SECTOR_SIZE
    offsets = [offset for offset in sound_flash.sectors_for_layout(layout)
               if baseline[offset:offset + size] != target[offset:offset + size]]
    marker = sound_flash.PASS_MARKER if offsets else sound_flash.NO_CHANGES_MARKER
    expected = {
        "offsets": offsets,
        "baselineSha256": _sha256(baseline),
        "targetSha256": _sha256(target),
        "sectorSize": size,
    }
    record = _read_json(job_dir / "sound-flash-record.json", "flash record")
    if (result.get("status") != ("written" if offsets else "unchanged")
            or marker not in _read_progress(job_dir)
            or any(result.get(key) != value or record.get(key) != value for key, value in expected.items())):
        raise ValueError("The flash record does not match the verified device tuning plan")
    captures = job_dir / "sound-captures"
    for offset in offsets:
        if ((captures / f"baseline-{offset:06x}.bin").read_bytes() != baseline[offset:offset + size]
                or (captures / f"readback-{offset:06x}.bin").read_bytes() != target[offset:offset + size]):
            raise ValueError(f"Device flash verification failed at sector {offset:#x}")
    return document, target, offsets


def sound_flash_finish(job_path: Any, snapshots_root: Any = None) -> dict[str, Any]:
    """Verify the job's plan and readback before saving its local snapshot."""
    from misp import sound_flash

    raw = _absolute_file(job_path, "job")
    job_dir = raw.parent.resolve()
    job = _read_json(raw, "job file")
    if not isinstance(job, dict) or job.get("version") != sound_flash.DEVICE_TUNING_JOB_VERSION or job.get("op") != "sound_flash":
        raise ValueError("Unsupported sound flash job")
    if Path(str(job.get("jobDir", ""))).resolve() != job_dir:
        raise ValueError("Job directory does not match job.json")

    result_path = job_dir / "result.json"
    if not result_path.is_file():
        raise ValueError("Hardware job did not produce a result file (it may have been cancelled or exited abnormally); check the job log and do not retry flashing immediately")
    result = _read_json(result_path, "sound flash result")
    if not isinstance(result, dict) or result.get("jobId") != job.get("id"):
        raise ValueError("Flash result file does not match the current job (jobId mismatch); refusing to confirm success")
    if result.get("status") not in ("written", "unchanged") or not result.get("success") or result.get("exitCode") != 0:
        raise ValueError(str(result.get("error") or "Flash did not complete (not retried automatically; check the device and job log)"))

    document, target_bytes, offsets = _verify_device_tuning(job_dir, job, result)
    target_sha = _sha256(target_bytes)
    warnings = [str(w) for w in (result.get("warnings") or [])]
    sid = _record_snapshot(job_dir, document, "flash", warnings, snapshots_root) if offsets else None

    return {
        "verified": True,
        "status": result["status"],
        "jobPath": str(raw),
        "jobDir": str(job_dir),
        "targetSha256": target_sha,
        "offsets": offsets,
        "sectorCount": len(offsets),
        "sectorSize": sound_flash.SECTOR_SIZE,
        "logPath": str(job_dir / "progress.log"),
        "normalModeRestored": result.get("normalModeRestored"),
        "warnings": warnings,
        "snapshotId": sid,
        "snapshotSaved": sid is not None,
    }
