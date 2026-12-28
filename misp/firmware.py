"""Import firmware and apply tuning to a freshly read device image."""
from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Any

from misp.tuning import apply_tuning, load_stream, validate
from tools.build_tuning import (
    IMAGE_SIZE,
    extract_import_stream_bytes,
)
from tools.firmware_layout import detect_image_layout
from tools.build_stream_patch import build_full_image


MAX_FIRMWARE_BYTES = IMAGE_SIZE


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _absolute_file(path: Any, label: str) -> Path:
    if isinstance(path, os.PathLike):
        path = os.fspath(path)
    if not isinstance(path, str) or not path.strip():
        raise ValueError(f"{label} path must be a non-empty string")
    if "\x00" in path:
        raise ValueError(f"{label} path is invalid")
    target = Path(path)
    if not target.is_absolute():
        raise ValueError(f"{label} path must be absolute")
    if not target.is_file():
        raise ValueError(f"{label} file does not exist: {target}")
    return target


def _absolute_dir(path: Any, label: str) -> Path:
    if isinstance(path, os.PathLike):
        path = os.fspath(path)
    if not isinstance(path, str) or not path.strip():
        raise ValueError(f"{label} path must be a non-empty string")
    if "\x00" in path:
        raise ValueError(f"{label} path is invalid")
    target = Path(path)
    if not target.is_absolute():
        raise ValueError(f"{label} path must be absolute")
    if not target.is_dir():
        raise ValueError(f"{label} directory does not exist: {target}")
    return target


def load_firmware(path: Any) -> dict[str, Any]:
    """Load a stream.bin or a full 2 MiB backup and return a Studio Document.

    The original file is never modified. Returns the parsed Document plus the
    source stream path for optional offline export.
    """
    source = _absolute_file(path, "firmware")
    raw = source.read_bytes()
    if len(raw) > MAX_FIRMWARE_BYTES:
        raise ValueError("firmware file is too large")
    digest = _sha256(raw)
    if len(raw) == IMAGE_SIZE:
        try:
            stream = extract_import_stream_bytes(raw)
        except ValueError as error:
            raise ValueError(f"not a supported full firmware image: {error}") from None
        workdir = Path(tempfile.mkdtemp(prefix="misp-studio-"))
        stream_path = workdir / "stream.bin"
        stream_path.write_bytes(stream)
        document = load_stream(str(stream_path))
        document["name"] = source.stem
        validate(document)
        return {
            "document": document,
            "source": {
                "path": str(source),
                "kind": "image",
                "size": len(raw),
                "sha256": digest,
            },
            "baseline": {
                "path": str(source),
                "size": len(raw),
                "sha256": digest,
            },
            "streamPath": str(stream_path),
        }
    document = load_stream(str(source))
    validate(document)
    return {
        "document": document,
        "source": {
            "path": str(source),
            "kind": "stream",
            "size": len(raw),
            "sha256": digest,
        },
        "baseline": None,
        "streamPath": str(source),
    }


def build_device_sound_target(
    baseline: bytes, requested: dict[str, Any],
) -> tuple[bytes, dict[str, Any]]:
    """Apply the complete Studio tuning to the device's own stream and layout."""
    info = detect_image_layout(baseline)
    stream, device_doc, _ = apply_tuning(info.stream, requested)
    target = baseline if stream == info.stream else build_full_image(baseline, stream)
    start, end = info.layout.stream_entry_start, info.layout.stream_entry_end
    if target[:start] != baseline[:start] or target[end:] != baseline[end:]:
        raise ValueError("Rebuilt firmware changes bytes outside the device tuning entry")
    rebuilt = detect_image_layout(target)
    if rebuilt.layout != info.layout or rebuilt.stream != stream:
        raise ValueError("Rebuilt firmware does not preserve the device layout and verified stream")
    return target, device_doc
