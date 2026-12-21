#!/usr/bin/env python3
"""Flash one built tuning's 4 KiB sectors through JieLi UBOOT, then verify.

Intended to run as root inside WSL/Linux after the UBOOT1.00 SCSI device
(`4c4a:3442`) has been attached. It waits for /dev/sgN with model UBOOT1.00,
reads the target sectors as a baseline, writes the patched sector files,
reads them back, SHA256-verifies them, and resets the chip.

The build output directory must come from tools/build_tuning.py:
    builds/tuning/<name>_sectors/<name>_manifest.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

SECTOR_SIZE = 4096


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def find_uboot_sg(timeout: float) -> Path | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for entry in Path("/sys/class/scsi_generic").glob("sg*"):
            try:
                model = (entry / "device" / "model").read_text().strip()
            except OSError:
                continue
            if model == "UBOOT1.00":
                dev = Path("/dev") / entry.name
                if dev.exists():
                    return dev
        time.sleep(0.02)
    return None


def resolve_sector_file(repo: Path, manifest_dir: Path, value: str) -> Path:
    p = Path(value)
    candidates = [p] if p.is_absolute() else [repo / p, manifest_dir / p, manifest_dir / p.name]
    for c in candidates:
        if c.is_file():
            return c.resolve()
    raise SystemExit(f"sector file not found: {value}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True, help="repo root (inside WSL/Linux filesystem)")
    ap.add_argument("--name", required=True, help="tuning name, e.g. mytuning")
    ap.add_argument("--out", required=True, help="directory for baseline/readback files")
    ap.add_argument("--ready", default=None, help="write a ready marker to this path")
    ap.add_argument("--timeout", type=float, default=60.0,
                    help="seconds to wait for UBOOT /dev/sgN (default 60)")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    sectors_dir = repo / "builds" / "tuning" / f"{args.name}_sectors"
    manifest_path = sectors_dir / f"{args.name}_manifest.json"
    if not manifest_path.is_file():
        print(f"ERROR: manifest not found: {manifest_path}", file=sys.stderr)
        print(f"Build it first: python3 tools/build_tuning.py <patch.json> --name {args.name}",
              file=sys.stderr)
        return 2

    entries = json.loads(manifest_path.read_text())
    if not entries:
        print("ERROR: empty sector manifest", file=sys.stderr)
        return 2

    sectors = []
    for e in entries:
        offset = int(e["offset"])
        if offset % SECTOR_SIZE:
            raise SystemExit(f"sector offset not 4 KiB aligned: {offset:#x}")
        sf = resolve_sector_file(repo, sectors_dir, e["file"])
        got_sha = sha256_file(sf)
        if got_sha != e["sha256"]:
            raise SystemExit(
                f"sector file hash mismatch for {sf}: expected {e['sha256']}, got {got_sha}"
            )
        sectors.append({
            "sector": int(e["sector"]),
            "offset": offset,
            "file": sf,
            "sha256": e["sha256"],
        })

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"tuning: {args.name} ({len(sectors)} sector(s))", flush=True)
    for s in sectors:
        print(f"  sector {s['sector']} @{s['offset']:#08x} <- {s['file']}", flush=True)

    if args.ready:
        Path(args.ready).write_text("ready\n")

    print(f"waiting up to {args.timeout:.0f}s for UBOOT1.00 /dev/sgN ...", flush=True)
    sg = find_uboot_sg(args.timeout)
    if sg is None:
        print("ERROR: UBOOT1.00 SCSI device did not appear", file=sys.stderr)
        return 3
    print(f"found UBOOT device: {sg}", flush=True)

    tool_dir = repo / "jl-uboot-tool"
    tool = tool_dir / "jluboottool.py"
    if not tool.is_file():
        print(f"ERROR: missing {tool}", file=sys.stderr)
        return 2

    cmds = []
    for s in sectors:
        cmds.append(f"read {s['offset']:#x} {SECTOR_SIZE:#x} {outdir}/baseline_{s['sector']}.bin")
    for s in sectors:
        cmds.append(f"write {s['offset']:#x} {s['file']}")
    for s in sectors:
        cmds.append(f"read {s['offset']:#x} {SECTOR_SIZE:#x} {outdir}/readback_{s['sector']}.bin")
    cmds.extend(["reset 1", "exit"])

    print("running jluboottool ...", flush=True)
    proc = subprocess.run(
        [sys.executable, "-u", str(tool), "--device", str(sg), *cmds],
        cwd=tool_dir,
    )
    print(f"jluboottool exit code: {proc.returncode}", flush=True)

    stock_path = repo / "dumps" / "xiaomi_sound_party_stock_dump1.bin"
    stock = stock_path.read_bytes() if stock_path.is_file() else None
    ok = True
    for s in sectors:
        base = outdir / f"baseline_{s['sector']}.bin"
        readback = outdir / f"readback_{s['sector']}.bin"
        if stock is not None and base.is_file() and len(stock) >= s["offset"] + SECTOR_SIZE:
            stock_sha = hashlib.sha256(stock[s["offset"]:s["offset"] + SECTOR_SIZE]).hexdigest()
            base_sha = sha256_file(base)
            match = "MATCH" if base_sha == stock_sha else "DIFFERS"
            print(f"baseline sector {s['sector']} vs stock: {match} "
                  f"(baseline={base_sha}, stock={stock_sha})", flush=True)
        rb_sha = sha256_file(readback)
        print(f"readback sector {s['sector']} expected={s['sha256']} got={rb_sha}", flush=True)
        if rb_sha != s["sha256"]:
            ok = False
            print(f"MISMATCH sector {s['sector']}", flush=True)

    if ok:
        print("PASS: all readback hashes match the patched sectors", flush=True)
        return 0
    print("FAIL: readback hash mismatch", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
