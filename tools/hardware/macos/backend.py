from functools import partial
import os

from ..backend import Backend


def prepare_backup(fd):
    if os.geteuid() == 0 and os.getenv("SUDO_UID"):
        os.fchown(fd, int(os.environ["SUDO_UID"]), -1)


def publish_backup(temp, output):
    os.link(temp, output)


def prepare_interface(device, number, detach):
    if detach and device.is_kernel_driver_active(number):
        device.detach_kernel_driver(number)
        return True
    return False


def capture_device(path):
    from .experimental.usb import open_native
    return open_native(path)


def create():
    from ..transports import libusb
    return Backend(
        libusb.find_paths,
        partial(libusb.open_device, prepare_interface=prepare_interface),
        libusb.request_uboot,
        normal_paths=libusb.normal_paths,
        check_ready=libusb.ready,
        capture_device=capture_device,
        # macOS may return LIBUSB_ERROR_IO as the loader reboots.
        # The caller checks for normal-mode USB after releasing the interface.
        reset_disconnect_codes=(-1, -4, -7, -9),
        sound_flash=True,
        detach_for_maintenance=True,
        keepalive=True,
    )
