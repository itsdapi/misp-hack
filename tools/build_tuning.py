#!/usr/bin/env python3
"""One-command offline build path for Xiaomi Sound Party tuning patches.

Given a tuning patch JSON (the same format as tools/stream_tool.py), this
script builds:
  1. builds/tuning/<name>_stream.bin          - patched stream.bin
  2. builds/tuning/<name>_full.bin            - full 2 MB patched image
  3. builds/tuning/<name>_sectors/            - 4 KiB sector patches and verified flash plan

It only reads the stock dump and never touches a hardware device.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
DEFAULT_STOCK = ROOT / "reference" / "dumps" / "xiaomi_sound_party_stock_dump1.bin"
DEFAULT_OUTDIR = ROOT / "builds" / "tuning"
SECTOR_SIZE = 4096
IMAGE_SIZE = 2097152
sys.path.insert(0, str(TOOLS_DIR))
from stream_tool import StreamFile, apply_patch  # noqa: E402
import build_tone_patch  # noqa: E402  (also sets up jltech import paths)
from firmware_layout import detect_image_layout  # noqa: E402
from build_stream_patch import build_full_image  # noqa: E402
from build_sector_patch import build_sector_artifacts  # noqa: E402


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def extract_stock_stream(stock: bytes) -> bytes:
    """Return stream.bin from either supported stock layout."""
    return detect_image_layout(stock).stream


def _extract_stream_for_layout(image: bytes, start: int, end: int) -> bytes:
    """Legacy helper retained for callers that pass explicit resource bounds."""
    info = detect_image_layout(image)
    if (info.layout.resource_start, info.layout.resource_end) != (start, end):
        raise ValueError(
            f"explicit resource bounds {start:#x}..{end:#x} do not match detected layout"
        )
    return info.stream


def extract_embedded_stream(image: bytes) -> bytes:
    return detect_image_layout(image).stream


def extract_stock_stream_bytes(stock: bytes) -> bytes:
    """Library variant that raises ValueError instead of SystemExit."""
    if len(stock) != IMAGE_SIZE:
        raise ValueError(f"stock dump size {len(stock)} != {IMAGE_SIZE}")
    try:
        return detect_image_layout(stock).stream
    except (SystemExit, KeyError, ValueError) as error:
        raise ValueError(str(error) or "unable to extract stream.bin from stock image") from None


def extract_import_stream_bytes(image: bytes) -> bytes:
    """Read stream.bin from either supported layout for import and snapshots."""
    return extract_stock_stream_bytes(image)


def build_tuning_artifacts(
    stock: bytes,
    stock_path: Path,
    patched_stream: bytes,
    name: str,
    outdir: Path,
) -> dict:
    """Build and validate all flash artifacts from a prepared patched stream.

    Raises ValueError on invalid inputs. Returns a structured report used by
    both the CLI report printer and MISP Studio.
    """
    if len(stock) != IMAGE_SIZE:
        raise ValueError(f"stock dump size {len(stock)} != {IMAGE_SIZE}")
    if not name or any(ch in name for ch in '/\\:*?"<>|') or name in (".", ".."):
        raise ValueError("invalid output name")
    stock_sha = sha256_bytes(stock)
    stock_info = detect_image_layout(stock)
    layout = stock_info.layout
    stock_stream = stock_info.stream
    sf = StreamFile(bytes(patched_stream))
    validate_info = sf.validate()
    patched_stream = bytes(sf.data)
    if len(patched_stream) != layout.stream_size:
        raise ValueError(
            f"patched stream.bin size {len(patched_stream)} != {layout.stream_size} "
            f"for {layout.name} layout"
        )
    stream_spans = sf.diff_bytes(stock_stream)
    stream_changed_bytes = sum(b - a for a, b in stream_spans)
    stream_sectors = sorted(
        {i // SECTOR_SIZE for i, (a, b) in enumerate(zip(stock_stream, patched_stream)) if a != b}
    )

    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    stream_out = outdir / f"{name}_stream.bin"
    full_out = outdir / f"{name}_full.bin"
    sectors_dir = outdir / f"{name}_sectors"

    stream_out.write_bytes(patched_stream)

    # Clear stale sector artifacts for this prefix before regenerating them.
    if sectors_dir.is_dir():
        for old in sectors_dir.glob(f"{name}_*"):
            if old.is_file():
                old.unlink()

    try:
        full_image = build_full_image(stock, patched_stream)
    except ValueError as error:
        raise ValueError(str(error)) from None
    full_out.write_bytes(full_image)
    if len(full_image) != IMAGE_SIZE:
        raise ValueError(f"full image size {len(full_image)} != {IMAGE_SIZE}")

    try:
        manifest, plan, paths = build_sector_artifacts(stock_path, full_out, sectors_dir, name)
    except ValueError as error:
        raise ValueError(str(error)) from None

    full_info = detect_image_layout(full_image)
    embedded_stream = full_info.stream
    roundtrip_ok = full_info.layout == layout and embedded_stream == patched_stream

    full_diffs = [i for i, (a, b) in enumerate(zip(stock, full_image)) if a != b]
    full_sectors = sorted({i // SECTOR_SIZE for i in full_diffs})

    return {
        "name": name,
        "outdir": str(outdir),
        "layout": {
            "name": layout.name,
            "resourceStart": layout.resource_start,
            "resourceEnd": layout.resource_end,
            "streamEntryStart": layout.stream_entry_start,
            "streamEntryEnd": layout.stream_entry_end,
            "allowedChangeStart": layout.change_start,
            "allowedChangeEnd": layout.change_end,
            "streamSize": layout.stream_size,
        },
        "baseline": {
            "path": str(stock_path),
            "size": len(stock),
            "sha256": stock_sha,
        },
        "stockStream": {
            "size": len(stock_stream),
            "sha256": sha256_bytes(stock_stream),
        },
        "patchedStream": {
            "path": str(stream_out),
            "size": len(patched_stream),
            "sha256": validate_info["sha256"],
            "changedBytes": stream_changed_bytes,
            "spans": [list(span) for span in stream_spans],
            "sectors": stream_sectors,
        },
        "fullImage": {
            "path": str(full_out),
            "size": len(full_image),
            "sha256": sha256_bytes(full_image),
            "changedBytes": len(full_diffs),
            "sectors": full_sectors,
        },
        "manifest": manifest,
        "manifestPath": str(paths["manifest"]),
        "planPath": str(paths["flash_plan"]),
        "plan": plan,
        "roundtrip": roundtrip_ok,
        "embeddedStreamSha256": sha256_bytes(embedded_stream),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("patch_json", help="tuning patch JSON understood by stream_tool.py")
    ap.add_argument("--name", default="tuning", help="output prefix (default: tuning)")
    ap.add_argument("--stock", default=str(DEFAULT_STOCK), help="stock 2 MB dump")
    ap.add_argument("--outdir", default=str(DEFAULT_OUTDIR), help="output directory")
    args = ap.parse_args(argv)

    patch_path = Path(args.patch_json)
    stock_path = Path(args.stock)
    outdir = Path(args.outdir)
    if not outdir.is_absolute():
        outdir = ROOT / outdir

    if not patch_path.is_file():
        raise SystemExit(f"patch JSON not found: {patch_path}")
    if not stock_path.is_file():
        raise SystemExit(f"stock dump not found: {stock_path}")

    stock = stock_path.read_bytes()
    stock_sha = sha256_bytes(stock)
    try:
        stock_stream = extract_stock_stream_bytes(stock)
        sf = StreamFile(stock_stream)
        patch = json.loads(patch_path.read_text())
        applied = apply_patch(sf, patch)
        patched_stream = bytes(sf.data)
        report = build_tuning_artifacts(stock, stock_path, patched_stream, args.name, outdir)
    except (ValueError, SystemExit) as error:
        raise SystemExit(str(error)) from None

    # Confirm stock dump was not modified on disk.
    stock_after_sha = sha256_bytes(stock_path.read_bytes())
    if stock_after_sha != stock_sha:
        raise SystemExit("stock dump changed during build")

    print("=== tuning build validation report ===")
    print(f"patch          : {display_path(patch_path)} ({len(applied)} edits)")
    print(f"name           : {report['name']}")
    layout = report["layout"]
    print(
        f"layout         : {layout['name']} resource=[{layout['resourceStart']:#x}, {layout['resourceEnd']:#x}) "
        f"change-scope=[{layout['allowedChangeStart']:#x}, {layout['allowedChangeEnd']:#x})"
    )
    print(f"stock dump     : {display_path(stock_path)} size={report['baseline']['size']} sha256={report['baseline']['sha256']}")
    print(
        f"stock stream   : size={report['stockStream']['size']} sha256={report['stockStream']['sha256']}"
    )
    print(
        f"patched stream : {display_path(Path(report['patchedStream']['path']))} size={report['patchedStream']['size']} "
        f"sha256={report['patchedStream']['sha256']}"
    )
    print(
        f"  changed bytes: {report['patchedStream']['changedBytes']} in {len(report['patchedStream']['spans'])} span(s); "
        f"stream sectors: {len(report['patchedStream']['sectors'])} {report['patchedStream']['sectors']}"
    )
    print(
        f"full image     : {display_path(Path(report['fullImage']['path']))} size={report['fullImage']['size']} "
        f"sha256={report['fullImage']['sha256']}"
    )
    print(f"  changed bytes: {report['fullImage']['changedBytes']}")
    print(
        f"  changed sectors: {len(report['fullImage']['sectors'])} "
        + ", ".join(f"{s} (@{s * SECTOR_SIZE:#x})" for s in report['fullImage']['sectors'])
    )
    print(
        f"  sector files : {display_path(Path(report['manifestPath']).parent)} "
        f"({len(report['manifest'])} files)"
    )
    print(f"  flash plan   : {display_path(Path(report['planPath']))}")
    print(
        f"round-trip     : {'PASS' if report['roundtrip'] else 'FAIL'} "
        f"(embedded stream.bin sha256={report['embeddedStreamSha256']})"
    )
    if not report["roundtrip"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
