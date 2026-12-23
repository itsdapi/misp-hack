#!/usr/bin/env python3
"""Build a full-image Xiaomi Sound Party firmware with a patched stream.bin.

This is the full-image counterpart of tools/stream_tool.py. It decrypts the
resource region, replaces the `stream.bin` resource with a same-size edited
file, re-encrypts only the affected region, and writes the 2 MB image.

The output can then be round-trip-unpacked and flashed after user approval.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / '_vendored'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'jl-misctools' / 'firmware'))

from build_tone_patch import parse_outer_entries, make_outer
from jltech.cipher import jl_sfc_cipher

APP_BASE = 0x2000
CHIPKEY = 0x3496
RES_START = 0xECF20
RES_OLD_END = 0x11E34A
EXPECTED_STREAM_SIZE = 19689


def build_full_image(stock: bytes, new_stream: bytes) -> bytes:
    """Return the 2 MiB image with `stream.bin` replaced by ``new_stream``.

    Raises ValueError when the inputs do not match the stock layout.
    """
    if len(new_stream) != EXPECTED_STREAM_SIZE:
        raise ValueError(
            f'edited stream.bin size {len(new_stream)} != {EXPECTED_STREAM_SIZE}; '
            'this tool only supports same-size in-place tuning edits.'
        )

    scratch = bytearray(stock)
    jl_sfc_cipher(scratch, RES_START, RES_OLD_END - RES_START, APP_BASE, CHIPKEY)
    entries = parse_outer_entries(scratch, RES_START, RES_OLD_END)
    if [e['name'] for e in entries] != ['tone_en', 'cfg_tool.bin', 'p11_code.bin', 'stream.bin']:
        raise ValueError(f'unexpected resource entries: {[e["name"] for e in entries]}')

    stream_entry = entries[-1]
    if stream_entry['name'] != 'stream.bin' or stream_entry['size'] != len(new_stream) + 32:
        raise ValueError(f'stream.bin entry mismatch: {stream_entry["name"]} size {stream_entry["size"]}')

    stream_block = make_outer('stream.bin', new_stream, stream_entry['flags'], stream_entry['resvd'], stream_entry['index'])
    other_blocks = b''.join(e['raw'] for e in entries[:-1])
    new_res_plain = other_blocks + stream_block

    if len(new_res_plain) != RES_OLD_END - RES_START:
        raise ValueError(
            f'new resource length {len(new_res_plain):#x} != expected '
            f'{RES_OLD_END - RES_START:#x}; resource region would change size.'
        )

    out = bytearray(stock)
    out[RES_START:RES_START + len(new_res_plain)] = new_res_plain
    jl_sfc_cipher(out, RES_START, len(new_res_plain), APP_BASE, CHIPKEY)

    # self-check: decrypt the new image and confirm stream.bin round-trips.
    check = bytearray(out)
    jl_sfc_cipher(check, RES_START, RES_OLD_END - RES_START, APP_BASE, CHIPKEY)
    check_entries = parse_outer_entries(check, RES_START, RES_OLD_END)
    if check_entries[-1]['name'] != 'stream.bin':
        raise ValueError('self-check failed: stream.bin entry missing')
    if bytes(check_entries[-1]['data']) != new_stream:
        raise ValueError('self-check failed: stream.bin data differs')
    return bytes(out)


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
