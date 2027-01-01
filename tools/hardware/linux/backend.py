from functools import partial
import os

from ..backend import Backend


def publish_backup(temp, output):
    os.link(temp, output)


def prepare_interface(device, number, detach):
    if device.is_kernel_driver_active(number):
        raise RuntimeError("Linux kernel owns the UBOOT interface. No driver was detached.")
    return False


def create():
    from ..transports import libusb
    return Backend(
        libusb.find_paths,
        partial(libusb.open_device, prepare_interface=prepare_interface),
        libusb.request_uboot,
        normal_paths=libusb.normal_paths,
        check_ready=libusb.ready,
        reset_disconnect_codes=(-4, -7, -9),
    )
