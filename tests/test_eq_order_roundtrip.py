import csv
import importlib.util
import struct
import tempfile
import unittest
from pathlib import Path

if importlib.util.find_spec("numpy") is not None:
    import numpy as np
    from tools import eq_order_roundtrip as eq


def make_block(orders: dict[int, float]) -> bytes:
    header = struct.pack("<fBBH", 1.0, 0, 12, 0)
    records = bytearray()
    for index in range(12):
        typ = 7 if index == 10 else 8 if index == 11 else 2
        freq = 45 if index == 10 else 4000 if index == 11 else 1000
        records += struct.pack("<HHiff", index, typ, freq, float(orders.get(index, 0.0)), 0.7)
    return header + bytes(records)


def log_lines(case: str, block: bytes) -> list[str]:
    frames = eq.build_expected_frames(case, block)
    node = eq.CASES[case]["node"]
    lines: list[str] = []
    for sq, (cmd, body) in enumerate(frames, start=2):
        packet = eq.expected_packet(node, cmd, body, sq)
        lines.append(f"2027-01-01T00:00:00.000000 TX {packet.hex()}")
        lines.append(f"2027-01-01T00:00:00.000001 RX {str([(0, sq, b'OK')])}")
    return lines


def write_response(path: Path, case: str, freqs, columns: dict[str, object]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["Hz", *eq.CASES[case]["measures"]])
        for index in range(len(freqs)):
            writer.writerow([freqs[index], *[
                float(columns[name][index]) for name in eq.CASES[case]["measures"]
            ]])


