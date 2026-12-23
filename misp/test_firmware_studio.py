import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from misp import firmware, hardware_helper, hardware_jobs
from misp.worker import dispatch

ROOT = Path(__file__).resolve().parents[1]
STOCK = ROOT / "dumps" / "xiaomi_sound_party_stock_dump1.bin"


class FirmwareBuildTests(unittest.TestCase):
    def test_load_image_and_build_matches_verified_eq77_example(self):
        loaded = firmware.load_firmware(str(STOCK))
        doc = loaded["document"]
        self.assertEqual(loaded["source"]["kind"], "image")
        self.assertEqual(loaded["baseline"]["sha256"], firmware._sha256(STOCK.read_bytes()))
        for node in doc["topology"]["nodes"]:
            if node["protocolName"] == "EQ77Media":
                cfg = doc["configs"][node["config"]["standard"]]["value"]
                cfg["bands"][8].update({"freq": 1000.0, "gain_db": -24.0, "q": 0.707, "iir_type": 4})
        with tempfile.TemporaryDirectory() as temp:
            report = firmware.build_flash(loaded["baseline"]["path"], doc, temp)
            self.assertTrue(report["verified"])
            self.assertTrue(report["roundtrip"])
            self.assertEqual([s["offset"] for s in report["sectors"]], [0x119000, 0x11B000])
            self.assertEqual(
                report["target"]["sha256"],
                "623acfe33816e9abef97369607da2eb8449a279cff45650ff19c883752158aa8",
            )
            verified = firmware.validate_plan_files(report["planPath"])
            self.assertEqual(verified["offsets"], [0x119000, 0x11B000])

    def test_rejects_baseline_that_does_not_match_document(self):
        loaded = firmware.load_firmware(str(STOCK))
        doc = loaded["document"]
        other = copy.deepcopy(doc)
        other["device"]["sourceSha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "does not match the document source"):
                firmware.build_flash(loaded["baseline"]["path"], other, temp)

    def test_rejects_non_image_baseline(self):
        stream = firmware.load_firmware(str(ROOT / "tests" / "eq_playground_stock_copy.bin"))
        self.assertEqual(stream["source"]["kind"], "stream")
        self.assertIsNone(stream["baseline"])
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "2 MiB full image"):
                firmware.build_flash(str(ROOT / "tests" / "eq_playground_stock_copy.bin"), stream["document"], temp)


