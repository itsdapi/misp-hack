#!/usr/bin/env python3
import argparse, struct, hashlib, sys
from pathlib import Path
_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))
sys.path.insert(0, str(_TOOLS_DIR / '_vendored'))

sys.path.insert(0, str(_TOOLS_DIR.parent / 'jl-misctools' / 'firmware'))
from jltech.crc import jl_crc16
from jltech.cipher import jl_sfc_cipher
try:
    from tools.firmware_layout import crypt_resource_area, detect_image_layout
except ImportError:
    from firmware_layout import crypt_resource_area, detect_image_layout

APP_BASE = 0x2000
CHIPKEY = 0x3496
RES_START = 0xECF20
RES_OLD_END = 0x11E34A

def parse_outer_entries(buf, start, end):
    entries = []
    pos = start
    while pos < end:
        if end - pos < 32:
            raise ValueError(f'truncated outer header at {pos:#x}')
        hcrc, hdr = struct.unpack_from('<H30s', buf, pos)
        if jl_crc16(hdr) != hcrc:
            raise ValueError(f'outer header crc mismatch at {pos:#x}')
        edcrc, eoff, esize, eflags, eresvd, eindex, ename = struct.unpack('<HIIBBH16s', hdr)
        name = ename.split(b'\0', 1)[0].decode('ascii')
        if eoff != 0x20:
            raise ValueError(f'unexpected outer offset {eoff:#x} for {name}')
        if not 32 <= esize <= end - pos:
            raise ValueError(f'outer entry size out of range for {name}: {esize:#x}')
        data_start = pos + 32
        data_end = pos + esize
        data = bytes(buf[data_start:data_end])
        if jl_crc16(data) != edcrc:
            raise ValueError(f'outer data crc mismatch for {name}')
        entries.append({
            'pos': pos, 'name': name, 'flags': eflags, 'resvd': eresvd,
            'index': eindex, 'data': data, 'raw': bytes(buf[pos:data_end]),
            'crc': edcrc, 'size': esize,
        })
        pos = data_end
        if eindex != 0:
            break
    if pos != end:
        raise ValueError(f'outer entries end {pos:#x} != expected {end:#x}')
    return entries

def parse_inner_entries(buf, outer_pos):
    # inner directory starts right after outer 32-byte header
    base = outer_pos
    hdr_start = outer_pos + 32
    headers = []
    i = 0
    while True:
        off = hdr_start + i*32
        hcrc, hdr = struct.unpack_from('<H30s', buf, off)
        if jl_crc16(hdr) != hcrc:
            raise ValueError(f'inner hdr crc mismatch at {off:#x}')
        edcrc, eoff, esize, eflags, eresvd, eindex, ename = struct.unpack('<HIIBBH16s', hdr)
        name = ename.split(b'\0', 1)[0].decode('ascii')
        if eflags != 0x82:
            raise ValueError(f'unexpected inner flags {eflags:#x} for {name}')
        data_start = base + eoff
        data = bytes(buf[data_start:data_start+esize])
        if jl_crc16(data) != edcrc:
            raise ValueError(f'inner data crc mismatch for {name}')
        headers.append({
            'name': name, 'data': data, 'flags': eflags, 'resvd': eresvd,
            'index': eindex, 'offset': eoff, 'size': esize,
        })
        i += 1
        if eindex != 0:
            break
    # Data offsets are aligned relative to the outer entry base; the outer
    # entry itself is not necessarily 16-byte aligned (e.g. China layout).
    exp_rel = hdr_start + len(headers) * 32 - base
    for h in headers:
        if h['offset'] != exp_rel:
            raise ValueError(
                f"inner offset mismatch for {h['name']}: {base + h['offset']:#x} != {base + exp_rel:#x}"
            )
        exp_rel = (exp_rel + h['size'] + 15) & ~15
    return headers, base + exp_rel

def build_inner_dir(files):
    n = len(files)
    hdr_table_size = n*32
    data_off = 0x20 + hdr_table_size
    headers_bytes = bytearray()
    data_bytes = bytearray()
    for i, (name, data) in enumerate(files):
        assert len(name.encode('ascii')) <= 15
        eoff = data_off + len(data_bytes)
        hdr = struct.pack('<HIIBBH16s',
                          jl_crc16(data), eoff, len(data), 0x82, 0xFF,
                          1 if i == n-1 else 0,
                          name.encode('ascii'))
        headers_bytes += struct.pack('<H30s', jl_crc16(hdr), hdr)
        data_bytes += data
        pad = (-len(data)) % 16
        data_bytes += b'\xFF' * pad
    return bytes(headers_bytes + data_bytes)

