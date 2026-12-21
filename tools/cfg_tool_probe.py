#!/usr/bin/env python3
"""Probe a JieLi JL701N device's cfg_tool channel over USB CDC (COM/ttyACM).

Sends ONLINE_SUB_OP_QUERY_BASIC_INFO (0x00000400) using the new (visual)
cfg_tool framing reverse-engineered from SDK apps/common/config/new_cfg_tool.c:

    TX/RX frame: 5A AA A5 | CRC16 LE | L | T | SQ | payload...
    CRC16 = CRC-16/CCITT, poly 0x1021, non-reflected, init 0x0000 or 0xFFFF
    (device logs "CRC16 check error" and ignores a wrong one, so we try both)

QUERY_BASIC_INFO reply payload (S_QUERY_BASIC_INFO):
    protocolVer u16 | progCrc[32] | sdkName[32] | pid[16] | vid[16]
    | max_buffer_size u16 | support_node_merge u8 | comm_type u8

Read-only: no flash write, no mode change, no upgrade op.
"""
import argparse
import struct
import sys
import time


def crc16(data: bytes, init: int = 0x0000) -> int:
    crc = init
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def frame(payload: bytes, t: int, sq: int, crc_init: int) -> bytes:
    body = bytes([2 + len(payload), t, sq]) + payload  # L, T, SQ
    c = crc16(body, crc_init)
    return bytes([0x5A, 0xAA, 0xA5, c & 0xFF, (c >> 8) & 0xFF]) + body


def parse_reply(buf: bytes):
    """Validate one 5A AA A5 reply frame and return (id, sq, payload)."""
    if len(buf) < 8 or buf[0:3] != b"\x5A\xAA\xA5":
        return None
    c_recv = buf[3] | (buf[4] << 8)
    for init in (0x0000, 0xFFFF):
        if crc16(buf[5:], init) == c_recv:
            break
    else:
        return None
    l = buf[5]
    t, sq = buf[6], buf[7]
    payload = buf[8:8 + max(l - 2, 0)]
    return t, sq, payload


def decode_basic_info(p: bytes) -> dict:
    if len(p) < 2 + 32 + 32 + 16 + 16 + 2 + 2:  # 102
        return None
    o = 0
    ver = struct.unpack_from("<H", p, o)[0]; o += 2
    prog_crc = p[o:o + 32].split(b"\0")[0].decode(errors="replace"); o += 32
    sdk = p[o:o + 32].split(b"\0")[0].decode(errors="replace"); o += 32
    pid = p[o:o + 16].split(b"\0")[0].decode(errors="replace"); o += 16
    vid = p[o:o + 16].split(b"\0")[0].decode(errors="replace"); o += 16
    max_buf = struct.unpack_from("<H", p, o)[0]; o += 2
    node_merge = p[o]; o += 1
    comm = p[o]
    comm_name = {1: "C340", 2: "USB", 3: "Bluetooth SPP", 4: "mass storage"}.get(comm, hex(comm))
    return {"protocolVer": ver, "progCrc": prog_crc, "sdk": sdk, "pid": pid,
            "vid": vid, "max_buffer_size": max_buf,
            "support_node_merge": node_merge, "comm_type": comm_name}


def open_port(path: str):
    try:
        import serial  # pyserial
        s = serial.Serial(path, 115200, timeout=0.4)
        return lambda: s.read(4096), lambda b: s.write(b)
    except ImportError:
        import os
        fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        import termios, tty
        tty.setraw(fd)
        return (lambda: os.read(fd, 4096),
                lambda b: os.write(fd, b))


def drain(rx, seconds=0.6):
    end = time.time() + seconds
    buf = b""
    while time.time() < end:
        try:
            chunk = rx()
        except BlockingIOError:
            chunk = b""
        if chunk:
            buf += chunk
            end = time.time() + 0.3
    return buf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port", help="COM3 (Windows/WSL usbipd) or /dev/ttyACM0 (Linux)")
    args = ap.parse_args()

    rx, tx = open_port(args.port)
    drain(rx, 0.5)  # clear any boot log spam

    cmd = struct.pack("<I", 0x00000400)  # ONLINE_SUB_OP_QUERY_BASIC_INFO
    seen = set()
    for crc_init in (0x0000, 0xFFFF):
        for t in (0x21, 0x00, 0x01, 0x12):
            tx(frame(cmd, t, 0x01, crc_init))
            buf = drain(rx, 0.8)
            for i in range(len(buf)):
                r = parse_reply(buf[i:])
                if r and r[:2] not in seen:
                    seen.add(r[:2])
                    t_id, sq, payload = r
                    print(f"[reply] id=0x{t_id:02x} sq=0x{sq:02x} len={len(payload)}")
                    info = decode_basic_info(payload)
                    if info:
                        for k, v in info.items():
                            print(f"  {k:20s} {v}")
                        print("cfg_tool channel: LIVE — JLStudio / online tuning should work on this port")
                        return 0
                    print(f"  raw: {payload[:64].hex()}")
    if not seen:
        print("no valid reply — channel may be gated, wrong port, or device busy")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
