"""Select a transport without importing foreign OS drivers."""
from __future__ import annotations
from dataclasses import dataclass
from functools import partial
import sys
from typing import Callable, ContextManager, Protocol


class ScsiDevice(Protocol):
    residue: int

    def execute(self, cdb: bytes, data_out: bytes | None, data_in: bytearray | None) -> int:
        """Return the number of bytes left untransferred."""
        ...


@dataclass(frozen=True)
class Backend:
    find_paths: Callable[[], list[str]]
    open_device: Callable[[str], ContextManager[ScsiDevice]]
    request_uboot: Callable[[], str]
    shared_preflight: Callable | None = None
    capture_device: Callable | None = None
    reset_disconnect_codes: tuple[int, ...] = ()
    allow_flash: bool = False
    sound_flash: bool = False
    detach_for_maintenance: bool = False
    keepalive: bool = False
    normal_paths: Callable[[], list[str]] | None = None
    check_ready: Callable[[], None] | None = None

    def opener(self, *, detach=False, capture=False):
        if not (detach or capture):
            return self.open_device
        if not self.detach_for_maintenance:
            raise ValueError('This transport does not support USB takeover.')
        if capture:
            if self.capture_device is None:
                raise ValueError("Native capture unavailable.")
            return self.capture_device
        return partial(self.open_device, detach=True)


def platform_module(platform=None):
    platform = platform or sys.platform
    if platform == "win32":
        from .windows import backend
    elif platform == "darwin":
        from .macos import backend
    elif platform == "linux":
        from .linux import backend
    else:
        raise RuntimeError(f"Unsupported platform: {platform}")
    return backend


def select_backend(platform=None) -> Backend:
    return platform_module(platform).create()