def make_outer(name, data, flags, resvd, index):
    hdr = struct.pack('<HIIBBH16s',
                      jl_crc16(data), 0x20, len(data)+32, flags, resvd, index,
                      name.encode('ascii'))
    return struct.pack('<H30s', jl_crc16(hdr), hdr) + data

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stock', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--replace', action='append', required=True,
                    help='NAME=FILE, replace tone file NAME with contents of FILE')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()

    stock = bytes(Path(args.stock).read_bytes())
    info = detect_image_layout(stock)
    layout = info.layout
    repl = {}
    for spec in args.replace:
        name, path = spec.split('=', 1)
        repl[name] = Path(path).read_bytes()

    # decrypt resource region in a scratch copy
    scratch = bytearray(stock)
    crypt_resource_area(scratch, layout)

    entries = parse_outer_entries(scratch, layout.resource_start, layout.resource_end)
    if [e['name'] for e in entries] != ['tone_en', 'cfg_tool.bin', 'p11_code.bin', 'stream.bin']:
        raise SystemExit('unexpected resource entry list: %r' % [e['name'] for e in entries])
    if [e['index'] for e in entries] != [0,0,0,1]:
        raise SystemExit('unexpected index flags')
    tone = entries[0]
    inner_files, inner_data_end = parse_inner_entries(scratch, tone['pos'])
    inner_dir_original = tone['data']
    if inner_data_end != tone['pos'] + tone['size']:
        # inner dict data should fill outer block; note inner_data_end is abs
        raise SystemExit(f'inner end {inner_data_end:#x} != outer end {tone["pos"]+tone["size"]:#x}')
    if inner_data_end - (tone['pos']+32) != len(inner_dir_original):
        raise SystemExit('inner dir length mismatch')
    print('original tone files:', len(inner_files), 'dir len', hex(len(inner_dir_original)))

    new_files = []
    unchanged = []
    for f in inner_files:
        name = f['name']
        if name in repl:
            data = repl[name]
            print(f'replacing {name}: {len(f["data"])} -> {len(data)} bytes')
        else:
            data = f['data']
        new_files.append((name, data))

    # ensure no requested replacement missing
    names = {n for n,_ in new_files}
    for n in repl:
        if n not in names:
            raise SystemExit(f'replacement target {n!r} not present')

    new_dir = build_inner_dir(new_files)
    print('new dir len', hex(len(new_dir)))
    new_tone_block = make_outer('tone_en', new_dir, 0x83, 0x00, 0)
    # copy following blocks verbatim from decrypted resource area
    other_blocks = b''.join(e['raw'] for e in entries[1:])
    new_res_plain = new_tone_block + other_blocks
    print('old res len', hex(layout.resource_length), 'new res len', hex(len(new_res_plain)))

    # assemble output image from stock, replacing resource region
    new_end = layout.resource_start + len(new_res_plain)
    if new_end > len(stock):
        raise SystemExit('new resource area too large')
    out = bytearray(stock)
    out[layout.cipher_start:layout.resource_start] = scratch[layout.cipher_start:layout.resource_start]
    out[layout.resource_start:new_end] = new_res_plain
    jl_sfc_cipher(out, layout.cipher_start, new_end - layout.cipher_start, layout.app_base, layout.chipkey)
    Path(args.out).write_bytes(out)

    # report changed bytes and sectors
    diffs = [i for i,(a,b) in enumerate(zip(stock,out)) if a!=b]
    if not diffs:
        print('warning: output identical to stock')
    else:
        secs = sorted({i//4096 for i in diffs})
        print('changed bytes', len(diffs), 'range', hex(min(diffs)), '..', hex(max(diffs)))
        print('changed 4K sectors', len(secs), [hex(s*4096) for s in secs])
    print('sha256 stock  ', hashlib.sha256(stock).hexdigest())
    print('sha256 output ', hashlib.sha256(out).hexdigest())

if __name__ == '__main__':
    main()
