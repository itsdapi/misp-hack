"""Find present Windows disk interfaces for the Xiaomi Sound Party bootloader."""

import ctypes
from ctypes.wintypes import DWORD, LPCWSTR, LPWSTR
from uuid import UUID


CR_BUFFER_SMALL = 0x1A
CR_NO_SUCH_DEVNODE = 0x0D
CM_GETIDLIST_FILTER_ENUMERATOR = 0x01
CM_GETIDLIST_FILTER_PRESENT = 0x100
CM_GET_DEVICE_INTERFACE_LIST_PRESENT = 0
BOOT_USB_ID = 'USB\\VID_4C4A&PID_3442'
BOOT_DISK_ID = 'USBSTOR\\DISK&VEN_BR28&PROD_UBOOT1.00&REV_1.00'


class GUID(ctypes.Structure):
    _fields_ = [('data1', DWORD), ('data2', ctypes.c_ushort),
                ('data3', ctypes.c_ushort), ('data4', ctypes.c_ubyte * 8)]


DISK_INTERFACE = GUID.from_buffer_copy(UUID('53f56307-b6bf-11d0-94f2-00a0c91efb8b').bytes_le)

cfgmgr = ctypes.WinDLL('cfgmgr32')
PDWORD = ctypes.POINTER(DWORD)
PGUID = ctypes.POINTER(GUID)

cfgmgr.CM_Get_Device_ID_List_SizeW.argtypes = [PDWORD, LPCWSTR, DWORD]
cfgmgr.CM_Get_Device_ID_ListW.argtypes = [LPCWSTR, LPWSTR, DWORD, DWORD]
cfgmgr.CM_Get_Device_Interface_List_SizeW.argtypes = [PDWORD, PGUID, LPCWSTR, DWORD]
cfgmgr.CM_Get_Device_Interface_ListW.argtypes = [PGUID, LPCWSTR, LPWSTR, DWORD, DWORD]
cfgmgr.CM_Locate_DevNodeW.argtypes = [PDWORD, LPCWSTR, DWORD]
cfgmgr.CM_Get_Parent.argtypes = [PDWORD, DWORD, DWORD]
cfgmgr.CM_Get_Device_IDW.argtypes = [DWORD, LPWSTR, DWORD, DWORD]


def check(result, operation):
    if result:
        raise OSError(f'{operation} failed with CONFIGRET {result:#x}')


def present_usb_storage_ids():
    flags = CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
    size = DWORD()
    for _ in range(3):
        check(cfgmgr.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), 'USBSTOR', flags),
              'CM_Get_Device_ID_List_SizeW')
        buffer = ctypes.create_unicode_buffer(size.value)
        result = cfgmgr.CM_Get_Device_ID_ListW('USBSTOR', buffer, len(buffer), flags)
        if result != CR_BUFFER_SMALL:
            check(result, 'CM_Get_Device_ID_ListW')
            return [instance for instance in buffer[:].split('\0') if instance]
    raise OSError('USB storage devices changed during enumeration')


def parent_id(instance):
    node = DWORD()
    result = cfgmgr.CM_Locate_DevNodeW(ctypes.byref(node), instance, 0)
    if result == CR_NO_SUCH_DEVNODE:
        return ''
    check(result, 'CM_Locate_DevNodeW')
    parent = DWORD()
    result = cfgmgr.CM_Get_Parent(ctypes.byref(parent), node, 0)
    if result == CR_NO_SUCH_DEVNODE:
        return ''
    check(result, 'CM_Get_Parent')
    buffer = ctypes.create_unicode_buffer(200)  # MAX_DEVICE_ID_LEN
    check(cfgmgr.CM_Get_Device_IDW(parent, buffer, len(buffer), 0), 'CM_Get_Device_IDW')
    return buffer.value


def disk_interfaces(instance):
    flags = CM_GET_DEVICE_INTERFACE_LIST_PRESENT
    guid = ctypes.byref(DISK_INTERFACE)
    size = DWORD()
    for _ in range(3):
        check(cfgmgr.CM_Get_Device_Interface_List_SizeW(ctypes.byref(size), guid, instance, flags),
              'CM_Get_Device_Interface_List_SizeW')
        buffer = ctypes.create_unicode_buffer(size.value)
        result = cfgmgr.CM_Get_Device_Interface_ListW(guid, instance, buffer, len(buffer), flags)
        if result != CR_BUFFER_SMALL:
            check(result, 'CM_Get_Device_Interface_ListW')
            return [path for path in buffer[:].split('\0') if path]
    raise OSError('Disk interfaces changed during enumeration')


def find_uboot_paths():
    paths = set()
    for instance in present_usb_storage_ids():
        if instance.upper().rsplit('\\', 1)[0] != BOOT_DISK_ID:
            continue
        if parent_id(instance).upper().rsplit('\\', 1)[0] == BOOT_USB_ID:
            paths.update(disk_interfaces(instance))
    return sorted(paths)
