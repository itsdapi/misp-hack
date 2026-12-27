import copy
import json
import tempfile
import unittest
from contextlib import contextmanager, nullcontext
from pathlib import Path
from unittest.mock import patch

from misp import firmware, hardware_helper, hardware_jobs
from misp.worker import dispatch
from tools import windows_uboot

ROOT = Path(__file__).resolve().parents[1]
STOCK = ROOT / "reference" / "dumps" / "xiaomi_sound_party_stock_dump1.bin"


class FirmwareBuildTests(unittest.TestCase):
    def test_load_image_and_build_matches_verified_eq77_example(self):
        loaded = firmware.load_firmware(str(STOCK))
        doc = loaded["document"]
        self.assertEqual(loaded["source"]["kind"], "image")
        self.assertEqual(doc["name"], STOCK.stem)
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
    def test_uboot_reopens_after_transient_ram_upload_error(self):
        opened = []
        closed = []
        readiness_error = OSError("disk is not ready")
        readiness_error.winerror = 31

        @contextmanager
        def open_device(path):
            opened.append(path)
            try:
                yield path
            finally:
                closed.append(path)

        with (
            patch.object(windows_uboot, "verify_inquiry") as inquiry,
            patch.object(windows_uboot, "_upload_loader", side_effect=[readiness_error, ("rom", 0)]),
            patch.object(windows_uboot, "_activate_loader", return_value=("loader", 512)) as activate,
            patch.object(windows_uboot.time, "sleep"),
        ):
            with windows_uboot.open_uboot_loader("old-path", lambda: ["ready-path"], open_device) as loader:
                self.assertEqual(loader, ("loader", 512))
                self.assertEqual(closed, ["old-path"])
            self.assertEqual(inquiry.call_count, 2)
            activate.assert_called_once_with("ready-path", "rom", 0)
        self.assertEqual(opened, ["old-path", "ready-path"])
        self.assertEqual(closed, opened)

    def test_uboot_does_not_retry_an_unexpected_identity(self):
        with (
            patch.object(windows_uboot, "verify_inquiry", side_effect=RuntimeError("Unexpected SCSI INQUIRY")) as inquiry,
            patch.object(windows_uboot.time, "sleep") as sleep,
        ):
            with self.assertRaisesRegex(RuntimeError, "Unexpected SCSI INQUIRY"):
                with windows_uboot.open_uboot_loader("path", lambda: ["path"], nullcontext):
                    self.fail("unexpected device must never reach the dump")
            inquiry.assert_called_once()
            sleep.assert_not_called()

    def test_uboot_does_not_reopen_after_activation_starts(self):
        error = OSError("connection dropped during activation")
        error.winerror = 31
        with (
            patch.object(windows_uboot, "verify_inquiry") as inquiry,
            patch.object(windows_uboot, "_upload_loader", return_value=("rom", 0)),
            patch.object(windows_uboot, "_activate_loader", side_effect=error),
            patch.object(windows_uboot.time, "sleep") as sleep,
        ):
            with self.assertRaisesRegex(OSError, "dropped during activation"):
                with windows_uboot.open_uboot_loader("path", lambda: ["path"], nullcontext):
                    self.fail("activation failed")
            inquiry.assert_called_once()
            sleep.assert_not_called()

    def test_extract_job_with_fake_runner(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True, "state": "normal-shared"}):
                prepared = hardware_jobs.extract_prepare(temp)
            job_path = Path(prepared["jobPath"])
            firmware_path = Path(prepared["firmwarePath"])

            def fake_runner(args, progress):
                self.assertEqual(args[:2], ["dump", "--switch"])
                self.assertEqual(Path(args[2]), firmware_path)
                progress.write("Reading flash (1/2)\n")
                progress.flush()
                data = STOCK.read_bytes()
                with patch.object(windows_uboot, "read_flash", side_effect=[iter([data]), iter([data])]):
                    windows_uboot.dump_flash(None, 512, firmware_path)
                return 0

            result = hardware_helper.run_job(
                job_path, runner=fake_runner, normal_mode_check=lambda: True
            )
            self.assertTrue(result["success"])
            self.assertEqual(result["exitCode"], 0)
            finished = hardware_jobs.extract_finish(str(job_path))
            self.assertEqual(finished["baseline"]["sha256"], firmware._sha256(STOCK.read_bytes()))
            self.assertEqual(Path(finished["baseline"]["path"]), firmware_path)
            self.assertEqual(list(Path(temp).glob("*.bin")), [firmware_path])
            self.assertRegex(firmware_path.name, r"^misp-firmware-\d{8}-\d{6}-[a-f0-9]{8}\.bin$")
            self.assertEqual(len(finished["document"]["topology"]["nodes"]), 141)
            self.assertEqual(finished["document"]["name"], firmware_path.stem)
            self.assertTrue(Path(finished["streamPath"]).is_file())
            progress = hardware_jobs.read_progress(str(job_path))
            self.assertTrue(progress["done"])
            self.assertTrue(any("Reading flash (1/2)" in line for line in progress["lines"]))

    def test_extract_preserves_verified_backup_when_import_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(hardware_jobs, "_preflight_device"):
                prepared = hardware_jobs.extract_prepare(temp)
            job_path = Path(prepared["jobPath"])
            firmware_path = Path(prepared["firmwarePath"])
            image = bytes(hardware_jobs.IMAGE_SIZE)
            firmware_path.write_bytes(image)
            Path(prepared["resultPath"]).write_text(json.dumps({
                "success": True, "exitCode": 0, "firmwareSha256": firmware._sha256(image),
            }))

            finished = hardware_jobs.extract_finish(str(job_path))

            self.assertIn("outer header crc mismatch", finished["importError"])
            self.assertNotIn("document", finished)
            self.assertEqual(finished["baseline"]["sha256"], firmware._sha256(image))
            self.assertEqual(Path(finished["baseline"]["path"]).read_bytes(), image)

    def test_extract_rejects_mismatched_backups(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True, "state": "normal-shared"}):
                prepared = hardware_jobs.extract_prepare(temp)
            job_path = Path(prepared["jobPath"])
            firmware_path = Path(prepared["firmwarePath"])

            def fake_runner(args, progress):
                data = STOCK.read_bytes()
                different = bytes([data[0] ^ 1]) + data[1:]
                with patch.object(windows_uboot, "read_flash", side_effect=[iter([data]), iter([different])]):
                    windows_uboot.dump_flash(None, 512, firmware_path)
                return 0

            result = hardware_helper.run_job(job_path, runner=fake_runner, normal_mode_check=lambda: True)
            self.assertFalse(result["success"])
            self.assertFalse(firmware_path.exists())
            with self.assertRaisesRegex(ValueError, "incomplete or differ"):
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
            with self.assertRaisesRegex(ValueError, "readback"):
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
            with self.assertRaisesRegex(ValueError, "changed"):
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


