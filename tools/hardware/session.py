"""Hardware adapter used by Studio. No tuning or sector selection lives here."""
from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TextIO

from tools.cfg_tool_probe import find_speaker_ports, wait_for_normal_mode
from .backend import select_backend
from . import core


def extraction_args(args: list[str]) -> list[str]:
    backend = select_backend()
    if backend.detach_for_maintenance and args[:1] == ["dump"]:
        return [*args, "--detach"]
    return args


def preflight() -> dict[str, Any]:
    """Read-only check that the normal-mode speaker is exported or UBOOT exists."""
    prepare_module_paths()
    backend = select_backend()
    if backend.normal_paths is not None:
        disks = backend.find_paths()
        normal = backend.normal_paths()
        # A desktop app may see the serial interface before libusb is granted
        # access. Only the elevated session may switch modes or open the disk.
        ports = find_speaker_ports()
        if len(disks) + max(len(normal), len(ports)) != 1:
            raise ValueError("Connect exactly one Sound Party speaker.")
        if disks:
            return {"ok": True, "state": "uboot"}
        return {"ok": True, "state": "normal", "busid": (normal or ports)[0]}
    try:
        paths = backend.find_paths()
    except OSError as error:
        raise ValueError(f"Failed to enumerate UBOOT disks: {error}") from None
    if len(paths) > 1:
        raise ValueError("Multiple UBOOT interfaces found; connect only one target speaker.")
    if len(paths) == 1:
        return {"ok": True, "state": "uboot"}

    return backend.shared_preflight()


def prepare_module_paths() -> None:
    root = core.ROOT
    extras = [root / "tools", root / "jl-uboot-tool", root / "tools" / "_vendored"]
    if not getattr(sys, "frozen", False):
        pylib = root / "builds" / "overnight" / "pylib"
        if pylib.is_dir():
            extras.append(pylib)
    for extra in extras:
        if extra.is_dir() and str(extra) not in sys.path:
            sys.path.insert(0, str(extra))


class _DefaultSession:
    """Real UBOOT session handle; ``reset`` must be called while inside context."""

    def __init__(self, loader: Any, block_size: int, disconnect_codes=()):
        self.disconnect_codes = disconnect_codes
        self.loader = loader
        self.block_size = block_size

    def reset(self) -> None:
        from scsiio.common import SCSIException

        try:
            self.loader.run_app(1)
        except OSError as exc:
            if getattr(exc, "backend_error_code", None) not in self.disconnect_codes:
                raise
            print(f"USB disconnected during reset: {exc}", flush=True)
        except (SCSIException, AssertionError) as exc:
            print(
                f"Reset did not return a confirmation; check for normal USB mode. ({exc})",
                flush=True,
            )


@contextmanager
def open_session(progress: TextIO):
    prepare_module_paths()
    backend = select_backend()
    if not backend.sound_flash:
        raise ValueError("Sound flash writes are unavailable on this backend.")
    open_device = backend.opener(detach=backend.detach_for_maintenance)

    loader_data = Path(core.UBOOT_TOOL) / "data"
    if not (loader_data / "usb-loaders.yaml").is_file() or not (loader_data / "chips.yaml").is_file():
        raise RuntimeError(f"Bundled loader data is missing under {loader_data}")

    existing_disks = backend.find_paths()
    normal_ports = find_speaker_ports()
    if len(normal_ports) > 1 or (existing_disks and normal_ports):
        raise RuntimeError("Multiple speaker interfaces were found; connect only the target speaker")
    if not existing_disks:
        progress.write(str(backend.request_uboot()) + "\n")
        progress.flush()
    path = core.wait_for_uboot(backend.find_paths, 8)
    progress.write(str(path) + "\n")
    progress.flush()
    def find_same_disk():
        paths = backend.find_paths()
        if paths and paths != [path]:
            raise RuntimeError("The UBOOT disk changed; reconnect only the target speaker and start again")
        return paths

    find_same_disk()
    with core.open_uboot_loader(path, find_same_disk, open_device) as (loader, block_size):
        if backend.keepalive:
            loader.needs_keepalive = True
        yield _DefaultSession(loader, block_size, backend.reset_disconnect_codes)


@contextmanager
def build_keepalive(loader, block_size):
    """Keep the BR28 loader active while the host builds the target, never during writes."""
    if getattr(loader, "needs_keepalive", False) is not True:
        yield
        return
    import threading
    stop = threading.Event()
    errors = []

    def poll():
        try:
            while not stop.wait(0.35):
                next(core.read_flash(loader, 0x119000, min(512, block_size), block_size))
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=poll)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join()
    if errors:
        raise errors[0]
