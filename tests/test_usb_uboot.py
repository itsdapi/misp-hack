"""Offline tests. No physical USB access."""
import struct
import sys
import unittest
from unittest.mock import Mock, patch

from tools.hardware.transports import libusb as transport
from tools.hardware.backend import select_backend
from tools.hardware.core import UBOOT_TOOL, verify_inquiry, read_flash_image

sys.path.insert(0, str(UBOOT_TOOL))


def status(tag=1, residue=0, result=0):
    return struct.pack('<4sIIB', b'USBS', tag, residue, result)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.reader = Mock()
        self.writer = Mock()
        self.writer.write.side_effect = lambda data, timeout: len(data)
        self.device = transport.BulkScsi(self.reader, self.writer)

    def test_inquiry(self):
        reply = bytes(8) + b'BR28    UBOOT1.00       1.00'
        self.reader.read.side_effect = [reply, status()]
        verify_inquiry(self.device)
        packet = self.writer.write.call_args.args[0]
        self.assertEqual(struct.unpack('<4sIIBBB16s', packet),
                         (b'USBC', 1, 36, 128, 0, 6, b'\x12\0\0\0\x24' + bytes(11)))

    def test_output(self):
        self.reader.read.return_value = status()
        self.device.execute(bytes(16), b'abc', None)
        header, payload = self.writer.write.call_args_list
        self.assertEqual(header.args[0][8:15], bytes([3, 0, 0, 0, 0, 0, 16]))
        self.assertEqual(payload.args[0], b'abc')

    def test_bad_status_never_publishes_data(self):
        for i, reply in enumerate([b'', bytes(13), status(99), status(4, 1), status(5, 0, 1)], 1):
            with self.subTest(i=i):
                self.reader.read.side_effect = [b'A', reply]
                buf = bytearray(1)
                with self.assertRaises(RuntimeError):
                    self.device.execute(bytes(6), None, buf)
                self.assertEqual(buf, bytes(1))

    @patch('tools.hardware.transports.libusb.usb.util.dispose_resources')
    @patch('tools.hardware.transports.libusb.devices')
    def test_switch_guards(self, devices, dispose):
        d = Mock()
        devices.return_value = [d, d]
        with self.assertRaises(RuntimeError):
            transport.request_uboot()
        d.ctrl_transfer.assert_not_called()
        devices.return_value = [d]
        d.ctrl_transfer.return_value = bytes(8)
        with self.assertRaises(RuntimeError):
            transport.request_uboot()
        d.ctrl_transfer.assert_called_once_with(0x83, 0, 252, 254, 8, timeout=5000)
        dispose.assert_called_once_with(d)

    @patch('tools.hardware.transports.libusb.usb.util.dispose_resources')
    @patch('tools.hardware.transports.libusb.unique')
    def test_macos_switch_io_error_requires_enumeration(self, unique, dispose):
        from tools.hardware.core import wait_for_uboot

        device = unique.return_value
        error = transport.usb.core.USBError('Input/Output Error', -1, 5)
        with patch.object(sys, 'platform', 'darwin'):
            device.ctrl_transfer.side_effect = [b'\xff' * 8, error]
            self.assertIn('Waiting for UBOOT', transport.request_uboot())
            dispose.assert_called_once_with(device)
            with patch('tools.hardware.core.time.sleep'):
                self.assertEqual(wait_for_uboot(Mock(side_effect=[[], ['usb:1:4']]), 8), 'usb:1:4')
            with self.assertRaisesRegex(RuntimeError, 'Could not find'):
                wait_for_uboot(lambda: [], 0)
            with self.assertRaisesRegex(RuntimeError, 'Multiple'):
                wait_for_uboot(lambda: ['a', 'b'], 0)

    @patch('tools.hardware.transports.libusb.usb.util.dispose_resources')
    @patch('tools.hardware.transports.libusb.unique')
    def test_switch_propagates_other_errors(self, unique, dispose):
        io = transport.usb.core.USBError('I/O', -1, 5)
        denied = transport.usb.core.USBError('Access denied', -3, 13)
        ready = b'\xff' * 8
        for platform, replies in [('darwin', [io]), ('darwin', [ready, denied]),
                                  ('linux', [ready, io])]:
            with self.subTest(platform=platform, replies=replies), patch.object(sys, 'platform', platform):
                unique.return_value.ctrl_transfer.side_effect = replies
                with self.assertRaises(transport.usb.core.USBError):
                    transport.request_uboot()

    @patch('time.sleep')
    @patch('tools.uboot.dump_flash')
    @patch('tools.uboot.open_uboot_loader')
    @patch('tools.hardware.backend.select_backend')
    def test_macos_reset_io_error_still_checks_normal_mode(self, select, opened, dump, sleep):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools import uboot

        backend = select.return_value
        backend.reset_disconnect_codes = select_backend('darwin').reset_disconnect_codes
        self.assertNotIn(-1, select_backend('linux').reset_disconnect_codes)
        loader = Mock()
        loader.run_app.side_effect = transport.usb.core.USBError('I/O', -1, 5)
        opened.return_value.__enter__.return_value = (loader, 512)
        with TemporaryDirectory() as folder:
            args = ['dump', str(Path(folder) / 'backup.bin')]
            backend.find_paths.side_effect = [['usb:0:3'], []]
            backend.normal_paths.return_value = ['usb:0:4']
            self.assertEqual(uboot.main(args), 0)
            backend.normal_paths.assert_called_once()
            backend.find_paths.side_effect = [['usb:0:3']]
            backend.normal_paths.return_value = []
            with self.assertRaises(SystemExit) as failure:
                uboot.main(args)
            self.assertEqual(failure.exception.code, 1)
            self.assertEqual(backend.normal_paths.call_count, 51)

    def test_interface_ownership(self):
        device = Mock()
        device.is_kernel_driver_active.return_value = True
        linux = select_backend("linux")
        with self.assertRaises(ValueError):
            linux.opener(detach=True)
        with self.assertRaisesRegex(RuntimeError, "Linux kernel"):
            linux.open_device.keywords["prepare_interface"](device, 1, False)
        mac = select_backend("darwin")
        prepare = mac.open_device.keywords["prepare_interface"]
        self.assertFalse(prepare(device, 1, False))
        device.detach_kernel_driver.assert_not_called()
        self.assertTrue(prepare(device, 1, True))
        device.detach_kernel_driver.assert_called_once_with(1)

    def test_platforms(self):
        for platform in ('darwin', 'linux'):
            backend = select_backend(platform)
            self.assertFalse(backend.allow_flash)
            self.assertEqual(backend.sound_flash, platform == "darwin")
            self.assertEqual(backend.detach_for_maintenance, platform == "darwin")
            self.assertEqual(backend.keepalive, platform == "darwin")
            self.assertIs(backend.open_device.func, transport.open_device)

    @patch('tools.hardware.core.FLASH_SIZE', 4)
    def test_double_read(self):
        loader = Mock()
        loader.dev.residue = 0
        loader.flash_read.side_effect = [b'abcd', b'abce']
        with self.assertRaises(RuntimeError):
            read_flash_image(loader, 4)
