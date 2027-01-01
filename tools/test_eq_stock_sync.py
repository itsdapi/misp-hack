"""Offline EQ77 wire-format checks. No serial I/O or live Preview changes."""
import struct
import unittest
from pathlib import Path

from misp.config_capabilities import eq_record_payload, make_eq_band_payload
from tools.cfg_tool_probe import frame, parse_reply
from tools.stream_tool import StreamFile


class StockSyncTest(unittest.TestCase):
    def test_reference_header_then_contiguous_records(self):
        raw = (Path(__file__).resolve().parents[1] / "reference/unpacked/files/stream.bin").read_bytes()
        block = raw[0x28f6:0x28f6 + 200]
        gain, bypass, count, reserved = struct.unpack_from("<fBBH", block)
        self.assertEqual((bypass, count, reserved), (0, 12, 0))
        self.assertAlmostEqual(gain, 17.7, places=5)
        for slot, frequency in [(None, None), (10, 50), (None, None), (11, 3800), (None, None)]:
            with self.subTest(slot=slot, frequency=frequency):
                expected = bytearray(block)
                bands = StreamFile(raw).parse_eq(block)["bands"]
                if slot is not None:
                    bands[slot]["freq"] = frequency
                    struct.pack_into("<I", expected, 8+16*slot+4, frequency)
                records = b"".join(make_eq_band_payload("EQ77Media", band)[28:] for band in bands)
                header = struct.pack("<ifi", bypass, gain, len(bands))
                packets = [
                    frame(eq_record_payload("EQ77Media", cmd, data), sq=i)
                    for i, (cmd, data) in enumerate([(9, header), (10, records)], 1)
                ]
                self.assertEqual([len(p) for p in packets], [49, 229])
                decoded = parse_reply(b"".join(packets))
                self.assertEqual([(ch, sq) for ch, sq, _ in decoded], [(0x21, 1), (0x21, 2)])
                for i, (_, _, payload) in enumerate(decoded):
                    self.assertEqual(struct.unpack_from("<IHH16sI", payload),
                                     (0x500, 0x737b, 0, b"EQ77Media".ljust(16, b"\0"), 9+i))
                mute, volume, size = struct.unpack("<ifi", decoded[0][2][28:])
                body = decoded[1][2][28:]
                indices = [row[0] for row in struct.iter_unpack("<HHiff", body)]
                self.assertEqual(indices, list(range(12)))
                self.assertEqual(size, len(indices))
                self.assertEqual(struct.pack("<fBBH", volume, mute, size, 0) + body, expected)
