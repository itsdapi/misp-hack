#!/usr/bin/env python3
"""JieLi visual cfg_tool client over USB CDC - probe / file read / live EQ.

Framing (visualization branch, CFG_TOOL_VER_VISUAL=2, matches the Xiaomi
Sound Party firmware's [APP_CFG_TOOL] strings):

    TX/RX:  5A AA A5 | CRC16 LE | L u16 LE | T | SQ | payload...
            CRC16 = poly 0x1021, init 0x0000, over [L..end]
            L = 2 + len(payload)   (covers T, SQ, payload)
            T = 0x21 (VISUAL_CFG_TOOL_CHANNEL_STYLE / EFF_CONFIG_ID)
            SQ = sequence byte (echoed back)

Channels dispatched by T byte 0x21 (all of them, no break):
    new_cfg_tool   (file/flash/system ops, cmd u32 at payload[4])
    effects_adj    (live node params, EFF_ADJ_CMD 0x500)

Read-only ops: QUERY_BASIC_INFO 0x400, QUERY_FILE_SIZE 0x0B,
QUERY_FILE_CONTENT 0x0C, READ_ADDR_RANGE 0x27.
Live EQ update: EFF_ADJ_CMD 0x500, uuid 0x737B (NODE_UUID_EQ),
type EQ_SEG_CMD 0x7 - RAM-only, reverts on reboot. No flash access.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import time

H = b"\x5A\xAA\xA5"
CH = 0x21  # channel id for both new_cfg_tool and effects_adj
HEXDUMP = False
SPEAKER_USB_ID = (0x3654, 0x4655)

OP_QUERY_BASIC_INFO = 0x00000400
OP_QUERY_FILE_SIZE = 0x0000000B
OP_QUERY_FILE_CONTENT = 0x0000000C
OP_READ_ADDR_RANGE = 0x00000027
# live tuning (effects_adj channel)
EFF_ADJ_CMD = 0x500
EQ_SEG_CMD = 0x7
NODE_UUID_EQ = 0x737B

COMM_NAMES = {1: "C340", 2: "USB", 3: "Bluetooth SPP", 4: "mass storage"}


def crc16(data: bytes, init: int = 0x0000) -> int:
    crc = init
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def frame(payload: bytes, ch: int = CH, sq: int = 0x01) -> bytes:
    body = struct.pack("<H", 2 + len(payload)) + bytes([ch, sq]) + payload
    c = crc16(body)
    return H + bytes([c & 0xFF, (c >> 8) & 0xFF]) + body


def cmd_payload(op: int, args: bytes = b"") -> bytes:
    return struct.pack("<I", op) + args


def parse_reply(buf: bytes):
    """Return list of (id, sq, payload) replies found in buf."""
    out = []
    i = 0
    while i <= len(buf) - 9:
        j = buf.find(H, i)
        if j < 0 or j > len(buf) - 9:
            break
        l = struct.unpack_from("<H", buf, j + 5)[0]
        end = j + 7 + l
        if end > len(buf):
            i = j + 1
            continue
        body = buf[j + 5:end]
        c_recv = struct.unpack_from("<H", buf, j + 3)[0]
        if crc16(body) == c_recv:
            ch, sq = body[2], body[3]
            payload = body[4:]
            out.append((ch, sq, payload))
            i = end
        else:
            i = j + 1
    return out


def decode_basic_info(p: bytes):
    if len(p) < 102:
        return None
    o = 0
    ver = struct.unpack_from("<H", p, o)[0]; o += 2
    prog_crc = p[o:o + 32].split(b"\0")[0].decode(errors="replace"); o += 32
    sdk = p[o:o + 32].split(b"\0")[0].decode(errors="replace"); o += 32
    pid = p[o:o + 16].split(b"\0")[0].decode(errors="replace"); o += 16
    vid = p[o:o + 16].split(b"\0")[0].decode(errors="replace"); o += 16
    max_buf = struct.unpack_from("<H", p, o)[0]; o += 2
    return {"protocolVer": ver, "progCrc": prog_crc, "sdkName": sdk, "pid": pid,
            "vid": vid, "max_buffer_size": max_buf,
            "support_node_merge": p[o], "comm_type": COMM_NAMES.get(p[o + 1], hex(p[o + 1]))}


def open_port(path: str, *, read_available: bool = False):
    try:
        import serial
        s = serial.Serial(path, 115200, timeout=0.03 if read_available else 0.3)
        if read_available:
            def read_chunk(n=4096):
                # Wait for one byte at most, never for a short ACK to fill n.
                return s.read(min(n, s.in_waiting or 1))

            return read_chunk, s.write, s.close
        return s.read, s.write, s.close
    except ImportError:
        if sys.platform == "win32":
            sys.exit("Windows serial access requires pyserial. Install it with: python -m pip install pyserial")
        import os
        import termios
        import tty
        fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty.setraw(fd)
        termios.tcflush(fd, termios.TCIOFLUSH)
        def rx(n=4096):
            try:
                return os.read(fd, n)
            except BlockingIOError:
                return b""
        return (rx,
                lambda b: os.write(fd, b),
                lambda: os.close(fd))


def find_speaker_ports() -> list[str]:
    """Return present serial ports for the speaker in normal USB mode."""
    try:
        from serial.tools import list_ports
    except ImportError:
        sys.exit("USB serial discovery requires pyserial. Install it with: python -m pip install pyserial")
    return sorted({
        port.device for port in list_ports.comports()
        if (port.vid, port.pid) == SPEAKER_USB_ID
    })


def wait_for_normal_mode(timeout: float = 12.0) -> bool:
    """Wait until the ordinary USB serial speaker interface reappears."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            if find_speaker_ports():
                return True
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


