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
import subprocess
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


def run_step(cmd: list[str]) -> str:
    proc = subprocess.run(
        cmd,
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise SystemExit(f"command failed ({proc.returncode}): {' '.join(cmd)}")
    return proc.stdout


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
    if len(stock) != IMAGE_SIZE:
        raise SystemExit(f"stock dump size {len(stock)} != {IMAGE_SIZE}")
    stock_sha = sha256_bytes(stock)

    stock_stream = extract_stock_stream(stock)
    sf = StreamFile(stock_stream)
    patch = json.loads(patch_path.read_text())
    applied = apply_patch(sf, patch)
    validate_info = sf.validate()
    patched_stream = bytes(sf.data)
    stream_spans = sf.diff_bytes(stock_stream)
    stream_changed_bytes = sum(b - a for a, b in stream_spans)

    outdir.mkdir(parents=True, exist_ok=True)
    stream_out = outdir / f"{args.name}_stream.bin"
    full_out = outdir / f"{args.name}_full.bin"
    sectors_dir = outdir / f"{args.name}_sectors"

    stream_out.write_bytes(patched_stream)

    # Clear stale sector artifacts for this prefix before regenerating them.
    if sectors_dir.is_dir():
        for old in sectors_dir.glob(f"{args.name}_*"):
            if old.is_file():
                old.unlink()

    # Build the full patched image via tools/build_stream_patch.py.
    try:
        sectors_outdir = str(sectors_dir.relative_to(ROOT))
    except ValueError:
        sectors_outdir = str(sectors_dir)
    stream_out_arg = display_path(stream_out)
    full_out_arg = display_path(full_out)
    stock_arg = display_path(stock_path)
    run_step(
        [
            sys.executable,
            str(TOOLS_DIR / "build_stream_patch.py"),
            "--stock",
            stock_arg,
            "--stream",
            stream_out_arg,
            "--out",
            full_out_arg,
        ]
    )

    full_image = full_out.read_bytes()
    if len(full_image) != IMAGE_SIZE:
        raise SystemExit(f"full image size {len(full_image)} != {IMAGE_SIZE}")

    # Generate 4 KiB sector patches and the verified flash plan.
    run_step(
        [
            sys.executable,
            str(TOOLS_DIR / "build_sector_patch.py"),
            "--stock",
            stock_arg,
            "--patched",
            full_out_arg,
            "--outdir",
            sectors_outdir,
            "--name",
            args.name,
        ]
    )

    embedded_stream = extract_embedded_stream(full_image)
    roundtrip_ok = embedded_stream == patched_stream

    full_diffs = [
        i for i, (a, b) in enumerate(zip(stock, full_image)) if a != b
    ]
    full_sectors = sorted({i // SECTOR_SIZE for i in full_diffs})
    stream_sectors = sorted(
        {i // SECTOR_SIZE for i, (a, b) in enumerate(zip(stock_stream, patched_stream)) if a != b}
    )
    manifest_path = sectors_dir / f"{args.name}_manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []

    # Confirm stock dump was not modified on disk.
    stock_after_sha = sha256_bytes(stock_path.read_bytes())
    if stock_after_sha != stock_sha:
        raise SystemExit("stock dump changed during build")

    print("=== tuning build validation report ===")
    print(f"patch          : {display_path(patch_path)} ({len(applied)} edits)")
    print(f"name           : {args.name}")
    print(f"stock dump     : {display_path(stock_path)} size={len(stock)} sha256={stock_sha}")
    print(
        f"stock stream   : size={len(stock_stream)} sha256={sha256_bytes(stock_stream)}"
    )
    print(
        f"patched stream : {display_path(stream_out)} size={len(patched_stream)} "
        f"sha256={validate_info['sha256']}"
    )
    print(
        f"  changed bytes: {stream_changed_bytes} in {len(stream_spans)} span(s); "
        f"stream sectors: {len(stream_sectors)} {stream_sectors}"
    )
    print(
        f"full image     : {display_path(full_out)} size={len(full_image)} "
        f"sha256={sha256_bytes(full_image)}"
    )
    print(f"  changed bytes: {len(full_diffs)}")
    print(
        f"  changed sectors: {len(full_sectors)} "
        + ", ".join(f"{s} (@{s * SECTOR_SIZE:#x})" for s in full_sectors)
    )
    print(
        f"  sector files : {display_path(sectors_dir)} "
        f"({len(manifest)} files)"
    )
    print(f"  flash plan   : {display_path(sectors_dir / f'{args.name}_flash_plan.json')}")
    print(
        f"round-trip     : {'PASS' if roundtrip_ok else 'FAIL'} "
        f"(embedded stream.bin sha256={sha256_bytes(embedded_stream)})"
    )
    if not roundtrip_ok:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
