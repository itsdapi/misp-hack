"""PyUSB transport for BR28 USB mass storage (Bulk-Only Transport)."""
from contextlib import contextmanager
import struct
import sys

import usb.core
import usb.util
from ..identity import UBOOT_ID as UBOOT, VENDOR_ID, PRODUCT_ID, UBOOT_CONTROL_REQUEST

NORMAL = VENDOR_ID, PRODUCT_ID
TIMEOUT = 5000


def devices(ids):
    return list(usb.core.find(find_all=True, idVendor=ids[0], idProduct=ids[1]))


def path(device):
    return f'usb:{device.bus}:{device.address}'


def normal_paths():
    return [path(d) for d in devices(NORMAL)]


def ready():
    device = unique(NORMAL)
    try:
        check_ready(device)
    finally:
        usb.util.dispose_resources(device)


def find_paths():
    return [path(d) for d in devices(UBOOT)]


def unique(ids):
    found = devices(ids)
    if len(found) != 1:
        raise RuntimeError(f'Expected one {ids[0]:04x}:{ids[1]:04x} device, found {len(found)}')
    return found[0]


def check_ready(device):
    reply = device.ctrl_transfer(*UBOOT_CONTROL_REQUEST[:4], 8, timeout=TIMEOUT)
    if bytes(reply) != b'\xff' * 8:
        raise RuntimeError(f'Unexpected readiness response: {bytes(reply).hex()}')


def request_uboot():
    device = unique(NORMAL)
    try:
        check_ready(device)
        try:
            device.ctrl_transfer(*UBOOT_CONTROL_REQUEST, timeout=TIMEOUT)
        except usb.core.USBError as exc:
            # A reboot may interrupt the transfer. The caller requires re-enumeration.
            # macOS can report LIBUSB_ERROR_IO when the speaker drops off
            # the bus during the switch. Only enumeration confirms success.
            if sys.platform == 'darwin' and exc.backend_error_code == -1:
                return f'USB switch interrupted ({exc}). Waiting for UBOOT enumeration'
            if exc.backend_error_code not in (-4, -7, -9):
                raise
        return 'Waiting for UBOOT enumeration'
    finally:
        usb.util.dispose_resources(device)


class BulkScsi:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.tag = 0
        self.residue = 0

    def send(self, payload):
        if self.writer.write(payload, timeout=TIMEOUT) != len(payload):
            raise RuntimeError('Short USB bulk write')

    def execute(self, cdb, data_out, data_in):
        if not 1 <= len(cdb) <= 16 or (data_out and data_in):
            raise ValueError('Invalid bulk SCSI request')
        size = len(data_in or data_out or b'')
        self.tag = (self.tag + 1) & 0xffffffff
        self.send(struct.pack('<4sIIBBB16s', b'USBC', self.tag, size,
                              0x80 if data_in else 0, 0, len(cdb), cdb))
        if data_out:
            self.send(data_out)
        payload = self.reader.read(size, timeout=TIMEOUT) if data_in else None
        status = self.reader.read(13, timeout=TIMEOUT)
        if len(status) != 13:
            raise RuntimeError('Short USB command status')
        signature, tag, residue, result = struct.unpack('<4sIIB', status)
        if signature != b'USBS' or tag != self.tag or residue or result:
            raise RuntimeError(f'Invalid USB command status: {bytes(status).hex()}')
        if data_in:
            if len(payload) != size:
                raise RuntimeError('Short USB bulk read')
            data_in[:] = payload
        return 0


@contextmanager
def open_device(expected, *, prepare_interface, detach=False):
    device = unique(UBOOT)
    detached = False
    try:
        if path(device) != expected:
            raise RuntimeError('UBOOT device changed during discovery')
        interfaces = [i for i in device.get_active_configuration()
                      if i.bInterfaceClass == 8 and i.bInterfaceProtocol == 0x50
                      and i.bAlternateSetting == 0]
        if len(interfaces) != 1:
            raise RuntimeError('Expected one USB mass-storage bulk interface')
        interface = interfaces[0]
        endpoints = [e for e in interface if usb.util.endpoint_type(e.bmAttributes) == 2]
        incoming = [e for e in endpoints if e.bEndpointAddress & 0x80]
        outgoing = [e for e in endpoints if not e.bEndpointAddress & 0x80]
        if len(incoming) != 1 or len(outgoing) != 1:
            raise RuntimeError('Expected one pair of bulk endpoints')
        number = interface.bInterfaceNumber
        detached = prepare_interface(device, number, detach)
        # A successful detach alone does not demonstrate exclusive access.
        usb.util.claim_interface(device, number)
        yield BulkScsi(incoming[0], outgoing[0])
    finally:
        try:
            if detached:
                try:
                    usb.util.release_interface(device, number)
                    device.attach_kernel_driver(number)
                except usb.core.USBError as exc:
                    if exc.backend_error_code != -4:
                        print(f'USB release warning: {exc}', file=sys.stderr)
        finally:
            usb.util.dispose_resources(device)