class Cdc:
    def __init__(self, port: str):
        self.rx, self.tx, self.close = open_port(port)
        self.max_buf = 1024

    def drain(self, seconds=0.5):
        end = time.time() + seconds
        buf = b""
        while time.time() < end:
            chunk = self.rx(4096)
            if chunk:
                buf += chunk
                end = time.time() + 0.3
        return buf

    def transact(self, payload: bytes, sq=0x01, wait=0.8):
        f = frame(payload, sq=sq)
        if HEXDUMP:
            print(f"[tx] {f.hex(' ')}", flush=True)
        self.tx(f)
        raw = self.drain(wait)
        if HEXDUMP:
            print(f"[rx] {raw.hex(' ') if raw else '(no data)'}", flush=True)
        return parse_reply(raw)

    def send_sq(self, payload: bytes, sq: int = 0x01):
        f = frame(payload, sq=sq)
        if HEXDUMP:
            print(f"[tx] {f.hex(' ')}", flush=True)
        self.tx(f)


def probe(port: str):
    c = Cdc(port)
    try:
        c.drain(0.5)
        replies = c.transact(cmd_payload(OP_QUERY_BASIC_INFO))
    finally:
        c.close()
    if not replies:
        print("no valid reply - device silent on this port")
        return 1
    for ch, sq, p in replies:
        info = decode_basic_info(p)
        if info:
            print(json.dumps(info, indent=2))
            c.max_buf = min(info["max_buffer_size"], 4096) or 1024
            print("cfg_tool channel: LIVE")
            return 0
        print(f"[reply id=0x{ch:02x} sq=0x{sq:02x}] {p[:96].hex()}")
    print("no basic-info reply")
    return 1