@unittest.skipUnless(importlib.util.find_spec("numpy"), "NumPy required for sweep analysis")
class OrderRoundtripTests(unittest.TestCase):
    def test_zero_order_filter_is_unity(self):
        f = np.geomspace(35, 5000, 64)
        self.assertTrue(np.allclose(eq.order_filter_db(f, 45, 0, True), 0.0))
        self.assertTrue(np.allclose(eq.order_filter_db(f, 4000, 0, False), 0.0))
        self.assertTrue(np.allclose(
            eq.order_prediction_db(f, 45, 3, 0, True),
            eq.order_filter_db(f, 45, 3, True),
        ))
        self.assertTrue(np.allclose(
            eq.order_prediction_db(f, 40, 0, 2, True),
            -eq.order_filter_db(f, 40, 2, True),
        ))

    def test_expected_frames_change_only_target_record_order_float(self):
        block = make_block({10: 3.0, 11: 2.0})
        frames = eq.build_expected_frames("nonzero", block)
        stock_records = block[8:]
        self.assertEqual([cmd for cmd, _ in frames], [9, 10, 10, 10, 10, 9, 10, 9, 10])
        for frame_index, slot, new_order in ((2, 10, 2.0), (4, 11, 3.0)):
            edited = frames[frame_index][1]
            self.assertEqual(len(edited), 192)
            offset = slot * 16 + 8
            self.assertEqual(edited[:offset], stock_records[:offset])
            self.assertEqual(edited[offset + 4:], stock_records[offset + 4:])
            self.assertNotEqual(edited[offset:offset + 4], stock_records[offset:offset + 4])
            self.assertEqual(struct.unpack_from("<f", edited, offset)[0], new_order)
            freq = struct.unpack_from("<I", edited, slot * 16 + 4)[0]
            q = struct.unpack_from("<f", edited, slot * 16 + 12)[0]
            self.assertEqual(freq, struct.unpack_from("<I", stock_records, slot * 16 + 4)[0])
            self.assertEqual(q, struct.unpack_from("<f", stock_records, slot * 16 + 12)[0])
        self.assertEqual(frames[3], (10, stock_records))
        self.assertEqual(frames[-2], frames[0])
        self.assertEqual(frames[-1], (10, stock_records))

        for case, orders, new_order in (
            ("zero-eq77", {10: 3.0, 11: 2.0}, 0.0),
            ("zero-eq80", {10: 0.0, 11: 0.0}, 2.0),
        ):
            block = make_block(orders)
            frames = eq.build_expected_frames(case, block)
            self.assertEqual([cmd for cmd, _ in frames], [9, 10, 10, 10, 9, 10, 9, 10])
            offset = 10 * 16 + 8
            edited = frames[2][1]
            self.assertEqual(edited[:offset], block[8:][:offset])
            self.assertEqual(edited[offset + 4:], block[8:][offset + 4:])
            self.assertEqual(struct.unpack_from("<f", edited, offset)[0], new_order)
            self.assertEqual(frames[-2:], [(9, frames[0][1]), (10, block[8:])])

        block = make_block({10: 0.0, 11: 0.0})
        frames = eq.build_expected_frames("zero-eq80-focused", block)
        stock_records = block[8:]
        self.assertEqual(
            [cmd for cmd, _ in frames],
            [9, 10, 10, 10, 10, 10, 9, 10, 9, 10],
        )
        offset = 10 * 16 + 8
        for frame_index in (2, 4):
            edited = frames[frame_index][1]
            self.assertEqual(edited[:offset], stock_records[:offset])
            self.assertEqual(edited[offset + 4:], stock_records[offset + 4:])
            self.assertEqual(struct.unpack_from("<f", edited, offset)[0], 2.0)
        self.assertEqual(frames[3], (10, stock_records))
        self.assertEqual(frames[5], (10, stock_records))
        self.assertEqual(frames[6:8], [(9, frames[0][1]), (10, stock_records)])
        self.assertEqual(frames[-2:], [(9, frames[0][1]), (10, stock_records)])

    def test_bad_ack_and_extra_frame_bytes_are_rejected(self):
        for case, orders, expected_count in (
            ("zero-eq77", {10: 3.0, 11: 2.0}, 8),
            ("zero-eq80-focused", {10: 0.0, 11: 0.0}, 10),
        ):
            block = make_block(orders)
            frames = eq.build_expected_frames(case, block)
            self.assertEqual(len(frames), expected_count)
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "events.log"
                path.write_text("\n".join(log_lines(case, block)) + "\n")
                self.assertEqual(eq.verify_log(path, case, block), len(frames))

                bad_ack = log_lines(case, block)
                bad_ack[3] = bad_ack[3].replace("b'OK'", "b'ER'")
                path.write_text("\n".join(bad_ack) + "\n")
                with self.assertRaisesRegex(ValueError, "ACK mismatch"):
                    eq.verify_log(path, case, block)

                extra_tx = log_lines(case, block)
                extra_tx[0] = extra_tx[0] + "00"
                path.write_text("\n".join(extra_tx) + "\n")
                with self.assertRaisesRegex(ValueError, "TX frame 2"):
                    eq.verify_log(path, case, block)

                flipped = log_lines(case, block)
                prefix, hex_text = flipped[0].split(" TX ", 1)
                raw = bytearray(bytes.fromhex(hex_text))
                raw[-1] ^= 1
                flipped[0] = prefix + " TX " + bytes(raw).hex()
                path.write_text("\n".join(flipped) + "\n")
                with self.assertRaisesRegex(ValueError, "TX frame 2"):
                    eq.verify_log(path, case, block)

                extra_frame = log_lines(case, block)
                extra_frame += [
                    "2027-01-01T00:00:00.000002 TX 0000",
                    "2027-01-01T00:00:00.000003 RX [(0, 10, b'OK')]",
                ]
                path.write_text("\n".join(extra_frame) + "\n")
                with self.assertRaisesRegex(ValueError, "TX/RX pairs"):
                    eq.verify_log(path, case, block)

    def test_synthetic_curves_match_models_and_write_summary_csv(self):
        f = np.unique(np.r_[np.geomspace(20, 8000, 500), 35, 40, 45, 80, 1000, 2500, 4500])
        zero = np.zeros_like(f)
        focused_drift = np.full_like(f, 0.25)
        focused_pred = eq.order_prediction_db(f, 40, 0, 2, True)
        scenarios = {
            "nonzero": ({10: 3.0, 11: 2.0}, {
                "pre": zero, "sync": zero,
                "HP2": eq.order_prediction_db(f, 45, 3, 2, True),
                "HP2_stock": zero,
                "LP3": eq.order_prediction_db(f, 4000, 2, 3, False),
                "restored": zero, "final": zero,
            }, 3, 0.0),
            "zero-eq77": ({10: 3.0, 11: 2.0}, {
                "pre": zero, "sync": zero,
                "HP0": eq.order_prediction_db(f, 45, 3, 0, True),
                "HP0_stock": zero, "restored": zero, "final": zero,
            }, 1, 0.0),
            "zero-eq80": ({10: 0.0, 11: 0.0}, {
                "pre": zero, "sync": zero,
                "HP2": eq.order_prediction_db(f, 40, 0, 2, True),
                "HP2_stock": zero, "restored": zero, "final": zero,
            }, 1, 0.0),
            "zero-eq80-focused": ({10: 0.0, 11: 0.0}, {
                "pre": zero, "sync": focused_drift,
                "HP2a": focused_drift + focused_pred,
                "stock1": focused_drift,
                "HP2b": focused_drift + focused_pred,
                "stock2": focused_drift,
                "restored": focused_drift, "final": focused_drift,
            }, 2, 0.25),
        }
        for case, (orders, columns, row_count, expected_sync_pre) in scenarios.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temp:
                block = make_block(orders)
                run_dir = Path(temp) / f"order12_{case}_synthetic"
                run_dir.mkdir()
                (run_dir / "events.log").write_text("\n".join(log_lines(case, block)) + "\n")
                write_response(run_dir / "response.csv", case, f, columns)
                out = Path(temp) / "summary.csv"
                rows = eq.analyze_run(case, run_dir, out, block=block)
                self.assertEqual(len(rows), row_count)
                for row in rows:
                    self.assertAlmostEqual(row["model_rms_db"], 0.0, places=4)
                    self.assertAlmostEqual(
                        row["measured_bracket_median_db"], row["model_median_db"], places=4
                    )
                    self.assertAlmostEqual(row["measured_simple_median_db"], row["model_median_db"], places=4)
                    self.assertAlmostEqual(row["stock_return_median_db"], 0.0, places=4)
                    self.assertAlmostEqual(row["sync_pre_median_db"], expected_sync_pre, places=4)
                    self.assertAlmostEqual(row["restored_median_db"], 0.0, places=4)
                    self.assertAlmostEqual(row["final_median_db"], 0.0, places=4)
                    if case == "zero-eq80-focused":
                        self.assertAlmostEqual(row["paired_correlation"], 1.0, places=4)
                        self.assertAlmostEqual(row["model_rms_avg_db"], 0.0, places=4)
                        self.assertEqual(row["restored_baseline"], "stock2")
                        self.assertEqual(row["final_baseline"], "stock2")
                with out.open(newline="", encoding="utf-8") as handle:
                    saved = list(csv.DictReader(handle))
                self.assertEqual(len(saved), row_count)
                self.assertEqual(tuple(saved[0].keys()), eq.CSV_FIELDS)

    def test_nonzero_offset_correction_keeps_raw_and_adds_corrected_rms(self):
        f = np.unique(np.r_[np.geomspace(20, 8000, 500), 35, 40, 45, 80, 1000, 2500, 4500])
        zero = np.zeros_like(f)
        offset = 0.4331707889
        hp_pred = eq.order_prediction_db(f, 45, 3, 2, True)
        lp_pred = eq.order_prediction_db(f, 4000, 2, 3, False)
        curves = {
            "pre": zero, "sync": zero,
            "HP2": hp_pred + offset, "HP2_stock": zero,
            "LP3": lp_pred, "restored": zero, "final": zero,
        }
        rows = eq.analyze_case("nonzero", f, curves)
        hp = next(row for row in rows if row["edit"].startswith("HP"))
        self.assertAlmostEqual(hp["offset_500_2000_db"], offset, places=5)
        self.assertAlmostEqual(hp["model_rms_db"], abs(offset), places=4)
        self.assertAlmostEqual(hp["model_rms_corrected_db"], 0.0, places=4)


if __name__ == "__main__":
    unittest.main()
