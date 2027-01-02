import struct
import unittest
from unittest.mock import Mock, call, patch

from tools.hardware import session
from tools.hardware.windows import cdc


class WindowsCdcTests(unittest.TestCase):
    def setUp(self):
        self.ports = self.enterContext(patch.object(cdc.cfg, 'find_speaker_ports', return_value=['COM4']))
        self.read, self.write, self.close = Mock(), Mock(side_effect=len), Mock()
        self.open = self.enterContext(patch.object(
            cdc.cfg, 'open_port', return_value=(self.read, self.write, self.close)))
        self.query = cdc.cfg.frame(struct.pack('<I', 0x400), ch=0x21, sq=1)
        self.switch = cdc.cfg.frame(struct.pack('<I', 0x26), ch=0x21, sq=2)

    def reply(self, pid=b'JL701N', sdk=b'jl701n_test', seq=1):
        payload = struct.pack('<H32s32s16s16sHBB', 1, b'', sdk, pid, b'', 512, 0, 0)
        return cdc.cfg.frame(payload, ch=0, sq=seq)

    def test_switch_once_after_matching_fragmented_reply(self):
        reply = self.reply()
        self.read.side_effect = [self.reply(seq=2), reply[:10], reply[10:]]
        cdc.request_uboot()
        self.open.assert_called_once_with('COM4', read_available=True)
        self.assertEqual(self.write.call_args_list, [call(self.query), call(self.switch)])
        self.close.assert_called_once()

    def test_ready_only_queries(self):
        self.read.return_value = self.reply()
        cdc.ready()
        self.write.assert_called_once_with(self.query)
        self.close.assert_called_once()

    def test_invalid_identity(self):
        self.read.side_effect = [self.reply(pid=b'other'), self.reply(sdk=b'other')]
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, 'identity'):
                cdc.request_uboot()
        self.assertEqual(self.write.call_args_list, [call(self.query)] * 2)
        self.assertEqual(self.close.call_count, 2)

    def test_no_port_or_ambiguous(self):
        for ports in ([], ['COM4', 'COM7']):
            self.ports.return_value = ports
            with self.assertRaises(RuntimeError):
                cdc.request_uboot()
        self.open.assert_not_called()

    def test_timeout(self):
        with patch.object(cdc.time, 'monotonic', side_effect=[0, 2]):
            with self.assertRaisesRegex(RuntimeError, 'No valid'):
                cdc.request_uboot()
        self.write.assert_called_once_with(self.query)
        self.close.assert_called_once()

    def test_short_switch_does_not_retry(self):
        self.read.return_value = self.reply()
        self.write.side_effect = [len(self.query), 1]
        with self.assertRaisesRegex(RuntimeError, 'Incomplete UBOOT'):
            cdc.request_uboot()
        self.assertEqual(self.write.call_count, 2)
        self.close.assert_called_once()

    def test_preflight_does_not_open_serial(self):
        with patch.object(session, 'select_backend') as select, patch.object(session, 'find_speaker_ports', self.ports):
            backend = select.return_value
            backend.normal_paths = self.ports
            backend.find_paths.return_value = []
            self.assertEqual(session.preflight(), {'ok': True, 'state': 'normal', 'busid': 'COM4'})
            self.ports.assert_called_once()
            backend.find_paths.return_value = ['disk']
            with self.assertRaises(ValueError):
                session.preflight()
            self.ports.return_value = []
            self.assertEqual(session.preflight()['state'], 'uboot')
        self.open.assert_not_called()