def dump_file(port: str, file_id: int, out: str):
    c = Cdc(port)
    c.drain(0.5)
    r = c.transact(cmd_payload(OP_QUERY_BASIC_INFO))
    if not r:
        print("device not answering (run 'probe' first)")
        return 1
    for _ch, _sq, p in r:
        info = decode_basic_info(p)
        if info:
            c.max_buf = min(info["max_buffer_size"], 4096) or 1024
            break

    r = c.transact(cmd_payload(OP_QUERY_FILE_SIZE, struct.pack("<I", file_id)))
    size = None
    for _ch, _sq, p in r:
        if len(p) >= 4:
            size = struct.unpack_from("<I", p)[0]
    if size is None:
        print("file_id not accepted (reply empty)")
        return 1
    print(f"file {file_id}: {size} bytes")

    data = b""
    off = 0
    while off < size:
        chunk = min(1024, size - off)
        r = c.transact(cmd_payload(
            OP_QUERY_FILE_CONTENT,
            struct.pack("<III", file_id, off, chunk)), wait=1.0)
        got = b""
        for _ch, _sq, p in r:
            if len(p) == chunk:
                got = p
                break
        if not got:
            print(f"read failed at offset {off}")
            return 1
        data += got
        off += chunk
        print(f"  {off}/{size}", end="\r")
    with open(out, "wb") as f:
        f.write(data)
    import hashlib
    print(f"\nsaved {out} ({len(data)} B) sha256 {hashlib.sha256(data).hexdigest()}")
    return 0


def eq_set(port: str, node_name: str, band_index: int, freq: int,
           gain: float, q: float, iir_type: int = 2):
    """Live single-band EQ update (RAM only; reverts on reboot)."""
    c = Cdc(port)
    c.drain(0.5)
    eff = (
        struct.pack("<I", EFF_ADJ_CMD)
        + struct.pack("<HH", NODE_UUID_EQ, 0)          # uuid, reserve
        + node_name.encode().ljust(16, b"\0")[:16]     # node name
        + struct.pack("<I", EQ_SEG_CMD)                # eq_adj.type
        + struct.pack("<HHi ff".replace(" ", ""),      # eq_seg_info: 16 B
                      band_index & 0xFFFF, iir_type & 0xFFFF,
                      freq, gain, q)
    )
    replies = c.transact(eff)
    for ch, sq, p in replies:
        tag = p[:24].decode(errors="replace").strip("\0 ")
        print(f"[reply id=0x{ch:02x} sq=0x{sq:02x}] {tag!r} ({p[:24].hex()})")
        if tag in ("OK", "OK\x00"):
            print(f"applied: {node_name} band {band_index} -> {freq} Hz {gain:+g} dB Q{q}")
            return 0
        if tag.startswith("ER"):
            print(f"device rejected: {tag}")
            return 1
    print("no reply (device may not have this node online, or channel gated)")
    return 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ports", help="list normal-mode Xiaomi Sound Party serial ports")
    p = sub.add_parser("probe")
    p.add_argument("port", nargs="?", default="auto", help="serial port or 'auto' (default)")
    p.add_argument("--hexdump", action="store_true")
    p = sub.add_parser("file"); p.add_argument("port"); p.add_argument("file_id", type=int)
    p.add_argument("out"); p.add_argument("--hexdump", action="store_true")
    p = sub.add_parser("eq"); p.add_argument("port"); p.add_argument("node_name")
    p.add_argument("band_index", type=int); p.add_argument("freq", type=int)
    p.add_argument("gain_db", type=float); p.add_argument("q", type=float)
    p.add_argument("iir_type", type=int, nargs="?", default=2)
    p.add_argument("--hexdump", action="store_true")
    args = ap.parse_args()
    if args.cmd == "ports":
        for port in find_speaker_ports():
            print(port)
        return 0
    if args.port == "auto":
        ports = find_speaker_ports()
        if not ports:
            ap.error("no speaker serial port found (USB 3654:4655). Connect and power on the speaker in normal mode.")
        if len(ports) > 1:
            ap.error(f"multiple speaker serial ports found: {', '.join(ports)}. Specify a port explicitly.")
        args.port = ports[0]
    global HEXDUMP
    HEXDUMP = bool(args.hexdump)
    if args.cmd == "probe":
        return probe(args.port)
    if args.cmd == "file":
        return dump_file(args.port, args.file_id, args.out)
    if args.cmd == "eq":
        return eq_set(args.port, args.node_name, args.band_index, args.freq,
                      args.gain_db, args.q, args.iir_type)


if __name__ == "__main__":
    sys.exit(main())
