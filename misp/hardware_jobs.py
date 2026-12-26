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
    SECTOR_SIZE,
    _absolute_dir,
    _absolute_file,
    _sha256,
    validate_plan_files,
)
from misp.worker import load_stream, validate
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
    if not isinstance(job, dict) or job.get("version") != JOB_VERSION:
        raise ValueError("unsupported hardware job format")
    if job.get("op") not in ("extract", "flash"):
        raise ValueError("unsupported hardware job operation")
    return raw, job, raw.parent / "progress.log", raw.parent / "result.json"


def _preflight_device() -> dict[str, Any]:
    """Read-only check that the normal-mode speaker is exported or UBOOT exists."""
    if sys.platform != "win32":
        raise ValueError("硬件提取与刷入仅支持 Windows。")
    try:
        from tools.windows_devices import find_uboot_paths
    except Exception as error:  # pragma: no cover - platform specific
        raise ValueError(f"无法加载 Windows 设备枚举模块：{error}") from None
    try:
        paths = find_uboot_paths()
    except OSError as error:
        raise ValueError(f"无法枚举 UBOOT 磁盘接口：{error}") from None
    if len(paths) > 1:
        raise ValueError("发现多个 UBOOT 接口，请只连接一台目标音箱。")
    if len(paths) == 1:
        return {"ok": True, "state": "uboot"}

    try:
        from tools.windows_usbip import find_shared_speaker
    except Exception as error:  # pragma: no cover - platform specific
        raise ValueError(f"无法加载 USB/IP 检测模块：{error}") from None
    try:
        busid = find_shared_speaker()
    except Exception as error:
        message = str(error)
        if "Expected one shared" in message or "found 0" in message:
            raise ValueError(
                "未发现已共享的普通模式音箱（3654:4655）。请保持音箱关机并连接 USB 数据线，"
                "在管理员 PowerShell 中执行一次 usbipd bind --busid <BUSID>。"
            ) from None
        if "connect" in message.lower() or "refused" in message.lower() or "timed out" in message.lower():
            raise ValueError(
                "无法访问本机 usbipd-win 服务（127.0.0.1:3240）。请检查 usbipd 服务是否运行。\n"
                f"{type(error).__name__}: {message}"
            ) from None
        raise ValueError(f"设备连接预检失败：{message}") from None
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
        raise ValueError("提取任务目录不能指向其他位置")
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
        raise ValueError("无法创建提取任务目录")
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


def extract_finish(job_path: Any) -> dict[str, Any]:
    raw, job, _progress, result_path = _job_paths(job_path)
    if job["op"] != "extract":
        raise ValueError("job is not an extraction job")
    result = _read_json(result_path, "hardware result")
    if not isinstance(result, dict):
        raise ValueError("hardware result is invalid")
    progress_text = _read_progress(raw.parent)
    if result.get("exitCode") != 0 or not result.get("success"):
        detail = result.get("error") or _tail(progress_text) or "固件提取失败"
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
            raise ValueError("旧版提取结果缺少完整的 backup2.bin")
        expected_sha = _sha256(second.read_bytes())
    if not firmware.is_file() or firmware.stat().st_size != IMAGE_SIZE:
        raise ValueError("提取结果缺少完整的 2 MiB 固件镜像")
    data = firmware.read_bytes()
    if len(data) != IMAGE_SIZE:
        raise ValueError("提取的固件镜像大小不是 2 MiB")
    digest = _sha256(data)
    if digest != expected_sha:
        raise ValueError("固件镜像与校验结果不一致，拒绝继续")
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
    return {
        **finished,
        "document": document,
        "source": {
            "path": str(stream_path),
            "kind": "image",
            "size": len(data),
            "sha256": digest,
        },
        "streamPath": str(stream_path),
    }


