"""Elevated hardware helper for MISP Studio.

This process is started on demand with administrator rights. It validates the
job file and routes the transaction to the hardware modules, teeing progress
into the job directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any, Callable, TextIO

from misp.hardware_log import ProgressLog, Tee, message_text
from tools.cfg_tool_probe import wait_for_normal_mode

JOB_VERSION = 1
MAX_JOB_BYTES = 256 * 1024
EXTRACT_JOB_FOLDER = ".misp-jobs"


class JobError(Exception):
    pass


def extract_output(job_dir: Path, job: dict[str, Any]) -> Path:
    if "firmwarePath" in job:
        output = Path(str(job["firmwarePath"]))
        expected = job_dir.parent.parent / f"{job_dir.name}.bin"
        if (
            job_dir.parent.name != EXTRACT_JOB_FOLDER
            or output != expected
            or not job_dir.name.startswith("misp-firmware-")
        ):
            raise JobError("extract firmware path is outside the expected destination")
        return output
    # Prepared jobs from earlier versions can still run and save one image.
    backup = Path(str(job.get("backupDir", "")))
    if not backup.is_absolute() or backup.resolve().parent != job_dir:
        raise JobError("extract backup directory is outside the job directory")
    return backup / "backup.bin"


def _write_result(job_dir: Path, result: dict[str, Any]) -> None:
    target = job_dir / "result.json"
    temp = target.with_name(f".result.json.tmp-{secrets.token_hex(4)}")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, target)


def _resource_root() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if isinstance(base, str) and base:
        return Path(base)
    return Path(__file__).resolve().parents[1]


def _prepare_import_paths() -> None:
    root = _resource_root()
    extras = [root / "tools", root / "jl-uboot-tool", root / "tools" / "_vendored"]
    if not getattr(sys, "frozen", False):
        extras.append(root / "builds" / "overnight" / "pylib")
    for extra in extras:
        if extra.is_dir() and str(extra) not in sys.path:
            sys.path.insert(0, str(extra))
    # windows_uboot imports these by bare module name after adding its own
    # paths. Preload them as top-level modules for frozen builds as well.
    aliases = {}
    for name in ("windows_devices", "windows_scsi", "windows_usbip"):
        try:
            module = __import__(f"tools.{name}", fromlist=[name])
            aliases[name] = module
        except Exception:
            continue
    for name, module in aliases.items():
        sys.modules.setdefault(name, module)


def run_windows_uboot(args: list[str], progress: TextIO) -> int:
    """Invoke the existing verified CLI in-process and tee its output."""
    _prepare_import_paths()
    from tools import windows_uboot

    old_argv = sys.argv
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    tee_out = Tee(progress, old_stdout)
    tee_err = Tee(progress, old_stderr)
    sys.argv = ["windows_uboot.py", *args]
    sys.stdout = tee_out
    sys.stderr = tee_err
    try:
        try:
            result = windows_uboot.main()
            code = 0 if result is None else int(result)
        except SystemExit as exit_error:
            value = exit_error.code
            if value is None:
                code = 0
            elif isinstance(value, int):
                code = value
            else:
                tee_err.write(str(value) + "\n")
                code = 1
        except Exception as error:  # keep the job protocol alive on unexpected errors
            tee_err.write(f"{error.__class__.__name__}: {error}\n")
            code = 1
    finally:
        try:
            tee_out.flush()
            tee_err.flush()
        finally:
            sys.argv = old_argv
            sys.stdout = old_stdout
            sys.stderr = old_stderr
    return code


def _validate_job(job_path: Path) -> tuple[Path, dict[str, Any]]:
    if not job_path.is_absolute() or not job_path.is_file():
        raise JobError("job path must be an existing absolute file")
    if job_path.name != "job.json":
        raise JobError("job file must be named job.json")
    if job_path.stat().st_size > MAX_JOB_BYTES:
        raise JobError("job file is too large")
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise JobError(f"invalid job JSON: {error}") from None
    if not isinstance(job, dict) or job.get("version") != JOB_VERSION:
        raise JobError("unsupported job version")
    job_dir = job_path.parent.resolve()
    op = job.get("op")
    if op == "extract":
        output = extract_output(job_dir, job)
        if output.exists():
            raise JobError("extract firmware file already exists")
        return job_dir, job
    raise JobError("unsupported job operation")


def run_job(
    job_path: Path,
    *,
    runner: Callable[[list[str], TextIO], int] | None = None,
    normal_mode_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    started = time.time()
    job_path = job_path.resolve() if job_path.is_absolute() else job_path
    job_dir = job_path.parent
    path = job_dir / "progress.log"
    with ProgressLog(path, "a") as progress:
        try:
            job_dir, job = _validate_job(job_path)
        except JobError as error:
            progress.write(f"[error] {error}\n")
            progress.flush()
            result = {
                "version": JOB_VERSION,
                "op": None,
                "success": False,
                "exitCode": 2,
                "error": str(error),
                "startedAt": started,
                "finishedAt": time.time(),
                "warnings": [],
            }
            _write_result(job_dir, result)
            return result

        op = job["op"]
        output = extract_output(job_dir, job)
        args = ["dump", "--switch", str(output)]
        progress.write(f"[job] {op}\n")
        progress.flush()

        run = runner or run_windows_uboot
        firmware_sha = None
        try:
            if "firmwarePath" not in job:
                output.parent.mkdir(exist_ok=True)
            exit_code = run(args, progress)
            if exit_code == 0:
                with output.open("rb") as stream:
                    firmware_sha = hashlib.file_digest(stream, "sha256").hexdigest()
        except Exception as error:
            progress.write(f"[error] {error.__class__.__name__}: {error}\n")
            progress.flush()
            exit_code = 1
        warnings: list[str] = []
        normal_restored: bool | None = None
        if exit_code == 0:
            progress.write("[status] Waiting for normal USB mode\n")
            check = normal_mode_check or wait_for_normal_mode
            try:
                normal_restored = bool(check())
            except Exception:
                normal_restored = None
            if normal_restored is False:
                warnings.append(
                    "Normal-mode USB 3654:4655 did not reappear after reset; check the speaker state and USB cable connection."
                )
                progress.write(f"[warning] {warnings[-1]}\n")
                progress.flush()
            elif normal_restored is True:
                progress.write("[status] Normal-mode USB 3654:4655 restored\n")
                progress.flush()
        progress.flush()
        log_text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        result = {
            "version": JOB_VERSION,
            "op": op,
            "success": exit_code == 0,
            "exitCode": exit_code,
            "error": None if exit_code == 0 else _last_error(log_text),
            "startedAt": started,
            "finishedAt": time.time(),
            "normalModeRestored": normal_restored,
            "warnings": warnings,
        }
        if firmware_sha is not None:
            result["firmwareSha256"] = firmware_sha
        _write_result(job_dir, result)
        return result


def _last_error(log_text: str) -> str:
    lines = [message_text(line.strip()) for line in log_text.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("[error]") or "error" in line.lower() or "fail" in line.lower() or "denied" in line.lower():
            return line[:600]
    return lines[-1][:600] if lines else "hardware operation failed"


def run_sound_flash_job(
    job_path: Path,
    *,
    session_factory=None,
    normal_mode_check=None,
) -> dict[str, Any]:
    """Verify the staged input before opening the sound flash session."""
    from misp import sound_flash
    from misp.tuning import normalize_document

    job_path = job_path.resolve()
    job_dir = job_path.parent
    progress_path = job_dir / "progress.log"
    # A stale launch must never overwrite a previous attempt's recovery records.
    if (job_dir / "result.json").exists() or (job_dir / "attempt-started").exists():
        raise JobError("This attempt already ran. Start a new job to read the device again.")
    try:
        if job_path.name != "job.json" or not job_path.is_file() or job_path.stat().st_size > MAX_JOB_BYTES:
            raise JobError("invalid sound flash job path")
        job = json.loads(job_path.read_text(encoding="utf-8"))
        if not isinstance(job, dict) or job.get("version") != sound_flash.DEVICE_TUNING_JOB_VERSION or job.get("op") != "sound_flash":
            raise JobError("unsupported sound flash job format")
        if Path(str(job.get("jobDir", ""))).resolve() != job_dir.resolve():
            raise JobError("jobDir mismatch")
        job_id = str(job.get("id", ""))
        request = (job_dir / "requested-tuning.json").read_bytes()
        if sound_flash.sha256_hex(request) != job.get("tuningSha256"):
            raise JobError("The staged tuning does not match the confirmed tuning")
        requested_tuning = normalize_document(json.loads(request))
        if not requested_tuning["configs"]:
            raise JobError("invalid staged tuning document")
    except Exception as error:
        with ProgressLog(progress_path, "a") as progress:
            progress.write(f"[error] {error}\n")
        result = {
            "jobId": "",
            "op": "sound_flash",
            "status": "failed",
            "success": False,
            "exitCode": 2,
            "error": str(error),
            "startedAt": time.time(),
            "finishedAt": time.time(),
            "warnings": [],
        }
        sound_flash._atomic_write_json(job_dir / "result.json", result)
        return result

    try:
        (job_dir / "attempt-started").touch(exist_ok=False)
    except FileExistsError:
        raise JobError("This attempt already ran. Start a new job to read the device again.") from None
    with ProgressLog(progress_path, "w") as progress:
        result = sound_flash.run_sound_flash_session(
            job_dir,
            job_id,
            progress,
            session_factory=session_factory,
            normal_mode_check=normal_mode_check,
            requested_tuning=requested_tuning,
        )
    return result


def self_check() -> dict[str, Any]:
    """Verify bundled imports and loader data without opening any device."""
    _prepare_import_paths()
    from misp import sound_flash  # noqa: F401
    from misp.firmware import build_device_sound_target  # noqa: F401
    from tools import windows_uboot

    import serial  # noqa: F401
    import yaml

    root = _resource_root()
    data = root / "jl-uboot-tool" / "data"
    spec_all = yaml.safe_load((data / "usb-loaders.yaml").read_text(encoding="utf-8"))
    chips = yaml.safe_load((data / "chips.yaml").read_text(encoding="utf-8"))
    spec = spec_all["br28"]
    loader = data / spec["file"]
    if not loader.is_file():
        raise RuntimeError(f"BR28 loader data missing: {loader}")
    if "br28" not in chips:
        raise RuntimeError("BR28 chip data missing")
    return {
        "ok": True,
        "windowsUboot": Path(windows_uboot.__file__).name,
        "loader": str(loader),
        "loaderSize": loader.stat().st_size,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", nargs="?", help="absolute path to job.json")
    parser.add_argument("--self-check", action="store_true", help="verify bundled modules and data without opening devices")
    args = parser.parse_args(argv)
    if args.self_check:
        try:
            print(json.dumps(self_check(), ensure_ascii=False))
            return 0
        except Exception as error:
            print(f"self-check failed: {error}", file=sys.stderr)
            return 2
    if not args.job:
        parser.error("a job path is required")
    job_path = Path(args.job)
    try:
        is_sound_flash = False
        if job_path.is_file():
            try:
                head = json.loads(job_path.read_text(encoding="utf-8"))
                is_sound_flash = isinstance(head, dict) and head.get("op") == "sound_flash"
            except Exception:
                is_sound_flash = False
        result = run_sound_flash_job(job_path) if is_sound_flash else run_job(job_path)
    except Exception as error:
        print(f"hardware helper failed: {error}", file=sys.stderr)
        return 2
    return 0 if result.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
