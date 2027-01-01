"""Export local Studio diagnostics and hardware job logs into a ZIP archive."""
from __future__ import annotations

import json
import os
import secrets
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from misp import snapshots

_JOB_LOG_FILES = ("progress.log", "result.json", "job.json", "sound-flash-record.json")


def latest_hardware_result() -> dict[str, Any]:
    from misp.sound_flash import work_root

    candidates = list((work_root() / "jobs").glob("*/result.json"))
    candidates.extend((_local_app_data() / "MISPStudio/flash-work/jobs").glob("*/result.json"))
    if not candidates:
        return {"available": False}
    log = max(candidates, key=lambda item: item.stat().st_mtime_ns)
    result = json.loads(log.read_text(encoding="utf-8"))
    return {"available": True, "title": str(result.get("op", log.parent.name)),
            "exitCode": 0 if result.get("success") else result.get("exitCode", 1),
            "detail": result.get("error") or result.get("status", ""), "path": str(log)}


def _local_app_data() -> Path:
    base = snapshots._windows_local_appdata()
    if base is not None:
        return base
    configured = os.environ.get("LOCALAPPDATA")
    if configured and configured.strip():
        return Path(configured).expanduser()
    return Path.home()


def _collect_log_files(app_data_dir: Path, misp_data_dir: Path) -> list[tuple[Path, str]]:
    files: list[tuple[Path, str]] = []

    for name in ("desktop.log", "desktop.previous.log"):
        candidate = app_data_dir / name
        if candidate.is_file():
            files.append((candidate, f"desktop/{name}"))

    client_log = misp_data_dir / "client.log"
    if client_log.is_file():
        files.append((client_log, "desktop/client.log"))

    jobs_dir = misp_data_dir / "flash-work" / "jobs"
    if jobs_dir.is_dir():
        for job_dir in sorted(jobs_dir.iterdir(), key=lambda path: path.name):
            if not job_dir.is_dir():
                continue
            for name in _JOB_LOG_FILES:
                candidate = job_dir / name
                if candidate.is_file():
                    files.append((candidate, f"hardware/jobs/{job_dir.name}/{name}"))

    return files


def export_logs(
    output_path: Any,
    *,
    app_data_dir: Any = None,
    misp_data_dir: Any = None,
) -> dict[str, Any]:
    """Create a ZIP archive containing current desktop/hardware logs."""
    if not isinstance(output_path, (str, os.PathLike)):
        raise ValueError("output path must be a string")
    target = Path(output_path).expanduser()
    if not str(target).strip():
        raise ValueError("output path must not be empty")
    target = target.absolute()
    parent = target.parent
    if not parent.is_dir():
        raise ValueError(f"output directory does not exist: {parent}")
    if target.exists() and target.is_dir():
        raise ValueError(f"output path is a directory: {target}")

    if app_data_dir is None or misp_data_dir is None:
        local = _local_app_data()
        if app_data_dir is None:
            app_data_dir = local / "local.misp.studio"
        if misp_data_dir is None:
            misp_data_dir = local / "MISPStudio"
    app_dir = Path(app_data_dir).expanduser()
    misp_dir = Path(misp_data_dir).expanduser()

    files = _collect_log_files(app_dir, misp_dir)
    manifest = {
        "exportedAt": int(time.time() * 1000),
        "files": [arcname for _, arcname in files],
    }

    temp = parent / f".{target.name}.tmp-{secrets.token_hex(4)}"
    try:
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "export-info.json",
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )
            for source, arcname in files:
                archive.write(source, arcname)
        os.replace(temp, target)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise

    return {
        "path": str(target),
        "fileCount": len(files),
        "size": target.stat().st_size,
    }
