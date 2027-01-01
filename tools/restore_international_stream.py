#!/usr/bin/env python3
"""Recover the international ``stream.bin`` sectors of a Xiaomi Sound Party.

This is a targeted rescue for the common cross-region accident where a China
layout ``stream.bin`` was written over an international unit.  Only the six
4 KiB sectors containing the international ``stream.bin`` outer entry are
touched, matching the repository's verified resource-sector write scope.

Subcommands
-----------
dry-run
    Read the six UBOOT sectors and report whether they match the good image.
    Never writes and never resets the speaker.
restore
    Write only the differing international stream sectors over UBOOT, verify
    the readback, then reset.  Requires an existing UBOOT interface
    (``4c4a:3442`` / ``BR28 UBOOT1.00``); use ``--switch`` only if the normal
    mode ``3654:4655`` interface is present and shared with usbipd-win.
patch-backup
    Offline: replace the six stream sectors in a full 2 MiB dump (for example
    one read with an external SPI programmer) with the good international
    sectors, preserving VM/settings and every other byte.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_IMAGE = ROOT / "reference" / "dumps" / "xiaomi_sound_party_stock_dump1.bin"
IMAGE_SIZE = 0x200000
SECTOR_SIZE = 0x1000


def _prepare_paths() -> None:
    for path in (ROOT, ROOT / "tools", ROOT / "jl-uboot-tool", ROOT / "tools" / "_vendored"):
        if path.is_dir() and str(path) not in sys.path:
            sys.path.insert(0, str(path))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_image(path: Path) -> tuple[bytes, object]:
    _prepare_paths()
    from firmware_layout import detect_image_layout

    raw = path.read_bytes()
    if len(raw) != IMAGE_SIZE:
        raise ValueError(f"image must be exactly 2 MiB: {path} ({len(raw)} bytes)")
    info = detect_image_layout(raw)
    return raw, info


def _validate_international_layout(info) -> None:
    """Reject China-layout images before any write to an international unit."""
    if REFERENCE_IMAGE.is_file():
        ref_raw = REFERENCE_IMAGE.read_bytes()
        if len(ref_raw) == IMAGE_SIZE:
            _prepare_paths()
            from firmware_layout import detect_image_layout

            ref_layout = detect_image_layout(ref_raw).layout
            if info.layout != ref_layout:
                raise ValueError(
                    "target image has a different layout from the international "
                    f"reference ({info.layout.resource_start:#x}.."
                    f"{info.layout.resource_end:#x} vs "
                    f"{ref_layout.resource_start:#x}..{ref_layout.resource_end:#x}); "
                    "refusing to use a China-layout image"
                )


def _stream_sectors(layout) -> tuple[int, ...]:
    start = (layout.stream_entry_start // SECTOR_SIZE) * SECTOR_SIZE
    end = ((layout.stream_entry_end - 1) // SECTOR_SIZE + 1) * SECTOR_SIZE
    return tuple(range(start, end, SECTOR_SIZE))


def _read_sector(loader, offset: int, block_size: int) -> bytes:
    _prepare_paths()
    from tools.hardware import core

    return b"".join(
        core.read_flash(loader, offset, SECTOR_SIZE, min(512, block_size))
    )


def _wait_normal_mode(seconds: float = 12.0) -> bool | None:
    _prepare_paths()
    try:
        from tools.cfg_tool_probe import find_speaker_ports
    except Exception:
        return None
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if find_speaker_ports():
                return True
        except SystemExit:
            return None
        except Exception:
            pass
        time.sleep(0.25)
    return False


def _restore_backend():
    _prepare_paths()
    from tools.hardware.backend import select_backend

    backend = select_backend()
    if not backend.allow_flash:
        raise RuntimeError("Sector restore is disabled on this backend.")
    return backend


def _find_uboot(switch: bool):
    backend = _restore_backend()

    paths = backend.find_paths()
    if not paths and switch:
        print(backend.request_uboot(), flush=True)
        paths = backend.find_paths()
    if len(paths) > 1:
        raise RuntimeError("Multiple UBOOT interfaces found; connect only the target speaker.")
    return paths[0] if paths else None


def _open_loader(path: str):
    _prepare_paths()
    from tools.hardware import core
    backend = _restore_backend()

    return core.open_uboot_loader(
        path, backend.find_paths, backend.open_device
    )


def command_dry_run(args) -> int:
    good, info = _load_image(Path(args.image))
    _validate_international_layout(info)
    offsets = _stream_sectors(info.layout)
    path = _find_uboot(args.switch)
    if not path:
        parser_error = (
            "No Sound Party UBOOT interface (4c4a:3442 / BR28 UBOOT1.00) is present. "
            "The device must expose UBOOT before its flash can be accessed."
        )
        print(parser_error, file=sys.stderr)
        return 2
    with _open_loader(path) as (loader, block_size):
        for offset in offsets:
            before = _read_sector(loader, offset, block_size)
            after = good[offset:offset + SECTOR_SIZE]
            state = "OK" if before == after else "DIFFERS"
            print(
                f"{offset:#08x}: {state} current={_sha256(before)[:16]} "
                f"expected={_sha256(after)[:16]}",
                flush=True,
            )
    return 0


def command_restore(args) -> int:
    good, info = _load_image(Path(args.image))
    _validate_international_layout(info)
    offsets = _stream_sectors(info.layout)
    path = _find_uboot(args.switch)
    if not path:
        print(
            "No Sound Party UBOOT interface (4c4a:3442 / BR28 UBOOT1.00) is present. "
            "Do not keep retrying writes; first get the speaker into UBOOT.",
            file=sys.stderr,
        )
        return 2

    stamp = time.strftime("%Y%m%d-%H%M%S")
    work_dir = Path(args.work_dir) if args.work_dir else ROOT / "builds" / f"recovery-international-{stamp}"
    work_dir.mkdir(parents=True, exist_ok=False)
    report: dict = {
        "image": str(Path(args.image).resolve()),
        "imageSha256": _sha256(good),
        "layout": {
            "resourceStart": info.layout.resource_start,
            "resourceEnd": info.layout.resource_end,
            "streamEntryStart": info.layout.stream_entry_start,
            "streamEntryEnd": info.layout.stream_entry_end,
        },
        "sectors": [],
        "wrote": False,
    }

    with _open_loader(path) as (loader, block_size):
        tuples = []
        for offset in offsets:
            before = _read_sector(loader, offset, block_size)
            (work_dir / f"before-{offset:06x}.bin").write_bytes(before)
            after = good[offset:offset + SECTOR_SIZE]
            report["sectors"].append({
                "offset": offset,
                "beforeSha256": _sha256(before),
                "afterSha256": _sha256(after),
                "changed": before != after,
            })
            print(
                f"{offset:#08x}: {'write' if before != after else 'already OK'} "
                f"current={_sha256(before)[:16]} target={_sha256(after)[:16]}",
                flush=True,
            )
            if before != after:
                tuples.append((offset, before, after))

        if args.dry_run:
            print("Dry run: no sectors written and no reset performed.", flush=True)
            (work_dir / "report.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
            return 0

        if tuples:
            _prepare_paths()
            from tools.hardware import core

            captures = work_dir / "uboot-captures"
            core.flash_sectors(loader, block_size, tuples, captures)
            report["wrote"] = True

            for offset in offsets:
                after = _read_sector(loader, offset, block_size)
                expected = good[offset:offset + SECTOR_SIZE]
                if after != expected:
                    raise RuntimeError(f"post-write check failed at {offset:#x}")
            print("Verified all six international stream sectors.", flush=True)
        else:
            print("All six international stream sectors already match the good image.", flush=True)

        report["normalModeRestored"] = None
        if not args.no_reset:
            _prepare_paths()
            from scsiio.common import SCSIException

            try:
                loader.run_app(1)
            except (SCSIException, AssertionError) as exc:
                print(
                    "Reset did not return a confirmation; check for normal USB mode. "
                    f"({exc})",
                    flush=True,
                )
            restored = _wait_normal_mode(12.0)
            report["normalModeRestored"] = restored
            if restored:
                print("Normal-mode USB 3654:4655 restored.", flush=True)
            elif restored is False:
                print(
                    "WARNING: normal-mode USB 3654:4655 did not reappear after reset. "
                    "If you saw UBOOT return, re-run the restore tool.",
                    file=sys.stderr,
                )

    (work_dir / "report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Report: {work_dir / 'report.json'}", flush=True)
    return 0


def command_patch_backup(args) -> int:
    good, info = _load_image(Path(args.image))
    _validate_international_layout(info)
    current = bytearray(Path(args.current_dump).read_bytes())
    if len(current) != IMAGE_SIZE:
        raise ValueError(
            f"current dump must be exactly 2 MiB: {args.current_dump} ({len(current)} bytes)"
        )
    original = bytes(current)
    _prepare_paths()
    from firmware_layout import detect_image_layout

    try:
        current_info = detect_image_layout(original)
    except ValueError:
        current_info = None
    if current_info is not None and current_info.layout != info.layout:
        raise ValueError(
            "current dump has a different layout from the international reference; "
            "refusing to patch it as an international unit"
        )
    offsets = _stream_sectors(info.layout)
    for offset in offsets:
        current[offset:offset + SECTOR_SIZE] = good[offset:offset + SECTOR_SIZE]
    detect_image_layout(bytes(current))
    changed = [i for i, (left, right) in enumerate(zip(original, current)) if left != right]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(current)
    if changed:
        print(f"Changed {len(changed)} bytes ({min(changed):#x}..{max(changed):#x}).")
    else:
        print("No bytes changed; dump already matches the good stream sectors.")
    print(f"Saved: {out}")
    print(f"SHA-256: {_sha256(bytes(current))}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("dry-run", "read the six UBOOT sectors and compare without writing"),
        ("restore", "write and verify the six international stream sectors over UBOOT"),
    ):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument(
            "--image",
            default=str(REFERENCE_IMAGE),
            help="known-good international 2 MiB image (default: repository reference dump)",
        )
        cmd.add_argument("--switch", action="store_true", help="request UBOOT if normal mode 3654:4655 is present")
        if name == "restore":
            cmd.add_argument("--work-dir", help="new directory for before/readback captures and report")
            cmd.add_argument("--dry-run", action="store_true", help="only report differences; do not write")
            cmd.add_argument("--no-reset", action="store_true", help="leave the chip in UBOOT after verifying")

    patch = sub.add_parser(
        "patch-backup",
        help="offline: patch the six stream sectors in a full 2 MiB dump (e.g. from an SPI programmer)",
    )
    patch.add_argument("--image", default=str(REFERENCE_IMAGE), help="known-good international 2 MiB image")
    patch.add_argument("--current-dump", required=True, help="full 2 MiB dump read from the bricked speaker")
    patch.add_argument("--out", required=True, help="patched 2 MiB image to write back to the flash chip")

    args = parser.parse_args()
    try:
        if args.command == "dry-run":
            return command_dry_run(args)
        if args.command == "restore":
            return command_restore(args)
        if args.command == "patch-backup":
            return command_patch_backup(args)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
