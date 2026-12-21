#!/usr/bin/env python3
"""Generate 4 KiB sector patch files for a Xiaomi Sound Party firmware image.

This tool takes the original stock 2 MB dump and a patched 2 MB image, finds
the 4 KiB flash sectors that differ, and writes each changed sector to a
separate binary file. It also emits a ready-to-run command list for
`jluboottool.py` so that only the changed sectors need to be written to flash.

This keeps the rest of the flash (especially VM/settings) untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

SECTOR = 4096


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stock', required=True)
    ap.add_argument('--patched', required=True)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--name', default='patched')
    args = ap.parse_args()

    stock = Path(args.stock).read_bytes()
    out = Path(args.patched).read_bytes()
    if len(stock) != len(out):
        raise SystemExit('stock and patched image sizes differ')

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    sectors = sorted({i // SECTOR for i, (a, b) in enumerate(zip(stock, out)) if a != b})
    if not sectors:
        raise SystemExit('no byte differences detected')

    commands = []
    manifest = []
    for s in sectors:
        a = s * SECTOR
        b = a + SECTOR
        data = out[a:b]
        changed = [a + i for i, (x, y) in enumerate(zip(stock[a:b], out[a:b])) if x != y]
        fn = outdir / f'{args.name}_sector_{s}.bin'
        fn.write_bytes(data)
        commands.append(f'write {a:#x} {fn}')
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
    cmdfile = outdir / f'{args.name}_jluboottool_commands.txt'
    cmdfile.write_text('\n'.join(commands) + '\n')
    argsfile = outdir / f'{args.name}_jluboottool_args.txt'
    argsfile.write_text(' '.join(commands) + '\n')
    jsonfile = outdir / f'{args.name}_manifest.json'
    jsonfile.write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'wrote {cmdfile}')
    print(f'wrote {argsfile}')
    print(f'wrote {jsonfile}')


if __name__ == '__main__':
    main()