class FakeHardwareTests(unittest.TestCase):
    def test_extract_job_with_fake_runner(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True, "state": "normal-shared"}):
                prepared = hardware_jobs.extract_prepare(temp)
            job_path = Path(prepared["jobPath"])
            backup_dir = Path(prepared["backupDir"])

            def fake_runner(args, progress):
                self.assertEqual(args[:2], ["dump", "--switch"])
                self.assertEqual(Path(args[2]), backup_dir)
                progress.write("Reading backup1.bin\n")
                progress.write("Both backups match. SHA-256 test\n")
                progress.flush()
                backup_dir.mkdir(parents=True)
                data = STOCK.read_bytes()
                (backup_dir / "backup1.bin").write_bytes(data)
                (backup_dir / "backup2.bin").write_bytes(data)
                return 0

            result = hardware_helper.run_job(
                job_path, runner=fake_runner, normal_mode_check=lambda: True
            )
            self.assertTrue(result["success"])
            self.assertEqual(result["exitCode"], 0)
            finished = hardware_jobs.extract_finish(str(job_path))
            self.assertEqual(finished["baseline"]["sha256"], firmware._sha256(STOCK.read_bytes()))
            self.assertEqual(len(finished["document"]["topology"]["nodes"]), 141)
            self.assertTrue(Path(finished["streamPath"]).is_file())
            progress = hardware_jobs.read_progress(str(job_path))
            self.assertTrue(progress["done"])
            self.assertTrue(any("Reading backup1.bin" in line for line in progress["lines"]))

    def test_extract_rejects_mismatched_backups(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True, "state": "normal-shared"}):
                prepared = hardware_jobs.extract_prepare(temp)
            job_path = Path(prepared["jobPath"])
            backup_dir = Path(prepared["backupDir"])

            def fake_runner(args, progress):
                backup_dir.mkdir(parents=True)
                data = bytearray(STOCK.read_bytes())
                (backup_dir / "backup1.bin").write_bytes(bytes(data))
                data[100] ^= 1
                (backup_dir / "backup2.bin").write_bytes(bytes(data))
                progress.write("Both backups match.\n")
                return 0

            result = hardware_helper.run_job(job_path, runner=fake_runner, normal_mode_check=lambda: True)
            self.assertTrue(result["success"])
            with self.assertRaisesRegex(ValueError, "不一致"):
                hardware_jobs.extract_finish(str(job_path))

    def test_flash_job_with_fake_runner_verifies_captures(self):
        loaded = firmware.load_firmware(str(STOCK))
        doc = loaded["document"]
        for node in doc["topology"]["nodes"]:
            if node["protocolName"] == "EQ77Media":
                cfg = doc["configs"][node["config"]["standard"]]["value"]
                cfg["bands"][8].update({"freq": 1000.0, "gain_db": -24.0, "q": 0.707, "iir_type": 4})
        with tempfile.TemporaryDirectory() as temp:
            built = firmware.build_flash(loaded["baseline"]["path"], doc, temp)
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True, "state": "normal-shared"}):
                prepared = hardware_jobs.flash_prepare(
                    built["artifactDir"],
                    built["planPath"],
                    built["planSha256"],
                    built["baseline"]["sha256"],
                    built["target"]["sha256"],
                )
            job_path = Path(prepared["jobPath"])
            plan_path = Path(prepared["planPath"])
            plan = json.loads(plan_path.read_text())
            baseline = (plan_path.parent / plan["baseline"]).resolve().read_bytes()
            target = (plan_path.parent / plan["target"]).resolve().read_bytes()
            captures = plan_path.with_name(f"{plan_path.stem}-captures")

            def fake_runner(args, progress):
                self.assertEqual(args[:2], ["flash", "--switch"])
                self.assertEqual(Path(args[2]), plan_path)
                captures.mkdir()
                for offset in plan["offsets"]:
                    progress.write(f"Baseline verified at {offset:#x}\n")
                    progress.write(f"Writing sector at {offset:#x}\n")
                    (captures / f"baseline-{offset:06x}.bin").write_bytes(baseline[offset:offset + 4096])
                    (captures / f"readback-{offset:06x}.bin").write_bytes(target[offset:offset + 4096])
                    progress.write(f"Readback verified at {offset:#x}\n")
                progress.write("PASS: baseline and readback verified for every planned sector.\n")
                progress.flush()
                return 0

            result = hardware_helper.run_job(job_path, runner=fake_runner, normal_mode_check=lambda: True)
            self.assertTrue(result["success"])
            finished = hardware_jobs.flash_finish(str(job_path))
            self.assertTrue(finished["verified"])
            self.assertEqual([s["offset"] for s in finished["sectors"]], [0x119000, 0x11B000])

            # A mismatching readback file must fail verification.
            bad = captures / "readback-119000.bin"
            bad.write_bytes(bytes([bad.read_bytes()[0] ^ 1]) + bad.read_bytes()[1:])
            with self.assertRaisesRegex(ValueError, "读回"):
                hardware_jobs.flash_finish(str(job_path))

    def test_flash_prepare_rejects_changed_artifact_hashes(self):
        loaded = firmware.load_firmware(str(STOCK))
        with tempfile.TemporaryDirectory() as temp:
            doc = loaded["document"]
            for node in doc["topology"]["nodes"]:
                if node["protocolName"] == "EQ75Media":
                    cfg = doc["configs"][node["config"]["standard"]]["value"]
                    cfg["global_gain"] = float(cfg["global_gain"]) + 1.0
            built = firmware.build_flash(loaded["baseline"]["path"], doc, temp)
            with self.assertRaisesRegex(ValueError, "发生变化"):
                hardware_jobs.flash_prepare(
                    built["artifactDir"], built["planPath"], "0" * 64,
                    built["baseline"]["sha256"], built["target"]["sha256"],
                )

    def test_helper_rejects_tampered_plan_after_confirmation(self):
        loaded = firmware.load_firmware(str(STOCK))
        doc = loaded["document"]
        for node in doc["topology"]["nodes"]:
            if node["protocolName"] == "EQ75Media":
                cfg = doc["configs"][node["config"]["standard"]]["value"]
                cfg["global_gain"] = float(cfg["global_gain"]) + 1.0
        with tempfile.TemporaryDirectory() as temp:
            built = firmware.build_flash(loaded["baseline"]["path"], doc, temp)
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True, "state": "normal-shared"}):
                prepared = hardware_jobs.flash_prepare(
                    built["artifactDir"], built["planPath"], built["planSha256"],
                    built["baseline"]["sha256"], built["target"]["sha256"],
                )
            plan_path = Path(prepared["planPath"])
            plan_path.write_text(plan_path.read_text() + " ", encoding="utf-8")
            called = []
            result = hardware_helper.run_job(
                Path(prepared["jobPath"]),
                runner=lambda args, progress: called.append(args) or 0,
                normal_mode_check=lambda: True,
            )
            self.assertFalse(result["success"])
            self.assertEqual(result["exitCode"], 2)
            self.assertEqual(called, [])

    def test_worker_dispatches_new_operations(self):
        loaded = dispatch({"op": "load_firmware", "payload": {"path": str(STOCK)}})
        self.assertEqual(loaded["source"]["kind"], "image")
        document = copy.deepcopy(loaded["document"])
        for node in document["topology"]["nodes"]:
            if node["protocolName"] == "EQ77Media":
                cfg = document["configs"][node["config"]["standard"]]["value"]
                cfg["bands"][8].update({"freq": 1000.0, "gain_db": -24.0, "q": 0.707, "iir_type": 4})
        with tempfile.TemporaryDirectory() as temp:
            built = dispatch({"op": "build_flash", "payload": {
                "baselinePath": loaded["baseline"]["path"],
                "document": document,
                "outputDir": temp,
            }})
            self.assertTrue(built["verified"])
            self.assertEqual([s["offset"] for s in built["sectors"]], [0x119000, 0x11B000])
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True, "state": "normal-shared"}):
                prepared = dispatch({"op": "flash_prepare", "payload": {
                    "artifactDir": built["artifactDir"],
                    "planPath": built["planPath"],
                    "planSha256": built["planSha256"],
                    "baselineSha256": built["baseline"]["sha256"],
                    "targetSha256": built["target"]["sha256"],
                }})
            self.assertEqual(prepared["op"], "flash")
            progress = dispatch({"op": "job_progress", "payload": {"jobPath": prepared["jobPath"]}})
            self.assertFalse(progress["done"])


if __name__ == "__main__":
    unittest.main()