def flash_prepare(
    artifact_dir: Any,
    plan_path: Any,
    plan_sha256: Any,
    baseline_sha256: Any,
    target_sha256: Any,
) -> dict[str, Any]:
    """Validate a confirmed build and create an elevated flash job."""
    artifact = _absolute_dir(artifact_dir, "artifact")
    plan = _absolute_file(plan_path, "flash plan")
    try:
        plan.resolve().relative_to(artifact.resolve())
    except ValueError:
        raise ValueError("flash plan is outside its artifact directory") from None
    verified = validate_plan_files(plan)
    expected = {
        "planSha256": plan_sha256,
        "baselineSha256": baseline_sha256,
        "targetSha256": target_sha256,
    }
    actual = {
        "planSha256": verified["planSha256"],
        "baselineSha256": verified["baselineSha256"],
        "targetSha256": verified["targetSha256"],
    }
    if any(not isinstance(value, str) or value != actual[key] for key, value in expected.items()):
        raise ValueError("构建产物在确认后发生变化，请重新构建再刷入。")
    _preflight_device()
    for _ in range(8):
        job_dir = artifact / f"job-{secrets.token_hex(4)}"
        try:
            job_dir.mkdir(parents=False, exist_ok=False)
            break
        except FileExistsError:
            continue
    else:
        raise ValueError("无法创建刷入任务目录")
    job = {
        "version": JOB_VERSION,
        "op": "flash",
        "id": secrets.token_hex(8),
        "createdAt": _now_ms(),
        "artifactDir": str(artifact),
        "planPath": str(plan),
        "planSha256": actual["planSha256"],
        "baselineSha256": actual["baselineSha256"],
        "targetSha256": actual["targetSha256"],
    }
    _write_json_atomic(job_dir / "job.json", job)
    (job_dir / "progress.log").write_text("", encoding="utf-8")
    return {
        "op": "flash",
        "jobPath": str(job_dir / "job.json"),
        "jobDir": str(job_dir),
        "progressPath": str(job_dir / "progress.log"),
        "resultPath": str(job_dir / "result.json"),
        "artifactDir": str(artifact),
        "planPath": str(plan),
        "offsets": verified["offsets"],
    }


