#!/usr/bin/env python3
"""Generate 4 KiB sector patch files for a Xiaomi Sound Party firmware image.

Compare two full images, verify the change stays inside the layout-specific
allowed scope, and write the changed resource sectors, an inspection manifest
and a plan for the Windows flasher.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

try:
    from tools.firmware_layout import (
        IMAGE_SIZE,
        SECTOR_SIZE,
        validate_change_scope,
    )
except ImportError:  # Direct script execution from tools/.
    from firmware_layout import (
        IMAGE_SIZE,
        SECTOR_SIZE,
        validate_change_scope,
    )

SECTOR = SECTOR_SIZE


def plan_path(image, directory):
    resolved = Path(image).resolve()
    try:
        return os.path.relpath(resolved, Path(directory).resolve())
    except ValueError:  # Separate Windows drives cannot use relative paths.
        return str(resolved)


def build_sector_artifacts(stock_path, patched_path, outdir, name: str):
    """Write sector files, manifest and flash plan; return (manifest, plan, paths)."""
    stock = Path(stock_path).read_bytes()
    out = Path(patched_path).read_bytes()
    if len(stock) != IMAGE_SIZE or len(out) != IMAGE_SIZE:
        raise ValueError('baseline and patched image must each be exactly 2 MiB')
    try:
        baseline_info, target_info = validate_change_scope(stock, out)
    except ValueError as error:
        raise ValueError(str(error)) from None
    layout = baseline_info.layout
    if target_info.layout != layout:
        raise ValueError('baseline and patched image layouts differ')

    outdir = Path(outdir)
    sectors = sorted({i // SECTOR for i, (a, b) in enumerate(zip(stock, out)) if a != b})
    if not sectors:
        raise ValueError('no byte differences detected')

    outdir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for s in sectors:
        a = s * SECTOR
        b = a + SECTOR
        data = out[a:b]
        changed = [a + i for i, (x, y) in enumerate(zip(stock[a:b], out[a:b])) if x != y]
        fn = outdir / f'{name}_sector_{s}.bin'
        fn.write_bytes(data)
        manifest.append({
            'sector': s,
            'offset': a,
            'file': str(fn),
            'changed_bytes': len(changed),
            'changed_range': [hex(min(changed)), hex(max(changed))] if changed else None,
            'sha256': hashlib.sha256(data).hexdigest(),
        })

    jsonfile = outdir / f'{name}_manifest.json'
    jsonfile.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    plan = {
        'baseline': plan_path(stock_path, outdir),
        'target': plan_path(patched_path, outdir),
        'baseline_sha256': hashlib.sha256(stock).hexdigest(),
        'target_sha256': hashlib.sha256(out).hexdigest(),
        'offsets': [entry['offset'] for entry in manifest],
        'layout': layout.name,
        'allowed_change_start': layout.change_start,
        'allowed_change_end': layout.change_end,
    }
    flash_plan = outdir / f'{name}_flash_plan.json'
    flash_plan.write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
    return manifest, plan, {'manifest': jsonfile, 'flash_plan': flash_plan}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stock', required=True)
    ap.add_argument('--patched', required=True)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--name', default='patched')
    args = ap.parse_args()

    try:
        manifest, _plan, paths = build_sector_artifacts(args.stock, args.patched, args.outdir, args.name)
    except ValueError as error:
        raise SystemExit(str(error)) from None

    print(f'changed sectors: {len(manifest)}')
    for e in manifest:
        print(f"  sector {e['sector']} @{e['offset']:#08x} changed {e['changed_bytes']} bytes"
              f" ({e['changed_range'][0]}..{e['changed_range'][1]})")
    print(f'wrote {paths["manifest"]}')
    print(f'wrote {paths["flash_plan"]}')


if __name__ == '__main__':
    main()