CHINA_BACKUP = ROOT / "builds" / "china-backup" / "backup1.bin"


@unittest.skipUnless(CHINA_BACKUP.is_file(), "China backup not available")
class ChinaLayoutTests(unittest.TestCase):
    def test_china_layout_import_build_and_flash_plan_scope(self):
        loaded = firmware.load_firmware(str(CHINA_BACKUP))
        self.assertEqual(loaded["source"]["kind"], "image")
        self.assertEqual(loaded["document"]["device"]["sourceSha256"], "1816790d012846f87d3879fef4eeec275092c0a8e160ead867e538d9f514b32c")
        doc = copy.deepcopy(loaded["document"])
        for node in doc["topology"]["nodes"]:
            if node["protocolName"] == "EQ77Media":
                cfg = doc["configs"][node["config"]["standard"]]["value"]
                cfg["bands"][8].update({"freq": 1000.0, "gain_db": -24.0, "q": 0.707, "iir_type": 4})
        baseline_bytes = CHINA_BACKUP.read_bytes()
        with tempfile.TemporaryDirectory() as temp:
            report = firmware.build_flash(loaded["baseline"]["path"], doc, temp)
            self.assertTrue(report["verified"])
            self.assertTrue(report["roundtrip"])
            self.assertEqual([s["offset"] for s in report["sectors"]], [0x119000, 0x11C000])
            verified = firmware.validate_plan_files(report["planPath"])
            self.assertEqual(verified["layout"], "jlfs-resource")
            self.assertEqual(verified["offsets"], [0x119000, 0x11C000])
            self.assertEqual(verified["allowedChangeStart"], 0xECE64)
            self.assertEqual(verified["allowedChangeEnd"], 0x11E3DF)

            plan_path = Path(report["planPath"])
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            self.assertEqual(plan["layout"], "jlfs-resource")
            planned = windows_uboot.load_flash_plan(plan_path)
            self.assertEqual([offset for offset, _, _ in planned], [0x119000, 0x11C000])
            target_path = Path(report["target"]["path"])
            target = target_path.read_bytes()
            self.assertEqual(baseline_bytes[:0x1196CF], target[:0x1196CF])
            self.assertEqual(baseline_bytes[0x11E3DF:], target[0x11E3DF:])
            self.assertEqual(baseline_bytes[0x11EFE0:0x11F000], target[0x11EFE0:0x11F000])
            from tools.build_tuning import extract_import_stream_bytes

            self.assertEqual(
                extract_import_stream_bytes(target),
                Path(report["stream"]["path"]).read_bytes(),
            )

            # Writer-side plan validation rejects out-of-scope tampering.
            for offset in (0x11E3DF, 0x11EFE0, 0x123000):
                bad = bytearray(target)
                bad[offset] ^= 1
                bad_path = plan_path.parent / f"bad_{offset:x}.bin"
                bad_path.write_bytes(bytes(bad))
                bad_plan_path = plan_path.with_name(f"bad_{offset:x}_plan.json")
                bad_plan = dict(plan)
                bad_plan["target"] = bad_path.name
                bad_plan["target_sha256"] = firmware._sha256(bytes(bad))
                bad_plan_path.write_text(json.dumps(bad_plan), encoding="utf-8")
                with self.assertRaises(ValueError):
                    windows_uboot.load_flash_plan(bad_plan_path)

    def test_sound_flash_path_supports_china_layout(self):
        loaded = firmware.load_firmware(str(CHINA_BACKUP))
        doc = copy.deepcopy(loaded["document"])
        with tempfile.TemporaryDirectory() as temp:
            built = firmware.build_sound_target(str(CHINA_BACKUP), doc, temp)
            self.assertTrue(built["verified"])
            self.assertTrue(built["roundtrip"])
            self.assertEqual(built["offsets"], [0x119000, 0x11A000, 0x11B000, 0x11C000, 0x11D000, 0x11E000])
            from tools.build_tuning import extract_import_stream_bytes

            target = Path(built["targetImagePath"]).read_bytes()
            self.assertEqual(extract_import_stream_bytes(target), Path(built["targetStreamPath"]).read_bytes())


if __name__ == "__main__":
    unittest.main()
