"""Open a Windows storage interface for the JieLi loader's SCSI commands."""

import ctypes
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR

from scsiio.common import SCSIDevBase, SCSIException
from scsiio.win32port import SCSI_PASS_THROUGH_DIRECT


GENERIC_READ_WRITE = 0xc0000000
FILE_SHARE_READ_WRITE = 3
OPEN_EXISTING = 3
IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4d014
INVALID_HANDLE_VALUE = HANDLE(-1).value

kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
kernel32.CreateFileW.argtypes = [LPCWSTR, DWORD, DWORD, ctypes.c_void_p, DWORD, DWORD, HANDLE]
kernel32.CreateFileW.restype = HANDLE
kernel32.CloseHandle.argtypes = [HANDLE]
kernel32.CloseHandle.restype = BOOL
kernel32.DeviceIoControl.argtypes = [HANDLE, DWORD, ctypes.c_void_p, DWORD, ctypes.c_void_p,
                                    DWORD, ctypes.POINTER(DWORD), ctypes.c_void_p]
kernel32.DeviceIoControl.restype = BOOL


class WindowsSCSI(SCSIDevBase):
    def open(self, path):
        handle = kernel32.CreateFileW(path, GENERIC_READ_WRITE, FILE_SHARE_READ_WRITE,
                                      None, OPEN_EXISTING, 0, None)
        if handle == INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        self.handle = handle
        self.is_open = True
        self.residue = 0

    def close(self):
        if self.is_open:
            kernel32.CloseHandle(self.handle)
            self.is_open = False

    def execute(self, cdb, data_out, data_in):
        request = SCSI_PASS_THROUGH_DIRECT()
        if not cdb or len(cdb) > len(request.cdb) or (data_out and data_in):
            raise ValueError('Unsupported SCSI pass-through request')

        request.len = ctypes.sizeof(request)
        request.target_id = 1
        request.timeout = 5
        request.cdb_len = len(cdb)
        request.cdb[:len(cdb)] = cdb
        if data_out:
            size = len(data_out)
            buffer = ctypes.create_string_buffer(data_out, size)
            request.dir = 0  # SCSI_IOCTL_DATA_OUT
        elif data_in:
            size = len(data_in)
            buffer = ctypes.create_string_buffer(size)
            request.dir = 1  # SCSI_IOCTL_DATA_IN
        else:
            size = 0
            buffer = None
            request.dir = 2  # SCSI_IOCTL_DATA_UNSPECIFIED

        if buffer is not None:
            request.data_len = size
            request.data_ptr = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
        returned = DWORD()
        if not kernel32.DeviceIoControl(self.handle, IOCTL_SCSI_PASS_THROUGH_DIRECT,
                                        ctypes.byref(request), request.len,
                                        ctypes.byref(request), request.len, ctypes.byref(returned), None):
            error = ctypes.WinError(ctypes.get_last_error())
            failure = SCSIException(f'Transfer failed: {error}')
            failure.winerror = error.winerror
            raise failure from error
        if request.status or request.data_len > size:
            raise SCSIException(f'Invalid SCSI result: status {request.status:#x}, length {request.data_len}')
        if data_in:
            data_in[:request.data_len] = buffer.raw[:request.data_len]
        self.residue = size - request.data_len
        return self.residue
