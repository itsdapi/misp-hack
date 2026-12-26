#!/usr/bin/env python3
"""Build a full-image Xiaomi Sound Party firmware with a patched stream.bin.

This is the full-image counterpart of tools/stream_tool.py. It detects the
international or China resource layout, decrypts the resource region, replaces
the `stream.bin` resource with a same-size edited file, re-encrypts only the
resource area, and validates that no bytes outside the layout's allowed change
scope were touched.

The output can then be round-trip-unpacked and flashed after user approval.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / '_vendored'))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'jl-misctools' / 'firmware'))

from build_tone_patch import make_outer
from firmware_layout import (
    IMAGE_SIZE,
    crypt_resource_area,
    detect_image_layout,
    validate_change_scope,
)


def build_full_image(stock: bytes, new_stream: bytes) -> bytes:
    """Return the 2 MiB image with `stream.bin` replaced by ``new_stream``.

    Raises ValueError when the inputs do not match a supported stock layout.
    """
    if len(stock) != IMAGE_SIZE:
        raise ValueError(f'stock dump size {len(stock)} != {IMAGE_SIZE}')
    info = detect_image_layout(stock)
    layout = info.layout
    if len(new_stream) != layout.stream_size:
        raise ValueError(
            f'edited stream.bin size {len(new_stream)} != {layout.stream_size} '
            f'for {layout.name} layout; this tool only supports same-size in-place tuning edits.'
        )

    scratch = bytearray(stock)
    crypt_resource_area(scratch, layout)
    plain_entries = list(info.entries)
    stream_entry = plain_entries[-1]
    if stream_entry['name'] != 'stream.bin' or stream_entry['size'] != len(new_stream) + 32:
        raise ValueError(f'stream.bin entry mismatch: {stream_entry["name"]} size {stream_entry["size"]}')

    stream_block = make_outer('stream.bin', new_stream, stream_entry['flags'], stream_entry['resvd'], stream_entry['index'])
    other_blocks = b''.join(e['raw'] for e in plain_entries[:-1])
    new_res_plain = other_blocks + stream_block

    if len(new_res_plain) != layout.resource_length:
        raise ValueError(
            f'new resource length {len(new_res_plain):#x} != expected '
            f'{layout.resource_length:#x}; resource region would change size.'
        )

    scratch[layout.resource_start:layout.resource_end] = new_res_plain
    crypt_resource_area(scratch, layout)
    out = bytes(scratch)

    # Self-check: target must parse to the same structural layout and stream.bin must round-trip.
    target_info = detect_image_layout(out)
    if target_info.layout != layout:
        raise ValueError('self-check failed: target layout differs')
    if target_info.stream != new_stream:
        raise ValueError('self-check failed: stream.bin data differs')
    validate_change_scope(stock, out, info)
    return out


def diff_summary(stock: bytes, out: bytes) -> dict:
    diffs = [i for i, (a, b) in enumerate(zip(stock, out)) if a != b]
    secs = sorted({i // 4096 for i in diffs})
    return {
        'diffs': diffs,
        'changed_bytes': len(diffs),
        'sectors': secs,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stock', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--stream', required=True,
                    help='edited stream.bin, same size as the stock one')
    args = ap.parse_args()

    stock = Path(args.stock).read_bytes()
    new_stream = Path(args.stream).read_bytes()

    try:
        out = build_full_image(stock, new_stream)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    Path(args.out).write_bytes(out)

    summary = diff_summary(stock, out)
    print(f'stock sha256 : {hashlib.sha256(stock).hexdigest()}')
    print(f'output sha256: {hashlib.sha256(out).hexdigest()}')
    print(f'edited stream sha256: {hashlib.sha256(new_stream).hexdigest()}')
    print(f'changed bytes: {summary["changed_bytes"]}')
    if summary['diffs']:
        print(f'changed range: {min(summary["diffs"]):#x}..{max(summary["diffs"]):#x}')
        print(f'changed 4K sectors: {len(summary["sectors"])} {summary["sectors"]}')


if __name__ == '__main__':
    main()