def flash_finish(job_path: Any) -> dict[str, Any]:
    raw, job, _progress, result_path = _job_paths(job_path)
    if job["op"] != "flash":
        raise ValueError("job is not a flash job")
    result = _read_json(result_path, "hardware result")
    if not isinstance(result, dict):
        raise ValueError("hardware result is invalid")
    progress_text = _read_progress(raw.parent)
    if result.get("exitCode") != 0 or not result.get("success"):
        detail = result.get("error") or _tail(progress_text) or "刷入失败"
        raise ValueError(str(detail))
    if "PASS: baseline and readback verified for every planned sector." not in progress_text:
        raise ValueError("刷入日志缺少通过验证标记，拒绝确认成功。")

    plan_path = _absolute_file(job.get("planPath"), "flash plan")
    verified = validate_plan_files(plan_path)
    if (
        verified["planSha256"] != job.get("planSha256")
        or verified["baselineSha256"] != job.get("baselineSha256")
        or verified["targetSha256"] != job.get("targetSha256")
    ):
        raise ValueError("刷入计划在任务完成后与确认时不一致。")

    baseline = Path(verified["baselinePath"]).read_bytes()
    target = Path(verified["targetPath"]).read_bytes()
    captures = plan_path.with_name(f"{plan_path.stem}-captures")
    if not captures.is_dir():
        raise ValueError("刷入结果缺少基线与读回校验目录")
    sectors = []
    for offset in verified["offsets"]:
        baseline_file = captures / f"baseline-{offset:06x}.bin"
        readback_file = captures / f"readback-{offset:06x}.bin"
        if not baseline_file.is_file() or not readback_file.is_file():
            raise ValueError(f"缺少扇区 {offset:#x} 的基线或读回校验文件")
        if baseline_file.read_bytes() != baseline[offset:offset + SECTOR_SIZE]:
            raise ValueError(f"设备基线扇区校验不一致：{offset:#x}")
        if readback_file.read_bytes() != target[offset:offset + SECTOR_SIZE]:
            raise ValueError(f"设备读回扇区校验不一致：{offset:#x}")
        sectors.append({"offset": offset, "sector": offset // SECTOR_SIZE})
    warns = result.get("warnings") if isinstance(result.get("warnings"), list) else []
    return {
        "verified": True,
        "jobPath": str(raw),
        "planPath": str(plan_path),
        "artifactDir": str(Path(verified["planPath"]).parent.parent),
        "baselineSha256": verified["baselineSha256"],
        "targetSha256": verified["targetSha256"],
        "sectors": sectors,
        "capturesDir": str(captures),
        "logPath": str(raw.parent / "progress.log"),
        "normalModeRestored": result.get("normalModeRestored"),
        "warnings": [str(item) for item in warns],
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


def sound_flash_prepare(
    target_image_path: Any,
    target_sha256: Any,
    baseline_image_path: Any,
    document: Any,
    work_root_dir: Any = None,
) -> dict[str, Any]:
    """Stage a confirmed sound target into a fresh attempt job directory.

    Slimmed: one target hash check against confirmation, one baseline size check,
    live-helper lock check, read-only device preflight, fresh non-reused dir.
    """
    from misp import sound_flash

    if not sound_flash.is_hex64(target_sha256):
        raise ValueError("targetSha256 格式无效")
    if not isinstance(document, dict) or not isinstance(document.get("device"), dict):
        raise ValueError("document 无效，无法记录本次刷入来源")

    target_path = _absolute_file(target_image_path, "target image")
    target_bytes = target_path.read_bytes()
    if len(target_bytes) != IMAGE_SIZE or _sha256(target_bytes) != target_sha256:
        raise ValueError("刷入目标文件已变化或哈希不符，请关闭后重新点击「刷入」")

    baseline_path = _absolute_file(baseline_image_path, "baseline image")
    baseline_bytes = baseline_path.read_bytes()
    if len(baseline_bytes) != IMAGE_SIZE:
        raise ValueError("基线文件必须是完整的 2 MiB 固件镜像")
    try:
        target_layout = sound_flash.detect_image_layout(target_bytes).layout
        baseline_layout = sound_flash.detect_image_layout(baseline_bytes).layout
    except ValueError as error:
        raise ValueError(f"无法识别目标或基线镜像结构：{error}") from None
    if baseline_layout != target_layout:
        raise ValueError("目标镜像与基线镜像的结构布局不一致")
    offsets = list(sound_flash.sectors_for_layout(target_layout))

    live_pid = sound_flash.has_running_sound_flash_helper()
    if live_pid is not None:
        raise ValueError(
            f"检测到上一次刷入进程（PID {live_pid}）仍在运行，未确认其退出前不能再次刷写。请不要断电或拔线，先确认设备状态。"
        )

    _preflight_device()

    parent = Path(work_root_dir) if work_root_dir is not None else (sound_flash.work_root() / "jobs")
    parent.mkdir(parents=True, exist_ok=True)
    job_dir = None
    for _ in range(8):
        candidate = parent / f"job-{secrets.token_hex(4)}"
        try:
            candidate.mkdir(parents=False, exist_ok=False)
            job_dir = candidate
            break
        except FileExistsError:
            continue
    if job_dir is None:
        raise ValueError("无法创建刷入任务目录")

    staged_target = job_dir / "target.bin"
    _write_bytes_atomic(staged_target, target_bytes)
    if _sha256(staged_target.read_bytes()) != target_sha256:
        raise ValueError("暂存的目标镜像校验失败，未发起任何硬件写入")
    _write_bytes_atomic(job_dir / "baseline.bin", baseline_bytes)
    (job_dir / "document.json").write_text(
        json.dumps(document, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    job = {
        "version": 2,
        "op": "sound_flash",
        "id": secrets.token_hex(8),
        "createdAt": _now_ms(),
        "jobDir": str(job_dir),
        "targetImage": "target.bin",
        "targetSha256": target_sha256,
        "baselineImage": "baseline.bin",
        "documentFile": "document.json",
        "entryStart": target_layout.stream_entry_start,
        "entryEnd": target_layout.stream_entry_end,
        "offsets": offsets,
    }
    _write_json_atomic(job_dir / "job.json", job)
    (job_dir / "progress.log").write_text("", encoding="utf-8")
    return {
        "op": "sound_flash",
        "jobPath": str(job_dir / "job.json"),
        "jobDir": str(job_dir),
        "progressPath": str(job_dir / "progress.log"),
        "resultPath": str(job_dir / "result.json"),
        "targetSha256": target_sha256,
        "offsets": offsets,
    }


def sound_flash_finish(job_path: Any, snapshots_root: Any = None) -> dict[str, Any]:
    """Verify a completed sound flash result and store its snapshot once.

    Slimmed verification of three things (no full-image diff, no planSha chain):
    1. ``result.json`` matches jobId/status/exitCode and log contains PASS marker;
    2. target file hash equals confirmed ``targetSha256``;
    3. all 6 fixed sectors' readback files equal target sector bytes.
    """
    from misp import sound_flash

    raw = _absolute_file(job_path, "job")
    job_dir = raw.parent.resolve()
    job = _read_json(raw, "job file")
    if not isinstance(job, dict) or job.get("version") != 2 or job.get("op") != "sound_flash":
        raise ValueError("不是音效刷入任务（version 2）")
    if Path(str(job.get("jobDir", ""))).resolve() != job_dir:
        raise ValueError("任务目录与 job.json 记录不一致")

    result_path = job_dir / "result.json"
    if not result_path.is_file():
        raise ValueError("硬件任务未生成结果文件（可能已取消或异常退出），请查看任务日志，不要立即重试刷写")
    result = _read_json(result_path, "sound flash result")
    if not isinstance(result, dict) or result.get("jobId") != job.get("id"):
        raise ValueError("刷入结果文件与当前任务不匹配（jobId 不一致），拒绝确认成功")
    if result.get("status") != "written" or not result.get("success") or result.get("exitCode") != 0:
        raise ValueError(str(result.get("error") or "刷入未完成（未自动重试，请检查设备与任务日志）"))

    progress_text = _read_progress(job_dir)
    if sound_flash.PASS_MARKER not in progress_text:
        raise ValueError("刷入日志缺少原版 PASS 校验标记，拒绝确认成功")

    target_sha = job.get("targetSha256")
    staged_target = job_dir / str(job.get("targetImage", "target.bin"))
    target_bytes = staged_target.read_bytes()
    if len(target_bytes) != IMAGE_SIZE or _sha256(target_bytes) != target_sha:
        raise ValueError("任务目录中的目标镜像在刷入后发生变化")
    try:
        layout = sound_flash.detect_image_layout(target_bytes).layout
    except ValueError as error:
        raise ValueError(f"任务目录中的目标镜像结构无效：{error}") from None
    offsets = list(sound_flash.sectors_for_layout(layout))
    if result.get("targetSha256") != target_sha or result.get("offsets") != offsets:
        raise ValueError("刷入结果中的目标哈希或扇区列表与确认时不一致")
    if job.get("offsets") not in (None, offsets):
        raise ValueError("任务记录中的扇区列表与目标镜像不一致")
    if job.get("entryStart") not in (None, layout.stream_entry_start) or job.get("entryEnd") not in (None, layout.stream_entry_end):
        raise ValueError("任务记录中的音效条目范围与目标镜像不一致")

    captures = job_dir / "sound-captures"
    if not captures.is_dir():
        raise ValueError("缺少扇区读回校验目录")
    for offset in offsets:
        rb_path = captures / f"readback-{offset:06x}.bin"
        bl_path = captures / f"baseline-{offset:06x}.bin"
        if not rb_path.is_file() or not bl_path.is_file():
            raise ValueError(f"缺少扇区 {offset:#x} 的基线或读回校验文件")
        rb = rb_path.read_bytes()
        bl = bl_path.read_bytes()
        if len(rb) != sound_flash.SECTOR_SIZE or len(bl) != sound_flash.SECTOR_SIZE:
            raise ValueError(f"扇区 {offset:#x} 的校验文件大小不是 4 KiB")
        ov_s = max(offset, layout.stream_entry_start)
        ov_e = min(offset + sound_flash.SECTOR_SIZE, layout.stream_entry_end)
        a = ov_s - offset
        b = ov_e - offset
        # Entry bytes written from target must match; non-entry bytes must equal pre-write device bytes.
        if rb[a:b] != target_bytes[ov_s:ov_e]:
            raise ValueError(f"扇区 {offset:#x} 的音效条目读回内容与目标不一致")
        if rb[:a] != bl[:a] or rb[b:] != bl[b:]:
            raise ValueError(f"扇区 {offset:#x} 的非音效字节在刷入前后不一致")

    warnings = [str(w) for w in (result.get("warnings") or [])]
    sid = None
    snapshot_saved = False
    marker_path = job_dir / "snapshot-saved.json"
    try:
        from misp import snapshots

        if marker_path.is_file():
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
            sid = marker.get("snapshotId")
            if isinstance(sid, str):
                try:
                    snapshots.load_snapshot(sid, root_dir=snapshots_root)
                    snapshot_saved = True
                except Exception:
                    snapshot_saved = False
        if sid is None or not snapshot_saved:
            document = json.loads((job_dir / str(job.get("documentFile", "document.json"))).read_text(encoding="utf-8"))
            baseline_bytes = (job_dir / str(job.get("baselineImage", "baseline.bin"))).read_bytes()
            summary = snapshots.save_snapshot(
                target_image=target_bytes,
                baseline_image=baseline_bytes,
                document=document,
                kind="flash",
                note="",
                root_dir=snapshots_root,
            )
            sid = summary["id"]
            _write_json_atomic(marker_path, {"snapshotId": sid})
            snapshot_saved = True
    except Exception as exc:  # never report verified flash as failed due to local archive error
        snapshot_saved = False
        warnings.append(f"刷入本身已通过读回校验，但本地快照保存失败：{exc}（不要因此重复刷机）")

    return {
        "verified": True,
        "jobPath": str(raw),
        "jobDir": str(job_dir),
        "targetSha256": target_sha,
        "offsets": offsets,
        "sectorCount": len(offsets),
        "sectorSize": sound_flash.SECTOR_SIZE,
        "logPath": str(job_dir / "progress.log"),
        "normalModeRestored": result.get("normalModeRestored"),
        "warnings": warnings,
        "snapshotId": sid if snapshot_saved else None,
        "snapshotSaved": snapshot_saved,
    }
