"""Make PyUSB load the libusb dylib embedded in a frozen macOS sidecar."""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
from pathlib import Path


def _bundled_libusb() -> str | None:
    if sys.platform != "darwin":
        return None
    base = getattr(sys, "_MEIPASS", None)
    if not isinstance(base, str) or not base:
        raise RuntimeError("frozen macOS sidecar has no PyInstaller resource directory")
    for name in ("libusb-1.0.dylib", "libusb-1.0.0.dylib"):
        candidate = Path(base) / name
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("bundled libusb-1.0.dylib is missing from the frozen sidecar")


_LIBUSB = _bundled_libusb()
if _LIBUSB is not None:
    _ORIGINAL_FIND_LIBRARY = ctypes.util.find_library

    def _find_library(name: str) -> str | None:
        if isinstance(name, str) and ("usb-1.0" in name or name in ("usb", "libusb")):
            return _LIBUSB
        return _ORIGINAL_FIND_LIBRARY(name)

    ctypes.util.find_library = _find_library

    if os.environ.get("MISP_MACOS_LIBUSB_SELF_TEST") == "1":
        from usb.backend import libusb1

        backend = libusb1.get_backend(find_library=_find_library)
        if backend is None:
            raise RuntimeError(f"PyUSB could not load the bundled libusb: {_LIBUSB}")
