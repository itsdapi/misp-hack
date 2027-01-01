import importlib.util
import unittest
from collections import Counter
from pathlib import Path

from misp import firmware, preview, profile

ROOT = Path(__file__).resolve().parents[1]
STOCK_DUMP = ROOT / "reference/dumps/xiaomi_sound_party_stock_dump1.bin"
SCRIPT = ROOT / "builds/sweep/mac100/studio_subset.py"

spec = importlib.util.spec_from_file_location("studio_subset", SCRIPT)
studio_subset = importlib.util.module_from_spec(spec)
spec.loader.exec_module(studio_subset)


class StudioSubsetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = firmware.load_firmware(str(STOCK_DUMP))["document"]

    def test_group_filtering_records_skipped_and_excluded_kinds(self):
        # Current production architecture expansion; groups whose target in
        # EXPECTED_RECORDS differs must refuse to run in prepare_group.
        actual_counts = {}
        media_kinds = set(profile.MEDIA_EFFECTS)
        for group in studio_subset.GROUPS:
            with self.subTest(group=group):
                document = studio_subset.filter_document(self.stock, group)
                allowed = studio_subset.allowed_kinds(group)
                kinds = {entry["kind"] for entry in document["configs"].values()}
                self.assertEqual(kinds, allowed)
                if group == "eq":
                    self.assertEqual(kinds, {"eq"})
                elif group == "media":
                    self.assertEqual(kinds, {"eq"} | media_kinds)
                else:
                    self.assertEqual(kinds, {"eq", group})
                kept = set(document["configs"])
                for node in document["topology"]["nodes"]:
                    self.assertTrue(set(node["config"].values()) <= kept)
                snapshot, batches = studio_subset.production_plan(document, group)
                self.assertEqual(snapshot["skipped"], [])
                self.assertEqual(len(batches), len(snapshot["records"]))
                node_kind = {
                    node["id"]: document["configs"][cid]["kind"]
                    for node in document["topology"]["nodes"]
                    if (cid := node["config"].get("standard")) in document["configs"]
                }
                for record in snapshot["records"]:
                    self.assertIn(node_kind[record["node"]], allowed)
                if group != "vbass":
                    self.assertEqual(studio_subset.vbass_record_params(snapshot), [])
                actual_counts[group] = len(snapshot["records"])
        self.assertEqual(actual_counts, {
            "eq": 12,
            "mdrc": 20,
            "vbass": 13,
            "dynamic_eq": 14,
            "media": 17,
        })
        for group, actual in actual_counts.items():
            with self.subTest(group=group, expected=studio_subset.EXPECTED_RECORDS[group]):
                if actual == studio_subset.EXPECTED_RECORDS[group]:
                    studio_subset.check_expected_records(group, actual)
                else:
                    with self.assertRaisesRegex(RuntimeError, "production architecture differs"):
                        studio_subset.check_expected_records(group, actual)
        self.assertEqual(studio_subset.EXPECTED_RECORDS, {
            "eq": 12, "mdrc": 20, "vbass": 13, "dynamic_eq": 14, "media": 17,
        })
        for group in ("dynamic_eq", "media"):
            studio_subset.prepare_group(self.stock, group)

    def test_vbass_ratio_one_frames_and_full_stock_ratio_35_restore(self):
        subset, snapshot, batches, full_snapshot, full_batches = (
            studio_subset.prepare_group(self.stock, "vbass")
        )
        self.assertEqual(len(snapshot["records"]), 13)
        self.assertEqual(snapshot["skipped"], [])
        self.assertEqual(len(full_snapshot["records"]), 28)
        self.assertEqual(full_snapshot["skipped"], [])

        stock_vbass = next(
            entry["value"] for entry in self.stock["configs"].values()
            if entry["kind"] == "vbass"
        )
        ratio1_vbass = next(
            entry["value"] for entry in subset["configs"].values()
            if entry["kind"] == "vbass"
        )
        for key, value in stock_vbass.items():
            if key == "ratio":
                self.assertEqual(stock_vbass[key], 35)
                self.assertEqual(ratio1_vbass[key], 1)
            else:
                self.assertEqual(ratio1_vbass[key], value, key)
        self.assertEqual(ratio1_vbass["boost"], 0)

        for mode in ("standard", "bass"):
            mode_snapshot = preview.build_preview_records(subset, mode)
            self.assertEqual(mode_snapshot["skipped"], [])
            params = studio_subset.vbass_record_params(mode_snapshot)
            self.assertEqual(len(params), 1)
            self.assertEqual(params[0]["ratio"], 1)
            self.assertEqual(params[0]["boost"], 0)
            self.assertEqual(params[0]["fc"], stock_vbass["fc"])
            self.assertEqual(params[0]["keep_low_freq"], stock_vbass["keep_low_freq"])
            self.assertEqual(params[0]["is_bypass"], stock_vbass["is_bypass"])
        batch_snapshot = {"records": [
            record for batch in batches for record in batch["records"]
        ]}
        vparams = studio_subset.vbass_record_params(batch_snapshot)
        self.assertEqual([item["ratio"] for item in vparams], [1])
        self.assertEqual([item["boost"] for item in vparams], [0])

        full_params = studio_subset.vbass_record_params(full_snapshot)
        self.assertEqual([item["ratio"] for item in full_params], [35])
        self.assertEqual([item["boost"] for item in full_params], [0])
        full_batch_snapshot = {"records": [
            record for batch in full_batches for record in batch["records"]
        ]}
        self.assertEqual(
            [item["ratio"] for item in studio_subset.vbass_record_params(full_batch_snapshot)],
            [35],
        )
        self.assertEqual(len(full_batches), 28)
        self.assertEqual(
            Counter(record["nodeName"] for record in snapshot["records"])["VBassMedia"],
            1,
        )


if __name__ == "__main__":
    unittest.main()
