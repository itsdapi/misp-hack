"""Optional local firmware fixtures for tests.

No vendor firmware image or extracted stream is stored in this repository.
Firmware-dependent tests read a user-supplied local file from environment
variables:

  MISP_TEST_STREAM    path to an unpacked stream.bin
  MISP_TEST_FIRMWARE  path to a 2 MiB full firmware backup (stream is extracted)

Tests that need one of these skip when it is not available.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO_DOCUMENT = ROOT / "studio" / "frontend" / "src" / "lib" / "demo-stock.json"
_SKIP_HINT = (
    "firmware fixture not configured; set MISP_TEST_STREAM to a local stream.bin "
    "or MISP_TEST_FIRMWARE to a local 2 MiB stock backup"
)
_STREAM_CACHE: Path | None = None


def demo_document() -> dict:
    return json.loads(DEMO_DOCUMENT.read_text(encoding="utf-8"))


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name, "").strip()
    if not value:
        return None
    path = Path(value).expanduser()
    return path if path.is_file() else None


def fixture_image_path() -> Path | None:
    return _env_path("MISP_TEST_FIRMWARE")


def fixture_stream_path() -> Path | None:
    global _STREAM_CACHE
    if _STREAM_CACHE is not None and _STREAM_CACHE.is_file():
        return _STREAM_CACHE
    direct = _env_path("MISP_TEST_STREAM")
    if direct is not None:
        _STREAM_CACHE = direct
        return direct
    image = fixture_image_path()
    if image is None:
        return None
    from tools.firmware_layout import detect_image_layout

    stream = detect_image_layout(image.read_bytes()).stream
    target = Path(tempfile.gettempdir()) / f"misp-test-stream-{os.getpid()}.bin"
    target.write_bytes(stream)
    _STREAM_CACHE = target
    return target


def require_stream_path() -> Path:
    path = fixture_stream_path()
    if path is None:
        raise unittest.SkipTest(_SKIP_HINT)
    return path


def require_image_path() -> Path:
    path = fixture_image_path()
    if path is None:
        raise unittest.SkipTest(_SKIP_HINT)
    return path
