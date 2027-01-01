import unittest

from misp import firmware
from tools.audit_eq_tail import audit
from tools.stream_tool import StreamFile
from tests.fixtures import require_image_path


class EqTailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = firmware.detect_image_layout(require_image_path().read_bytes()).stream

    def test_patch_order_range(self):
        stream = StreamFile(self.raw)
        for slot in (10, 11):
            for order in range(7):
                stream.set_eq_band("EQ77Media", 0, slot, gain_db=order)
            for order in (-1, 1.5, 7, 24):
                with self.assertRaisesRegex(ValueError, "order"):
                    stream.set_eq_band("EQ77Media", 0, slot, gain_db=order)
        stream.set_eq_band("EQ77Media", 0, 0, gain_db=24)

    def test_stock_tail_edits_are_reversible_and_confined_to_the_field(self):
        raw = self.raw
        result = audit(raw)
        self.assertEqual(result["eqDescriptors"], 23)
        self.assertEqual(result["uniqueDescriptorOffsets"], 18)
        self.assertEqual(result["editRestoreChecks"], 36)
        rows = result["mediaConfigs"]
        self.assertEqual(len(rows), 9)
        by_ref = {ref: row for row in rows for ref in row["references"]}
        self.assertEqual(len(by_ref), 12)
        eq77 = by_ref["EQ77Media", "standard"]
        self.assertIs(eq77, by_ref["EQ77Media", "bass"])
        self.assertEqual(eq77["blocks"], [
            {"offset": "0x28f6", "bypass": 0, "slot11": "0x299e", "slot12": "0x29ae"}
        ])
        self.assertEqual([(b["Hz"], b["order"]) for b in eq77["tail"]],
                         [(45, 3), (4000, 2)])
        self.assertEqual(eq77["referenceSections"], 13)
        self.assertIsNot(by_ref["EQ76Media", "standard"], by_ref["EQ76Media", "bass"])
        self.assertEqual(by_ref["EQ76Media", "standard"]["referenceSections"], 14)
        self.assertEqual(by_ref["Eq0Media", "standard"]["blocks"][0]["bypass"], 1)
