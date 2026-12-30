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

from misp.tuning import document_bytes, normalize_document

SNAPSHOT_KINDS = ("extract", "flash", "manual")
MAX_NOTE_LENGTH = 200
SNAPSHOT_PREFIX = "s-"
STAGING_PREFIX = ".staging-"
ENV_SNAPSHOT_DIR = "MISP_SNAPSHOT_DIR"

_SAFE_ID = re.compile(r"^[A-Za-z0-9-]+$")


def _windows_local_appdata() -> Path | None:
    """Resolve the real per-user Local AppData folder, ignoring env overrides.

    Build scripts may temporarily point ``LOCALAPPDATA`` at a repo-local cache
    directory; snapshots must still live in the user's actual library so they
    stay visible across normal builds, dev runs and installed builds.
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        class _Guid(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        # FOLDERID_LocalAppData
        guid = _Guid.from_buffer_copy(
            uuid.UUID("F1B32785-6FBA-4FCF-9D55-7B8E7F157091").bytes_le
        )
        folder = ctypes.c_wchar_p()
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_Guid),
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_wchar_p),
        ]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoTaskMemFree.restype = None
        result = shell32.SHGetKnownFolderPath(
            ctypes.byref(guid), 0, None, ctypes.byref(folder)
        )
        if result != 0 or not folder.value:
            return None
        try:
            return Path(folder.value)
        finally:
            ole32.CoTaskMemFree(folder)
    except Exception:
        return None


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
        elif os.name == "nt":
            base = _windows_local_appdata()
            if base is None and os.environ.get("LOCALAPPDATA"):
                base = Path(os.environ["LOCALAPPDATA"])
            root = (base / "MISPStudio" / "snapshots") if base is not None else (
                Path.home() / ".misp-studio" / "snapshots"
            )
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


def _new_snapshot_id(now: datetime | None = None) -> str:
    now = now or datetime.now()
    return f"{SNAPSHOT_PREFIX}{now:%Y%m%d}-{now:%H%M%S}-{secrets.token_hex(4)}"


def _clean_note(note: Any) -> str:
    if note is None:
        return ""
    if not isinstance(note, str):
        raise ValueError("note must be a string")
    return note[:MAX_NOTE_LENGTH]


def _validate_snapshot_id(snapshot_id: Any) -> str:
    if not isinstance(snapshot_id, str) or not snapshot_id:
        raise ValueError("Snapshot ID must be a non-empty string")
    if not _SAFE_ID.fullmatch(snapshot_id) or not snapshot_id.startswith(SNAPSHOT_PREFIX):
        raise ValueError(
            f"Invalid snapshot ID: {snapshot_id!r} (only letters, digits, and hyphens are allowed; path separators are forbidden)"
        )
    return snapshot_id


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")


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

def _snapshot_dir(root: Path, snapshot_id: str) -> Path:
    path = root / _validate_snapshot_id(snapshot_id)
    if path.resolve() != root.resolve() / snapshot_id or not path.is_dir():
        raise ValueError(f"snapshot not found: {snapshot_id}")
    return path


def _manifest(path: Path) -> dict:
    data = _read_json(path / "manifest.json")
    if isinstance(data, dict) and data.get("kind") == "initial":
        data["kind"] = "extract"  # Read legacy manifests without rewriting the archive.
    if (not isinstance(data, dict) or data.get("id") != path.name
            or data.get("version") not in (1, 2) or data.get("kind") not in SNAPSHOT_KINDS
            or type(data.get("createdAt")) is not int):
        raise ValueError(f"Invalid snapshot manifest: {path.name}")
    return data


def _summary(path: Path, manifest: dict) -> dict:
    note, valid = _read_note(path)
    return {"id": path.name, "kind": manifest["kind"], "createdAt": manifest["createdAt"],
            "model": manifest.get("model", ""), "note": note,
            "valid": valid and (path / "document.json").is_file()}


def save_snapshot(*, document: dict, kind: str, note: str = "", root_dir=None) -> dict:
    if kind not in SNAPSHOT_KINDS:
        raise ValueError("Invalid snapshot kind")
    if kind == "manual":
        # Blank name is allowed: UI falls back to the snapshot timestamp.
        clean_note = _clean_note(note).strip()
    else:
        clean_note = _clean_note(note)
    payload = document_bytes(normalize_document(document))
    model = document["device"]["model"]
    root = get_library_root(root_dir)
    sid = _new_snapshot_id()
    manifest = {"version": 2, "id": sid, "kind": kind, "model": model,
                "createdAt": time.time_ns() // 1_000_000, "documentSha256": _sha256(payload)}
    staging = root / (STAGING_PREFIX + sid)
    staging.mkdir()
    try:
        _write_bytes_sync(staging / "document.json", payload)
        _write_bytes_sync(staging / "manifest.json", _json_bytes(manifest))
        _write_bytes_sync(staging / "metadata.json", _json_bytes({"note": clean_note}))
        staging.rename(root / sid)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return _summary(root / sid, manifest)


def list_snapshots(root_dir=None) -> list[dict]:
    """List snapshot summaries, oldest first."""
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
        if not (child / "manifest.json").is_file():
            continue
        try:
            path = _snapshot_dir(root, child.name)
            entries.append(_summary(path, _manifest(path)))
        except (OSError, ValueError):
            entries.append({"id": child.name, "kind": None, "createdAt": 0,
                            "note": "", "model": "", "valid": False})
    entries.sort(key=lambda entry: (entry["createdAt"], entry["id"]))
    return entries


def load_snapshot(snapshot_id: str, root_dir=None) -> dict:
    path = _snapshot_dir(get_library_root(root_dir), snapshot_id)
    manifest = _manifest(path)
    payload = (path / "document.json").read_bytes()
    if manifest["version"] == 2 and manifest.get("documentSha256") != _sha256(payload):
        raise ValueError("Snapshot document checksum mismatch")
    document = normalize_document(json.loads(payload))
    # V1 archives bound the document to a source stream. Never load their images.
    if manifest["version"] == 1 and document["device"]["sourceSha256"] != manifest.get("sourceStreamSha256"):
        raise ValueError("Legacy snapshot source mismatch")
    return {"meta": _summary(path, manifest), "document": document}


def update_note(snapshot_id: str, note: str, root_dir=None) -> dict:
    path = _snapshot_dir(get_library_root(root_dir), snapshot_id)
    manifest = _manifest(path)
    _write_bytes_atomic(path / "metadata.json", _json_bytes({"note": _clean_note(note)}))
    return _summary(path, manifest)


def delete_snapshot(snapshot_id: str, *, root_dir=None) -> dict:
    path = _snapshot_dir(get_library_root(root_dir), snapshot_id)
    _manifest(path)
    shutil.rmtree(path)
    return {"deleted": snapshot_id}


def clear_snapshots(*, root_dir=None) -> dict:
    root = get_library_root(root_dir)
    deleted, skipped = [], []
    for entry in list_snapshots(root):
        try:
            delete_snapshot(entry["id"], root_dir=root)
            deleted.append(entry["id"])
        except (OSError, ValueError):
            skipped.append(entry["id"])
    return {"deleted": deleted, "skipped": skipped}
