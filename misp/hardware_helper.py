"""Elevated hardware helper for MISP Studio.

This process is started on demand with administrator rights. It does not
contain any device protocol logic: it validates the job file and invokes the
``tools/windows_uboot.py`` CLI, teeing its output into the job directory.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any, Callable, TextIO

JOB_VERSION = 1
MAX_JOB_BYTES = 256 * 1024
EXTRACT_JOB_FOLDER = ".misp-jobs"
PASS_MARKER = "PASS: baseline and readback verified for every planned sector."


class JobError(Exception):
    pass


def _job_dir(job_path: Path) -> Path:
    return job_path.parent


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


class _Tee(io.TextIOBase):
    def __init__(self, progress: TextIO, original: TextIO):
        self._progress = progress
        self._original = original
        self._buffer = ""

    def write(self, text: str) -> int:
        if not text:
            return 0
        try:
            self._original.write(text)
        except Exception:
            pass
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._progress.write(line + "\n")
            self._progress.flush()
        return len(text)

    def flush(self) -> None:
        try:
            self._original.flush()
        except Exception:
            pass
        if self._buffer:
            self._progress.write(self._buffer + "\n")
            self._progress.flush()
            self._buffer = ""
        self._progress.flush()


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
    tee_out = _Tee(progress, old_stdout)
    tee_err = _Tee(progress, old_stderr)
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


def wait_for_normal_mode(timeout: float = 12.0) -> bool:
    """Wait until the ordinary USB serial speaker interface reappears."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            from tools.cfg_tool_probe import find_speaker_ports

            if find_speaker_ports():
                return True
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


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
    if op == "flash":
        artifact = Path(str(job.get("artifactDir", "")))
        plan = Path(str(job.get("planPath", "")))
        if not artifact.is_absolute() or not plan.is_absolute() or not plan.is_file():
            raise JobError("flash job paths are invalid")
        if job_dir.parent != artifact.resolve():
            raise JobError("flash job is outside its artifact directory")
        try:
            plan.resolve().relative_to(artifact.resolve())
        except ValueError:
            raise JobError("flash plan is outside its artifact directory") from None
        import hashlib

        plan_sha = hashlib.sha256(plan.read_bytes()).hexdigest()
        if plan_sha != job.get("planSha256"):
            raise JobError("flash plan changed after it was confirmed")
        try:
            plan_json = json.loads(plan.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise JobError(f"invalid flash plan: {error}") from None
        if not isinstance(plan_json, dict):
            raise JobError("invalid flash plan")
        if (
            plan_json.get("baseline_sha256") != job.get("baselineSha256")
            or plan_json.get("target_sha256") != job.get("targetSha256")
        ):
            raise JobError("flash plan target hashes do not match the job")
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
    with path.open("a", encoding="utf-8", newline="\n") as progress:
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
        if op == "extract":
            output = extract_output(job_dir, job)
            args = ["dump", "--switch", str(output)]
        else:
            args = ["flash", "--switch", str(Path(job["planPath"]))]
        progress.write(f"[job] {op}\n")
        progress.flush()

        run = runner or run_windows_uboot
        firmware_sha = None
        try:
            if op == "extract" and "firmwarePath" not in job:
                output.parent.mkdir(exist_ok=True)
            exit_code = run(args, progress)
            if op == "extract" and exit_code == 0:
                with output.open("rb") as stream:
                    firmware_sha = hashlib.file_digest(stream, "sha256").hexdigest()
        except Exception as error:
            progress.write(f"[error] {error.__class__.__name__}: {error}\n")
            progress.flush()
            exit_code = 1
        warnings: list[str] = []
        normal_restored: bool | None = None
        if exit_code == 0:
            check = normal_mode_check or wait_for_normal_mode
            try:
                normal_restored = bool(check())
            except Exception:
                normal_restored = None
            if normal_restored is False:
                warnings.append(
                    "复位后未检测到普通模式 USB 3654:4655 重新出现，请检查音箱状态与数据线连接。"
                )
                progress.write(f"[warning] {warnings[-1]}\n")
                progress.flush()
            elif normal_restored is True:
                progress.write("[status] 普通模式 USB 3654:4655 已恢复\n")
                progress.flush()
        # Check the verified pass marker for flash jobs from the actual log.
        progress.flush()
        log_text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        if op == "flash" and exit_code == 0 and PASS_MARKER not in log_text:
            warnings.append("刷入输出缺少 PASS 验证标记，请核对日志。")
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
    lines = [line.strip() for line in log_text.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("[error]") or "error" in line.lower() or "失败" in line or "denied" in line.lower():
            return line[:600]
    return lines[-1][:600] if lines else "hardware operation failed"


def run_sound_flash_job(
    job_path: Path,
    *,
    session_factory=None,
    normal_mode_check=None,
) -> dict[str, Any]:
    """Run a version-2 sound_flash job via the independent sound flash module.

    Target hash verification happens inside ``run_sound_flash_session`` BEFORE
    opening any device session. Progress log is written fresh (``"w"``) so stale
    PASS lines can never leak into a result.
    """
    from misp import sound_flash

    job_path = job_path.resolve() if job_path.is_absolute() else job_path.resolve()
    job_dir = job_path.parent
    progress_path = job_dir / "progress.log"
    result = None
    try:
        if job_path.name != "job.json" or not job_path.is_file() or job_path.stat().st_size > MAX_JOB_BYTES:
            raise JobError("invalid sound flash job path")
        job = json.loads(job_path.read_text(encoding="utf-8"))
        if not isinstance(job, dict) or job.get("version") != 2 or job.get("op") != "sound_flash":
            raise JobError("unsupported sound flash job format")
        if Path(str(job.get("jobDir", ""))).resolve() != job_dir.resolve():
            raise JobError("jobDir mismatch")
        target_path = (job_dir / str(job.get("targetImage", ""))).resolve()
        if target_path.parent != job_dir.resolve() or target_path.name != "target.bin":
            raise JobError("invalid staged target path")
        if not target_path.is_file() or target_path.stat().st_size != sound_flash.IMAGE_SIZE:
            raise JobError("staged target image missing or wrong size")
        target_bytes = target_path.read_bytes()
        job_id = str(job.get("id", ""))
        target_sha = str(job.get("targetSha256", ""))
    except Exception as error:
        with progress_path.open("a", encoding="utf-8", newline="\n") as progress:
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

    with progress_path.open("w", encoding="utf-8", newline="\n") as progress:
        result = sound_flash.run_sound_flash_session(
            job_dir,
            target_bytes,
            target_sha,
            job_id,
            progress,
            session_factory=session_factory,
            normal_mode_check=normal_mode_check,
        )
    return result


def self_check() -> dict[str, Any]:
    """Verify bundled imports and loader data without opening any device."""
    _prepare_import_paths()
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
        is_sound_v2 = False
        if job_path.is_file():
            try:
                head = json.loads(job_path.read_text(encoding="utf-8"))
                is_sound_v2 = isinstance(head, dict) and head.get("op") == "sound_flash"
            except Exception:
                is_sound_v2 = False
        result = run_sound_flash_job(job_path) if is_sound_v2 else run_job(job_path)
    except Exception as error:
        print(f"hardware helper failed: {error}", file=sys.stderr)
        return 2
    return 0 if result.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
