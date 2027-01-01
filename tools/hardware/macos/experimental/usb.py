"""Native macOS pipes for the existing USB bulk SCSI transport."""
from contextlib import contextmanager
import ctypes as c
from pathlib import Path

from ...transports.libusb import BulkScsi, UBOOT, unique, path


class Pipe:
    def __init__(self, lib):
        self.transfer = lib.br_transfer

    def read(self, size, timeout):
        buf = c.create_string_buffer(size)
        n = self.transfer(1, buf, size, timeout)
        if n < 0:
            raise RuntimeError('Native USB read failed')
        return buf.raw[:n]

    def write(self, data, timeout):
        return self.transfer(0, bytes(data), len(data), timeout)


@contextmanager
def open_native(expected):
    device = unique(UBOOT)
    if path(device) != expected:
        raise RuntimeError('UBOOT changed before capture')
    cfg = device[0]
    interface, = [i for i in cfg if i.bInterfaceClass == 8 and
                  i.bInterfaceProtocol == 80 and not i.bAlternateSetting]
    incoming, = [e.bEndpointAddress for e in interface if e.bEndpointAddress & 128 and e.bmAttributes & 3 == 2]
    outgoing, = [e.bEndpointAddress for e in interface if not e.bEndpointAddress & 128 and e.bmAttributes & 3 == 2]
    lib = c.CDLL(str(Path(__file__).with_suffix('.dylib')))
    lib.br_transfer.argtypes = [c.c_int, c.c_void_p, c.c_int, c.c_int]
    lib.br_close.restype = None
    try:
        if lib.br_open(cfg.bConfigurationValue, interface.bInterfaceNumber, incoming, outgoing):
            raise RuntimeError('Native USB capture failed')
        pipe = Pipe(lib)
        yield BulkScsi(pipe, pipe)
    finally:
        lib.br_close()
