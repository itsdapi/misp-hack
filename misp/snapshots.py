"""Local-disk snapshot library for MISP Studio.

A snapshot is a plain directory under a library root. Once a snapshot has
been committed it is immutable: only ``metadata.json`` may be replaced
atomically (see :func:`update_note`). Everything here is local file storage;
no hardware module is ever imported or touched.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from tools.build_tuning import extract_import_stream_bytes

IMAGE_SIZE = 2 * 1024 * 1024
MANIFEST_VERSION = 1
SNAPSHOT_KINDS = ("initial", "flash")
MAX_NOTE_LENGTH = 200
SNAPSHOT_PREFIX = "s-"
STAGING_PREFIX = ".staging-"
ENV_SNAPSHOT_DIR = "MISP_SNAPSHOT_DIR"

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9-]+$")
_READ_CHUNK = 1024 * 1024
_REQUIRED_FILES = ("firmware.bin", "baseline.bin", "source-stream.bin", "document.json")
_MANIFEST_HASH_KEYS = ("baselineSha256", "targetSha256", "sourceStreamSha256")


# ---------------------------------------------------------------------------
# Library root
# ---------------------------------------------------------------------------

def get_library_root(root_dir=None) -> Path:
    """Resolve (and create) the snapshot library root as a :class:`Path`.

    Priority: explicit ``root_dir`` > ``MISP_SNAPSHOT_DIR`` >
    ``%LOCALAPPDATA%\\MISPStudio\\snapshots`` on Windows >
    ``~/.misp-studio/snapshots``.
    """
    if root_dir is not None:
        root = Path(root_dir).expanduser()
    else:
        configured = os.environ.get(ENV_SNAPSHOT_DIR)
        if configured and configured.strip():
            root = Path(configured).expanduser()
        elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
            root = Path(os.environ["LOCALAPPDATA"]) / "MISPStudio" / "snapshots"
        else:
            root = Path.home() / ".misp-studio" / "snapshots"
    # Inherit the default ACLs of the parent directory; no custom DACL here.
    root.mkdir(parents=True, exist_ok=True)
    return root


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_READ_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _now_ms() -> int:
    return int(time.time() * 1000)


def _hex_equal(left: str, right: str) -> bool:
    return left.lower() == right.lower()


def _new_snapshot_id(now: datetime | None = None) -> str:
    now = now or datetime.now()
    return f"{SNAPSHOT_PREFIX}{now:%Y%m%d}-{now:%H%M%S}-{secrets.token_hex(4)}"


def _extract_source_stream(image: bytes) -> bytes:
    """Thin wrapper around the offline stock-stream extractor.

    Kept as a module-level function so tests can monkeypatch it without
    pulling in a real 2 MiB firmware sample.
    """
    return extract_import_stream_bytes(image)


def _clean_note(note: Any) -> str:
    if note is None:
        return ""
    if not isinstance(note, str):
        raise ValueError("note 必须是字符串")
    return note[:MAX_NOTE_LENGTH]


def _validate_snapshot_id(snapshot_id: Any) -> str:
    if not isinstance(snapshot_id, str) or not snapshot_id:
        raise ValueError("快照 ID 必须是非空字符串")
    if not _SAFE_ID.match(snapshot_id):
        raise ValueError(
            f"快照 ID 非法: {snapshot_id!r}（只允许字母、数字和连字符，禁止路径分隔符）"
        )
    return snapshot_id


def _validate_document(document: Any) -> tuple[str, str, Any]:
    if not isinstance(document, dict):
        raise ValueError("document 必须是 JSON 对象（dict）")
    device = document.get("device")
    if not isinstance(device, dict):
        raise ValueError("document.device 必须是对象")
    digest = device.get("sourceSha256")
    if not isinstance(digest, str) or not _HEX64.match(digest):
        raise ValueError("document.device.sourceSha256 必须是 64 位十六进制字符串")
    model = device.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("document.device.model 必须是非空字符串")
    return digest.lower(), model, device.get("profileId")


def _image_bytes(image: Any, label: str) -> bytes:
    if not isinstance(image, (bytes, bytearray, memoryview)):
        raise ValueError(f"{label} 必须是 bytes")
    data = bytes(image)
    if len(data) != IMAGE_SIZE:
        raise ValueError(f"{label} 长度必须为 {IMAGE_SIZE} 字节（2 MiB），实际 {len(data)}")
    return data


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")


def _document_bytes(document: dict) -> bytes:
    try:
        text = json.dumps(document, ensure_ascii=False, indent=2)
    except (TypeError, ValueError) as error:
        raise ValueError(f"document 无法序列化为 JSON: {error}") from None
    return text.encode("utf-8")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_bytes_sync(path: Path, data: bytes) -> None:
    with open(path, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    temp = path.with_name(f".{path.name}.tmp-{secrets.token_hex(4)}")
    try:
        _write_bytes_sync(temp, data)
        os.replace(temp, path)
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass


def _read_note(dir_path: Path) -> tuple[str, bool]:
    path = dir_path / "metadata.json"
    if not path.is_file():
        return "", False
    try:
        data = _read_json(path)
    except (OSError, ValueError):
        return "", False
    if not isinstance(data, dict):
        return "", False
    note = data.get("note", "")
    if not isinstance(note, str):
        return "", False
    return note, True


# ---------------------------------------------------------------------------
# Manifest / summary
# ---------------------------------------------------------------------------

def _build_manifest(
    *,
    snapshot_id: str,
    kind: str,
    created_at: int,
    baseline_sha: str,
    target_sha: str,
    stream_sha: str,
    model: str,
    profile_id: Any,
) -> dict:
    return {
        "version": MANIFEST_VERSION,
        "id": snapshot_id,
        "kind": kind,
        "createdAt": created_at,
        "baselineSha256": baseline_sha,
        "targetSha256": target_sha,
        "sourceStreamSha256": stream_sha,
        "model": model,
        "profileId": profile_id,
    }


def _manifest_valid(manifest: Any, dir_name: str) -> bool:
    if not isinstance(manifest, dict):
        return False
    if manifest.get("version") != MANIFEST_VERSION:
        return False
    if manifest.get("id") != dir_name:
        return False
    if manifest.get("kind") not in SNAPSHOT_KINDS:
        return False
    created = manifest.get("createdAt")
    if isinstance(created, bool) or not isinstance(created, int):
        return False
    for key in _MANIFEST_HASH_KEYS:
        value = manifest.get(key)
        if not isinstance(value, str) or not _HEX64.match(value):
            return False
    if not isinstance(manifest.get("model"), str):
        return False
    if "profileId" not in manifest:
        return False
    return True


def _summary(
    *,
    snapshot_id: str,
    kind: str | None,
    created_at: int,
    note: str,
    baseline_sha: str | None,
    target_sha: str | None,
    stream_sha: str | None,
    model: str | None,
    dir_path: Path,
    valid: bool,
) -> dict:
    return {
        "id": snapshot_id,
        "kind": kind,
        "createdAt": created_at,
        "note": note,
        "baselineSha256": baseline_sha,
        "targetSha256": target_sha,
        "sourceStreamSha256": stream_sha,
        "model": model,
        "dirPath": str(dir_path),
        "valid": bool(valid),
    }


def _inspect_snapshot_dir(dir_path: Path) -> dict | None:
    """Return a summary for a snapshot directory, or None if it is not one.

    Only cheap checks happen here (manifest shape, file presence and sizes,
    metadata parseability); full SHA-256 verification lives in
    :func:`load_snapshot`.
    """
    manifest_path = dir_path / "manifest.json"
    if not manifest_path.is_file():
        return None
    snapshot_id = dir_path.name
    note, note_ok = _read_note(dir_path)
    try:
        manifest = _read_json(manifest_path)
    except (OSError, ValueError):
        manifest = None
    if not isinstance(manifest, dict):
        return _summary(
            snapshot_id=snapshot_id,
            kind=None,
            created_at=0,
            note=note,
            baseline_sha=None,
            target_sha=None,
            stream_sha=None,
            model=None,
            dir_path=dir_path,
            valid=False,
        )

    kind = manifest.get("kind") if manifest.get("kind") in SNAPSHOT_KINDS else None
    created = manifest.get("createdAt")
    if isinstance(created, bool) or not isinstance(created, int):
        created = 0
    hashes = {
        key: manifest.get(key) if isinstance(manifest.get(key), str) else None
        for key in _MANIFEST_HASH_KEYS
    }
    model = manifest.get("model") if isinstance(manifest.get("model"), str) else None

    valid = _manifest_valid(manifest, snapshot_id) and note_ok
    if valid:
        for name in _REQUIRED_FILES:
            path = dir_path / name
            if name == "baseline.bin" and _hex_equal(hashes["baselineSha256"], hashes["targetSha256"]) and not path.exists():
                continue
            try:
                if not path.is_file():
                    valid = False
                    break
                size = path.stat().st_size
            except OSError:
                valid = False
                break
            if name in ("firmware.bin", "baseline.bin"):
                if size != IMAGE_SIZE:
                    valid = False
                    break
            elif size <= 0:
                valid = False
                break

    return _summary(
        snapshot_id=snapshot_id,
        kind=kind,
        created_at=created,
        note=note,
        baseline_sha=hashes["baselineSha256"],
        target_sha=hashes["targetSha256"],
        stream_sha=hashes["sourceStreamSha256"],
        model=model,
        dir_path=dir_path,
        valid=valid,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def save_snapshot(
    *,
    target_image: bytes,
    baseline_image: bytes,
    document: dict,
    kind: str,
    note: str = "",
    root_dir=None,
) -> dict:
    """Write a new snapshot directory atomically and return its summary.

    All input validation happens before any directory is created. For
    ``kind == "initial"`` an existing valid snapshot with the same baseline
    SHA-256 is reused (``alreadyExisted: True``); ``flash`` snapshots are
    always created independently.
    """
    if kind not in SNAPSHOT_KINDS:
        raise ValueError("kind 必须是 'initial' 或 'flash'")
    target = _image_bytes(target_image, "target_image")
    baseline = _image_bytes(baseline_image, "baseline_image")
    source_sha, model, profile_id = _validate_document(document)
    clean_note = _clean_note(note)

    stream = _extract_source_stream(baseline)
    if not isinstance(stream, (bytes, bytearray, memoryview)):
        raise ValueError("源 stream 提取结果必须是 bytes")
    stream = bytes(stream)
    stream_sha = _sha256(stream)
    if not _hex_equal(stream_sha, source_sha):
        raise ValueError(
            "基线镜像提取出的源 stream sha256 与 document.device.sourceSha256 不匹配"
        )

    baseline_sha = _sha256(baseline)
    target_sha = _sha256(target)
    now = datetime.now()
    created_at = _now_ms()
    snapshot_id = _new_snapshot_id(now)
    manifest = _build_manifest(
        snapshot_id=snapshot_id,
        kind=kind,
        created_at=created_at,
        baseline_sha=baseline_sha,
        target_sha=target_sha,
        stream_sha=stream_sha,
        model=model,
        profile_id=profile_id,
    )
    document_payload = _document_bytes(document)
    manifest_payload = _json_bytes(manifest)
    metadata_payload = _json_bytes({"note": clean_note})

    root = get_library_root(root_dir)

    if kind == "initial":
        existing = _find_initial(root, baseline_sha)
        if existing is not None:
            return {**existing, "alreadyExisted": True}

    staging = _make_staging_dir(root)
    try:
        _write_bytes_sync(staging / "firmware.bin", target)
        if baseline != target:
            _write_bytes_sync(staging / "baseline.bin", baseline)
        _write_bytes_sync(staging / "source-stream.bin", stream)
        _write_bytes_sync(staging / "document.json", document_payload)
        _write_bytes_sync(staging / "manifest.json", manifest_payload)
        _write_bytes_sync(staging / "metadata.json", metadata_payload)
        final_dir = _commit_staging(staging, root, snapshot_id, now)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    return {
        **_summary(
            snapshot_id=final_dir.name,
            kind=kind,
            created_at=created_at,
            note=clean_note,
            baseline_sha=baseline_sha,
            target_sha=target_sha,
            stream_sha=stream_sha,
            model=model,
            dir_path=final_dir,
            valid=True,
        ),
        "alreadyExisted": False,
    }


def list_snapshots(root_dir=None) -> list[dict]:
    """List snapshot summaries, newest last, initial backups first."""
    root = get_library_root(root_dir)
    try:
        children = list(root.iterdir())
    except OSError:
        return []
    entries: list[dict] = []
    for child in children:
        try:
            if not child.is_dir():
                continue
        except OSError:
            continue
        if child.name.startswith(STAGING_PREFIX) or not child.name.startswith(SNAPSHOT_PREFIX):
            continue
        entry = _inspect_snapshot_dir(child)
        if entry is not None:
            entries.append(entry)
    entries.sort(
        key=lambda entry: (
            0 if entry["kind"] == "initial" else 1,
            entry["createdAt"] if isinstance(entry["createdAt"], int) else 0,
            entry["id"],
        )
    )
    return entries


def load_snapshot(snapshot_id: str, root_dir=None) -> dict:
    """Fully verify one snapshot and return its metadata, document and paths."""
    snapshot_id = _validate_snapshot_id(snapshot_id)
    root = get_library_root(root_dir)
    dir_path = root / snapshot_id
    if not dir_path.is_dir():
        raise ValueError(f"快照不存在: {snapshot_id}")

    manifest_path = dir_path / "manifest.json"
    try:
        manifest = _read_json(manifest_path)
    except (OSError, ValueError):
        raise ValueError(f"快照 {snapshot_id}: manifest.json 缺失或无法解析") from None
    if not isinstance(manifest, dict):
        raise ValueError(f"快照 {snapshot_id}: manifest.json 不是 JSON 对象")
    if manifest.get("id") != snapshot_id:
        raise ValueError(f"快照 {snapshot_id}: manifest.id 与目录名不一致")

    hashes = {}
    for key in _MANIFEST_HASH_KEYS:
        value = manifest.get(key)
        if not isinstance(value, str) or not _HEX64.match(value):
            raise ValueError(f"快照 {snapshot_id}: manifest.{key} 无效")
        hashes[key] = value.lower()

    firmware_path = dir_path / "firmware.bin"
    baseline_path = dir_path / "baseline.bin"
    if _hex_equal(hashes["baselineSha256"], hashes["targetSha256"]) and not baseline_path.exists():
        baseline_path = firmware_path
    stream_path = dir_path / "source-stream.bin"
    document_path = dir_path / "document.json"

    target_data = _read_required_file(firmware_path, "firmware.bin", snapshot_id, IMAGE_SIZE)
    if not _hex_equal(_sha256(target_data), hashes["targetSha256"]):
        raise ValueError(f"快照 {snapshot_id}: firmware.bin sha256 与 manifest 不匹配")

    baseline_data = (
        target_data if baseline_path == firmware_path
        else _read_required_file(baseline_path, "baseline.bin", snapshot_id, IMAGE_SIZE)
    )
    if not _hex_equal(_sha256(baseline_data), hashes["baselineSha256"]):
        raise ValueError(f"快照 {snapshot_id}: baseline.bin sha256 与 manifest 不匹配")

    stream_data = _read_required_file(stream_path, "source-stream.bin", snapshot_id)
    if not _hex_equal(_sha256(stream_data), hashes["sourceStreamSha256"]):
        raise ValueError(f"快照 {snapshot_id}: source-stream.bin sha256 与 manifest 不匹配")

    try:
        live_stream = _extract_source_stream(baseline_data)
    except ValueError as error:
        raise ValueError(
            f"快照 {snapshot_id}: 无法从 baseline.bin 现场提取源 stream: {error}"
        ) from None
    if bytes(live_stream) != stream_data:
        raise ValueError(
            f"快照 {snapshot_id}: source-stream.bin 与 baseline.bin 现场提取结果不一致"
        )

    try:
        document = _read_json(document_path)
    except (OSError, ValueError):
        raise ValueError(f"快照 {snapshot_id}: document.json 缺失或无法解析") from None
    if not isinstance(document, dict):
        raise ValueError(f"快照 {snapshot_id}: document.json 不是 JSON 对象")
    device = document.get("device")
    document_sha = device.get("sourceSha256") if isinstance(device, dict) else None
    if not isinstance(document_sha, str) or not _hex_equal(document_sha, hashes["sourceStreamSha256"]):
        raise ValueError(
            f"快照 {snapshot_id}: document.device.sourceSha256 与 source-stream.bin 不匹配"
        )

    note, _ = _read_note(dir_path)
    kind = manifest.get("kind") if manifest.get("kind") in SNAPSHOT_KINDS else None
    created = manifest.get("createdAt")
    if isinstance(created, bool) or not isinstance(created, int):
        created = 0
    model = manifest.get("model") if isinstance(manifest.get("model"), str) else None
    meta = _summary(
        snapshot_id=snapshot_id,
        kind=kind,
        created_at=created,
        note=note,
        baseline_sha=hashes["baselineSha256"],
        target_sha=hashes["targetSha256"],
        stream_sha=hashes["sourceStreamSha256"],
        model=model,
        dir_path=dir_path,
        valid=True,
    )
    return {
        "meta": meta,
        "document": document,
        "paths": {
            "baselineImage": str(baseline_path),
            "targetImage": str(firmware_path),
            "sourceStream": str(stream_path),
        },
    }


def update_note(snapshot_id: str, note: str, root_dir=None) -> dict:
    """Atomically replace ``metadata.json`` and return the updated summary."""
    snapshot_id = _validate_snapshot_id(snapshot_id)
    clean_note = _clean_note(note)
    root = get_library_root(root_dir)
    dir_path = root / snapshot_id
    if not dir_path.is_dir():
        raise ValueError(f"快照不存在: {snapshot_id}")
    manifest_path = dir_path / "manifest.json"
    try:
        manifest = _read_json(manifest_path)
    except (OSError, ValueError):
        raise ValueError(f"快照 {snapshot_id}: manifest.json 缺失或无法解析") from None
    if not isinstance(manifest, dict) or manifest.get("id") != snapshot_id:
        raise ValueError(f"快照 {snapshot_id}: manifest.json 无效")

    _write_bytes_atomic(dir_path / "metadata.json", _json_bytes({"note": clean_note}))
    entry = _inspect_snapshot_dir(dir_path)
    if entry is None:  # pragma: no cover - manifest exists, so this cannot happen
        raise ValueError(f"快照 {snapshot_id}: 目录内容损坏")
    return entry


def delete_snapshot(snapshot_id: str, *, protected_paths=(), root_dir=None) -> dict:
    """Delete one flash snapshot directory after protection checks."""
    snapshot_id = _validate_snapshot_id(snapshot_id)
    root = get_library_root(root_dir)
    dir_path = root / snapshot_id
    if not dir_path.is_dir():
        raise ValueError(f"快照不存在: {snapshot_id}")
    manifest_path = dir_path / "manifest.json"
    try:
        manifest = _read_json(manifest_path)
    except (OSError, ValueError):
        raise ValueError(f"快照 {snapshot_id}: manifest.json 缺失或无法解析") from None
    if not isinstance(manifest, dict) or manifest.get("id") != snapshot_id:
        raise ValueError(f"快照 {snapshot_id}: manifest.json 无效")
    if manifest.get("kind") == "initial":
        raise ValueError(f"快照 {snapshot_id} 是初始备份（initial），禁止删除")

    resolved = dir_path.resolve()
    for protected in protected_paths:
        protected_path = Path(protected).expanduser()
        try:
            protected_resolved = protected_path.resolve()
        except OSError:
            protected_resolved = protected_path.absolute()
        if _is_within(protected_resolved, resolved):
            raise ValueError(
                f"快照 {snapshot_id} 包含受保护路径，禁止删除: {protected_resolved}"
            )

    shutil.rmtree(dir_path)
    return {"deleted": snapshot_id}


# ---------------------------------------------------------------------------
# Staging / commit internals
# ---------------------------------------------------------------------------

def _make_staging_dir(root: Path) -> Path:
    for _ in range(10):
        staging = root / f"{STAGING_PREFIX}{secrets.token_hex(6)}"
        try:
            staging.mkdir()
            return staging
        except FileExistsError:
            continue
    raise OSError("无法创建快照暂存目录")  # pragma: no cover - astronomically unlikely


def _commit_staging(staging: Path, root: Path, snapshot_id: str, now: datetime) -> Path:
    candidate = snapshot_id
    for _ in range(10):
        final_dir = root / candidate
        if final_dir.exists():
            candidate = _new_snapshot_id(now)
            continue
        try:
            os.replace(staging, final_dir)
            return final_dir
        except OSError:
            if final_dir.exists():
                candidate = _new_snapshot_id(now)
                continue
            raise
    raise OSError("无法创建唯一的快照目录")  # pragma: no cover - astronomically unlikely


def _find_initial(root: Path, baseline_sha: str) -> dict | None:
    for entry in list_snapshots(root):
        if entry["kind"] != "initial" or not entry["valid"]:
            continue
        existing_sha = entry["baselineSha256"]
        if not isinstance(existing_sha, str) or not _hex_equal(existing_sha, baseline_sha):
            continue
        try:
            loaded = load_snapshot(entry["id"], root_dir=root)
        except ValueError:
            continue
        return dict(loaded["meta"])
    return None


def _read_required_file(
    path: Path, name: str, snapshot_id: str, expected_size: int | None = None
) -> bytes:
    if not path.is_file():
        raise ValueError(f"快照 {snapshot_id}: 缺少 {name}")
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ValueError(f"快照 {snapshot_id}: 无法读取 {name}: {error}") from None
    if expected_size is not None and len(data) != expected_size:
        raise ValueError(
            f"快照 {snapshot_id}: {name} 大小 {len(data)} != {expected_size}"
        )
    return data


def _is_within(path: Path, parent: Path) -> bool:
    """True when ``path`` equals ``parent`` or lives inside it (case-aware)."""
    child = os.path.normcase(str(path))
    base = os.path.normcase(str(parent))
    return child == base or child.startswith(base + os.sep)
