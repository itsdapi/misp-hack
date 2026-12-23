"""Independent sound-parameter flash module (MDZ-39-DB).

Single responsibility: flash ONLY the sound DSP parameter block (the outer
``stream.bin`` entry, CRC header + stream payload) into the speaker. It never
flashes arbitrary sectors — there is no sector-address parameter on the public
API, only a fixed sound-sector set derived from the stock outer entry layout.

Verified tools in ``tools/windows_uboot.py`` are used unchanged (never edited):
- ``read_flash`` to read the current bytes of the fixed sound sectors;
- ``flash_sectors`` to verify those current bytes immediately before erase,
  then erase/write/read back each full 4 KiB sector and emit its PASS marker.

Layout facts (stock fixed outer table, verified on stock and real-device images):
- Outer entries start at ``RES_START = 0x0ECF20``; fixed stock entries
  ``tone_en`` (169,728 B) + ``cfg_tool.bin`` (597 B) + ``p11_code.bin`` (11,724 B)
  total 182,049 B -> ``stream`` outer entry header starts at ``0x119641``.
- ``stream.bin`` data is 19,689 B; with its 32-byte outer CRC header the outer
  ``stream.bin`` entry spans ``[0x119641, 0x11E34A)`` = 19,721 B, ending at
  ``RES_OLD_END = 0x11E34A``.
- That entry range intersects exactly the six 4 KiB sectors
  ``0x119000, 0x11A000, 0x11B000, 0x11C000, 0x11D000, 0x11E000`` (indices 281..286).
- Bytes inside those six sectors outside the entry (prefix before ``0x119641`` and
  tail after ``0x11E34A``) are preserved verbatim from the device's current sector
  bytes, so non-entry content is not even rewritten from another image.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, TextIO

IMAGE_SIZE = 2 * 1024 * 1024
SECTOR_SIZE = 4096
STREAM_DATA_SIZE = 19689
OUTER_HEADER_SIZE = 32

ENTRY_END = 0x11E34A
ENTRY_START = ENTRY_END - OUTER_HEADER_SIZE - STREAM_DATA_SIZE  # 0x119641
SOUND_SECTORS: tuple[int, ...] = tuple(
    range(
        (ENTRY_START // SECTOR_SIZE) * SECTOR_SIZE,
        ((ENTRY_END - 1) // SECTOR_SIZE + 1) * SECTOR_SIZE,
        SECTOR_SIZE,
    )
)

# Hard safety invariants: fixed expected set and strictly inside resource region,
# far away from code region (<0x0ECF20) and VM/settings (0x123000..0x124FFF).
RESOURCE_START = 0x0ECF20
RESOURCE_END = 0x123000
assert ENTRY_START == 0x119641 and ENTRY_END == 0x11E34A
assert SOUND_SECTORS == (
    0x119000,
    0x11A000,
    0x11B000,
    0x11C000,
    0x11D000,
    0x11E000,
)
assert SOUND_SECTORS[0] > RESOURCE_START and SOUND_SECTORS[-1] + SECTOR_SIZE < RESOURCE_END

PASS_MARKER = "PASS: baseline and readback verified for every planned sector."
_HEX64 = frozenset("0123456789abcdefABCDEF")


def is_hex64(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(ch in _HEX64 for ch in value)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def work_root() -> Path:
    """Local non-elevated working directory for staged targets and flash jobs."""
    override = os.environ.get("MISP_FLASH_WORK_DIR")
    if override:
        root = Path(override)
    elif sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        root = Path(os.environ["LOCALAPPDATA"]) / "MISPStudio" / "flash-work"
    else:
        root = Path(tempfile.gettempdir()) / "misp-studio-flash-work"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _lock_path() -> Path:
    return work_root() / "active-sound-flash-helper.lock"


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, wintypes.DWORD(pid))
        if not handle:
            return False
        try:
            code = wintypes.DWORD(0)
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok and code.value == 259)  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def has_running_sound_flash_helper(*, pid_alive: Callable[[int], bool] = _pid_alive) -> int | None:
    """Return PID of a live helper holding the lock, or None (clears stale lock)."""
    path = _lock_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        pid = int(raw.get("pid", 0))
    except Exception:
        return None
    if pid != os.getpid() and pid_alive(pid):
        return pid
    return None


class _LockMarker:
    def __init__(self, path: Path):
        self._path = path
        self._pid = os.getpid()

    def __enter__(self) -> "_LockMarker":
        payload = json.dumps({"pid": self._pid, "startedAt": int(time.time() * 1000)}).encode("utf-8")
        tmp = self._path.with_name(f".{self._path.name}.{self._pid}.tmp")
        tmp.write_bytes(payload)
        os.replace(tmp, self._path)
        return self

    def __exit__(self, *exc: Any) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if int(raw.get("pid", -1)) == self._pid and self._path.exists():
                self._path.unlink()
        except Exception:
            pass


def sector_write_tuples(
    before_sectors: dict[int, bytes],
    target_image: bytes,
) -> list[tuple[int, bytes, bytes]]:
    """Build ``(offset, before, after)`` tuples for the fixed 6 sound sectors only.

    Only the outer ``stream.bin`` entry byte range ``[ENTRY_START, ENTRY_END)`` is
    copied from ``target_image``; all other bytes in each 4 KiB sector come from
    ``before_sectors`` (current device bytes) so non-entry bytes stay untouched.
    Rejects any missing or extra sector address.
    """
    if not isinstance(target_image, (bytes, bytearray)) or len(target_image) != IMAGE_SIZE:
        raise ValueError("target image must be exactly 2 MiB")
    if not isinstance(before_sectors, dict) or set(before_sectors) != set(SOUND_SECTORS):
        raise ValueError("before_sectors must contain exactly the 6 fixed sound sectors")
    result: list[tuple[int, bytes, bytes]] = []
    for offset in SOUND_SECTORS:
        before = before_sectors[offset]
        if not isinstance(before, (bytes, bytearray)) or len(before) != SECTOR_SIZE:
            raise ValueError(f"sector {offset:#x} before data must be 4096 bytes")
        after = bytearray(before)
        ov_start = max(offset, ENTRY_START)
        ov_end = min(offset + SECTOR_SIZE, ENTRY_END)
        if ov_start < ov_end:
            after[ov_start - offset : ov_end - offset] = target_image[ov_start:ov_end]
        result.append((offset, before, bytes(after)))
    return result


def _atomic_write_json(path: Path, payload: Any) -> None:
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{int(time.time() * 1000)}")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


class _Tee(io.TextIOBase):
    """Tee lines to ``progress`` (flushed per line) and an optional console stream."""

    def __init__(self, progress: TextIO, console: TextIO | None = None):
        self._progress = progress
        self._console = console
        self._buf = ""

    def write(self, text: str) -> int:
        if not text:
            return 0
        if self._console is not None:
            try:
                self._console.write(text)
            except Exception:
                pass
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._progress.write(line + "\n")
            self._progress.flush()
        return len(text)

    def flush(self) -> None:
        if self._buf:
            self._progress.write(self._buf + "\n")
            self._buf = ""
        self._progress.flush()
        if self._console is not None:
            try:
                self._console.flush()
            except Exception:
                pass


def _prepare_module_paths() -> None:
    root = Path(__file__).resolve().parents[1]
    extras = [root / "tools", root / "jl-uboot-tool", root / "tools" / "_vendored"]
    if not getattr(sys, "frozen", False):
        pylib = root / "builds" / "overnight" / "pylib"
        if pylib.is_dir():
            extras.append(pylib)
    for extra in extras:
        if extra.is_dir() and str(extra) not in sys.path:
            sys.path.insert(0, str(extra))
    for name in ("windows_devices", "windows_scsi", "windows_usbip"):
        try:
            module = __import__(f"tools.{name}", fromlist=[name])
            sys.modules.setdefault(name, module)
        except Exception:
            pass


class _DefaultSession:
    """Real UBOOT session handle; ``reset`` must be called while inside context."""

    def __init__(self, device: Any, loader: Any, block_size: int):
        self._device = device
        self.loader = loader
        self.block_size = block_size

    def reset(self) -> None:
        from scsiio.common import SCSIException

        try:
            self.loader.run_app(1)
        except (SCSIException, AssertionError) as exc:
            print(
                f"Reset did not return a confirmation; check for normal USB mode. ({exc})",
                flush=True,
            )


@contextmanager
def _default_session_factory(progress: TextIO):
    if sys.platform != "win32":
        raise ValueError("Sound flash maintenance mode is only supported on Windows.")
    _prepare_module_paths()
    from tools import windows_devices, windows_scsi, windows_uboot, windows_usbip

    loader_data = Path(windows_uboot.UBOOT_TOOL) / "data"
    if not (loader_data / "usb-loaders.yaml").is_file() or not (loader_data / "chips.yaml").is_file():
        raise RuntimeError(f"Bundled loader data is missing under {loader_data}")

    switch = True
    if switch and not windows_devices.find_uboot_paths():
        progress.write(str(windows_usbip.request_uboot()) + "\n")
        progress.flush()
    path = windows_uboot.wait_for_uboot(windows_devices.find_uboot_paths, 8 if switch else 0)
    progress.write(str(path) + "\n")
    progress.flush()
    with windows_scsi.WindowsSCSI(path) as device:
        windows_uboot.verify_inquiry(device)
        loader, block_size = windows_uboot.start_loader(device)
        yield _DefaultSession(device, loader, block_size)


def default_normal_mode_check(timeout: float = 12.0) -> bool:
    import time as _time

    _prepare_module_paths()
    deadline = _time.monotonic() + timeout
    while True:
        try:
            from tools.cfg_tool_probe import find_speaker_ports

            if find_speaker_ports():
                return True
        except Exception:
            pass
        if _time.monotonic() >= deadline:
            return False
        _time.sleep(0.25)


def run_sound_flash_session(
    job_dir: Path,
    target_image: bytes,
    target_sha256: str,
    job_id: str,
    progress: TextIO,
    *,
    session_factory: Callable[[TextIO], Any] | None = None,
    normal_mode_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Execute one sound flash job and write ``job_dir/result.json``.

    - Verifies target size and ``target_sha256`` before opening any device.
    - Reads the 6 fixed sectors, builds entry-only patched full-sector tuples, and
      calls unchanged ``windows_uboot.flash_sectors`` (its pre-erase baseline check
      and post-write sector readback checks run unmodified).
    - Resets once via ``run_app(1)`` only on full success (same as verified CLI on
      error: stop without reset and without auto-retry when a write fails).
    - Writes a single ``result.json`` describing outcome; never retries a flash.
    """
    started = time.time()
    _prepare_module_paths()
    from tools import windows_uboot

    job_dir = Path(job_dir)
    result_path = job_dir / "result.json"
    if not is_hex64(target_sha256) or sha256_hex(bytes(target_image)) != target_sha256:
        result = {
            "jobId": job_id,
            "op": "sound_flash",
            "status": "failed",
            "success": False,
            "exitCode": 1,
            "phase": "verify-target",
            "error": "Target image hash does not match the confirmed target SHA-256",
            "targetSha256": target_sha256,
            "offsets": list(SOUND_SECTORS),
            "startedAt": started,
            "finishedAt": time.time(),
            "warnings": [],
        }
        _atomic_write_json(result_path, result)
        return result

    factory = session_factory or _default_session_factory
    tee_out = _Tee(progress, sys.stdout)
    tee_err = _Tee(progress, sys.stderr)
    old_out, old_err = sys.stdout, sys.stderr
    failure: dict[str, Any] | None = None
    offsets_list = list(SOUND_SECTORS)

    with _LockMarker(_lock_path()):
        sys.stdout, sys.stderr = tee_out, tee_err
        try:
            progress.write(f"[job] sound_flash sectors={len(SOUND_SECTORS)} entry=[{ENTRY_START:#x}, {ENTRY_END:#x})\n")
            progress.flush()
            with factory(progress) as session:
                loader = session.loader
                block_size = session.block_size
                read_size = min(512, block_size)
                before_sectors: dict[int, bytes] = {}
                for offset in SOUND_SECTORS:
                    data = b"".join(windows_uboot.read_flash(loader, offset, SECTOR_SIZE, read_size))
                    if len(data) != SECTOR_SIZE:
                        raise RuntimeError(f"Short pre-read at sector {offset:#x}")
                    before_sectors[offset] = data
                progress.write("[status] 已读取 6 个目标音效扇区的设备当前内容，尚未开始擦写\n")
                progress.flush()

                tuples = sector_write_tuples(before_sectors, bytes(target_image))
                captures_dir = job_dir / "sound-captures"
                _atomic_write_json(
                    job_dir / "sound-flash-record.json",
                    {
                        "scope": "sound-entry-in-fixed-sectors",
                        "entryStart": ENTRY_START,
                        "entryEnd": ENTRY_END,
                        "sectorSize": SECTOR_SIZE,
                        "offsets": offsets_list,
                        "targetSha256": target_sha256,
                    },
                )
                # Unchanged verified writer: baseline check before first erase,
                # then full 4 KiB erase/write/readback per sector and PASS line.
                windows_uboot.flash_sectors(loader, block_size, tuples, captures_dir)
                session.reset()
        except Exception as error:  # noqa: BLE001 - job boundary converts to result.json
            failure = {
                "jobId": job_id,
                "op": "sound_flash",
                "status": "failed",
                "success": False,
                "exitCode": 1,
                "error": str(error) or error.__class__.__name__,
                "targetSha256": target_sha256,
                "offsets": offsets_list,
                "startedAt": started,
                "finishedAt": time.time(),
                "warnings": [],
            }
        finally:
            sys.stdout, sys.stderr = old_out, old_err
            tee_out.flush()
            tee_err.flush()

    if failure is not None:
        _atomic_write_json(result_path, failure)
        return failure

    warnings: list[str] = []
    normal_restored: bool | None = None
    check = normal_mode_check or default_normal_mode_check
    try:
        normal_restored = bool(check())
    except Exception:
        normal_restored = None
    if normal_restored is False:
        warnings.append("复位后未检测到普通模式 USB 3654:4655 重新出现，请检查音箱状态与数据线连接。")
        progress.write(f"[warning] {warnings[-1]}\n")
        progress.flush()
    elif normal_restored is True:
        progress.write("[status] 普通模式 USB 3654:4655 已恢复\n")
        progress.flush()

    result = {
        "jobId": job_id,
        "op": "sound_flash",
        "status": "written",
        "success": True,
        "exitCode": 0,
        "error": None,
        "targetSha256": target_sha256,
        "offsets": offsets_list,
        "sectorSize": SECTOR_SIZE,
        "startedAt": started,
        "finishedAt": time.time(),
        "normalModeRestored": normal_restored,
        "warnings": warnings,
    }
    _atomic_write_json(result_path, result)
    return result
