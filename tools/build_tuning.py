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
DEFAULT_STOCK = ROOT / "dumps" / "xiaomi_sound_party_stock_dump1.bin"
DEFAULT_OUTDIR = ROOT / "builds" / "tuning"
SECTOR_SIZE = 4096
IMAGE_SIZE = 2097152

sys.path.insert(0, str(TOOLS_DIR))
from stream_tool import StreamFile, apply_patch  # noqa: E402
import build_tone_patch  # noqa: E402  (also sets up jltech import paths)
from build_tone_patch import (  # noqa: E402
    APP_BASE,
    CHIPKEY,
    RES_OLD_END,
    RES_START,
    parse_outer_entries,
)
from jltech.cipher import jl_sfc_cipher  # noqa: E402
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
    scratch = bytearray(stock)
    jl_sfc_cipher(scratch, RES_START, RES_OLD_END - RES_START, APP_BASE, CHIPKEY)
    entries = parse_outer_entries(scratch, RES_START, RES_OLD_END)
    if [e["name"] for e in entries] != [
        "tone_en",
        "cfg_tool.bin",
        "p11_code.bin",
        "stream.bin",
    ]:
        raise SystemExit(
            f"unexpected stock resource entries: {[e['name'] for e in entries]}"
        )
    return bytes(entries[-1]["data"])


def extract_embedded_stream(image: bytes) -> bytes:
    check = bytearray(image)
    jl_sfc_cipher(check, RES_START, RES_OLD_END - RES_START, APP_BASE, CHIPKEY)
    entries = parse_outer_entries(check, RES_START, RES_OLD_END)
    if not entries or entries[-1]["name"] != "stream.bin":
        raise SystemExit("round-trip failed: stream.bin entry missing from image")
    return bytes(entries[-1]["data"])


def extract_stock_stream_bytes(stock: bytes) -> bytes:
    """Library variant that raises ValueError instead of SystemExit."""
    if len(stock) != IMAGE_SIZE:
        raise ValueError(f"stock dump size {len(stock)} != {IMAGE_SIZE}")
    try:
        return extract_stock_stream(stock)
    except (SystemExit, KeyError, ValueError) as error:
        raise ValueError(str(error) or "unable to extract stream.bin from stock image") from None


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
    stock_stream = extract_stock_stream_bytes(stock)
    sf = StreamFile(bytes(patched_stream))
    validate_info = sf.validate()
    patched_stream = bytes(sf.data)
    if len(patched_stream) != 19689:
        raise ValueError(f"patched stream.bin size {len(patched_stream)} != 19689")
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

    embedded_stream = extract_stock_stream_bytes(full_image)
    roundtrip_ok = embedded_stream == patched_stream

    full_diffs = [i for i, (a, b) in enumerate(zip(stock, full_image)) if a != b]
    full_sectors = sorted({i // SECTOR_SIZE for i in full_diffs})

    return {
        "name": name,
        "outdir": str(outdir),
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
