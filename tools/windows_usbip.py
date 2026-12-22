"""Use the local usbipd-win service to send the Sound Party UBOOT request."""
from __future__ import annotations

import socket
import struct

VENDOR_ID = 0x3654
PRODUCT_ID = 0x4655
UBOOT_CONTROL_REQUEST = (0x83, 0x00, 0xFC, 0xFE, 0)
SERVER = ("127.0.0.1", 3240)
VERSION = 0x0111
OP_DEVLIST = 5
OP_IMPORT = 3
REQUEST = 0x8000
CMD_SUBMIT = 1
RET_SUBMIT = 3
HEADER = struct.Struct("!HHI")
USB_DEVICE = struct.Struct("!256s32sIIIHHH6B")
USBIP_TIMEOUT = 5


def read_exact(stream, length):
    data = stream.read(length)
    if len(data) != length:
        raise EOFError("USB/IP connection closed")
    return data


def check_reply(stream, operation):
    version, reply, status = HEADER.unpack(read_exact(stream, HEADER.size))
    if (version, reply, status) != (VERSION, operation, 0):
        raise RuntimeError(f"USB/IP reply {reply:#x}, version {version:#x}, status {status}")


def find_shared_speaker():
    """Return the bus ID of the sole normal-mode speaker exported locally."""
    with socket.create_connection(SERVER, timeout=USBIP_TIMEOUT) as sock, sock.makefile("rb") as stream:
        sock.sendall(HEADER.pack(VERSION, REQUEST | OP_DEVLIST, 0))
        check_reply(stream, OP_DEVLIST)
        count, = struct.unpack("!I", read_exact(stream, 4))
        matches = []
        for _ in range(count):
            _, busid, _, _, _, vid, pid, *attrs = USB_DEVICE.unpack(read_exact(stream, USB_DEVICE.size))
            read_exact(stream, 4 * attrs[-1])
            if (vid, pid) == (VENDOR_ID, PRODUCT_ID):
                matches.append(busid)
    if len(matches) != 1:
        raise RuntimeError(f"Expected one shared normal-mode Sound Party (3654:4655), found {len(matches)}")
    return matches[0]


def control(sock, stream, device_id, seq, request_type, request, value, index, length=0):
    setup = struct.pack("<BBHHH", request_type, request, value, index, length)
    direction = int(bool(length and request_type & 0x80))
    header = struct.pack("!10I8s", CMD_SUBMIT, seq, device_id, direction, 0,
                         0, length, 0, 0xffffffff, 0, setup)
    sock.sendall(header)
    reply = read_exact(stream, 48)
    opcode, reply_seq, _, _, _, status, size = struct.unpack_from("!5IiI", reply)
    if (opcode, reply_seq) != (RET_SUBMIT, seq) or size > length:
        raise RuntimeError("Unexpected USB/IP control reply")
    return status, read_exact(stream, size) if direction else b""


def request_uboot():
    """Switch a shared speaker; the caller confirms UBOOT by re-enumeration."""
    busid = find_shared_speaker()
    with socket.create_connection(SERVER, timeout=USBIP_TIMEOUT) as sock, sock.makefile("rb") as stream:
        sock.sendall(HEADER.pack(VERSION, REQUEST | OP_IMPORT, 0) + busid)
        check_reply(stream, OP_IMPORT)
        _, imported, bus, dev, _, vid, pid, *_ = USB_DEVICE.unpack(read_exact(stream, USB_DEVICE.size))
        if (imported, vid, pid) != (busid, VENDOR_ID, PRODUCT_ID):
            raise RuntimeError("USB/IP imported a different device")

        device_id = (bus << 16) | dev
        status, descriptor = control(sock, stream, device_id, 1, 0x80, 6, 0x0200, 0, 9)
        if status or len(descriptor) != 9 or descriptor[1] != 2:
            raise RuntimeError(f"Could not read USB configuration descriptor (status {status})")
        status, _ = control(sock, stream, device_id, 2, 0, 9, descriptor[5], 0)
        if status:
            raise RuntimeError(f"Could not select USB configuration (status {status})")

        # The MDZ-39-DB reference tool checks the read-only reply before requesting reboot.
        request_type, request, value, index, _ = UBOOT_CONTROL_REQUEST
        status, response = control(sock, stream, device_id, 3, request_type, request, value, index, 8)
        if status or response != b'\xff' * 8:
            raise RuntimeError(f"UBOOT readiness check failed (status {status}, response {response.hex()})")
        print("UBOOT readiness check passed", flush=True)

        try:
            status, _ = control(sock, stream, device_id, 4, *UBOOT_CONTROL_REQUEST)
        except (EOFError, TimeoutError, ConnectionResetError):
            return "USB/IP disconnected during mode switch"
        return f"USB/IP mode switch transfer status: {status}"
