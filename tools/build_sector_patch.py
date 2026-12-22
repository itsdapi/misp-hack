#!/usr/bin/env python3
"""Generate 4 KiB sector patch files for a Xiaomi Sound Party firmware image.

Compare two full images and write the changed resource sectors, an inspection
manifest and a plan for the Windows flasher.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

SECTOR = 4096
IMAGE_SIZE = 0x200000
RESOURCE_START = 0x0ECF20
RESOURCE_END = 0x123000


def plan_path(image, directory):
    resolved = Path(image).resolve()
    try:
        return os.path.relpath(resolved, directory.resolve())
    except ValueError:  # Separate Windows drives cannot use relative paths.
        return str(resolved)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stock', required=True)
    ap.add_argument('--patched', required=True)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--name', default='patched')
    args = ap.parse_args()

    stock = Path(args.stock).read_bytes()
    out = Path(args.patched).read_bytes()
    if len(stock) != IMAGE_SIZE or len(out) != IMAGE_SIZE:
        raise SystemExit('baseline and patched image must each be exactly 2 MiB')
    if stock[:RESOURCE_START] != out[:RESOURCE_START] or stock[RESOURCE_END:] != out[RESOURCE_END:]:
        raise SystemExit('changes must be within the resource region (0x0ECF20 to 0x123000, exclusive)')

    outdir = Path(args.outdir)
    sectors = sorted({i // SECTOR for i, (a, b) in enumerate(zip(stock, out)) if a != b})
    if not sectors:
        raise SystemExit('no byte differences detected')

    outdir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for s in sectors:
        a = s * SECTOR
        b = a + SECTOR
        data = out[a:b]
        changed = [a + i for i, (x, y) in enumerate(zip(stock[a:b], out[a:b])) if x != y]
        fn = outdir / f'{args.name}_sector_{s}.bin'
        fn.write_bytes(data)
        manifest.append({
            'sector': s,
            'offset': a,
            'file': str(fn),
            'changed_bytes': len(changed),
            'changed_range': [hex(min(changed)), hex(max(changed))] if changed else None,
            'sha256': hashlib.sha256(data).hexdigest(),
        })

    print(f'changed sectors: {len(sectors)}')
    for e in manifest:
        print(f"  sector {e['sector']} @{e['offset']:#08x} changed {e['changed_bytes']} bytes"
              f" ({e['changed_range'][0]}..{e['changed_range'][1]})")
    jsonfile = outdir / f'{args.name}_manifest.json'
    jsonfile.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    plan = {
        'baseline': plan_path(args.stock, outdir),
        'target': plan_path(args.patched, outdir),
        'baseline_sha256': hashlib.sha256(stock).hexdigest(),
        'target_sha256': hashlib.sha256(out).hexdigest(),
        'offsets': [entry['offset'] for entry in manifest],
    }
    flash_plan = outdir / f'{args.name}_flash_plan.json'
    flash_plan.write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
    print(f'wrote {jsonfile}')
    print(f'wrote {flash_plan}')


if __name__ == '__main__':
    main()
