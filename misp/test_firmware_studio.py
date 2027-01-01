import copy
import json
import tempfile
import unittest
from contextlib import contextmanager, nullcontext
from pathlib import Path
from unittest.mock import patch

from misp import firmware, hardware_helper, hardware_jobs
from misp.worker import dispatch
from tools import windows_uboot, offline_artifacts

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
            report = offline_artifacts.build_flash(loaded["baseline"]["path"], doc, temp)
            self.assertTrue(report["verified"])
            self.assertTrue(report["roundtrip"])
            self.assertEqual([s["offset"] for s in report["sectors"]], [0x119000, 0x11B000])
            self.assertEqual(
                report["target"]["sha256"],
                "623acfe33816e9abef97369607da2eb8449a279cff45650ff19c883752158aa8",
            )
            verified = offline_artifacts.validate_plan_files(report["planPath"])
            self.assertEqual(verified["offsets"], [0x119000, 0x11B000])

    def test_rejects_baseline_that_does_not_match_document(self):
        loaded = firmware.load_firmware(str(STOCK))
        doc = loaded["document"]
        other = copy.deepcopy(doc)
        other["device"]["sourceSha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "does not match the document source"):
                offline_artifacts.build_flash(loaded["baseline"]["path"], other, temp)

    def test_rejects_non_image_baseline(self):
        stream = firmware.load_firmware(str(ROOT / "tests" / "eq_playground_stock_copy.bin"))
        self.assertEqual(stream["source"]["kind"], "stream")
        self.assertIsNone(stream["baseline"])
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "2 MiB full image"):
                offline_artifacts.build_flash(str(ROOT / "tests" / "eq_playground_stock_copy.bin"), stream["document"], temp)

    def test_device_comparison_allows_only_tuning_and_runtime_state(self):
        from tools.firmware_layout import detect_image_layout, validate_device_matches_target

        baseline = STOCK.read_bytes()
        layout = detect_image_layout(baseline).layout
        target = baseline
        device = bytearray(baseline)
        # Differences inside the tuning area and runtime VM/settings region are expected.
        device[layout.stream_entry_start + 10] ^= 1
        device[0x124000] ^= 1
        validate_device_matches_target(bytes(device), target, layout)
        # Any difference outside those regions must block the flash.
        device[0x2000] ^= 1
        with self.assertRaisesRegex(ValueError, "does not match the firmware to be flashed") as raised:
            validate_device_matches_target(bytes(device), target, layout)
        self.assertIn("No sectors were erased or written", str(raised.exception))

    def test_plan_flash_details_and_device_guard(self):
        loaded = firmware.load_firmware(str(STOCK))
        doc = loaded["document"]
        for node in doc["topology"]["nodes"]:
            if node["protocolName"] == "EQ77Media":
                cfg = doc["configs"][node["config"]["standard"]]["value"]
                cfg["bands"][8].update({"freq": 1000.0, "gain_db": -24.0, "q": 0.707, "iir_type": 4})
        with tempfile.TemporaryDirectory() as temp:
            built = offline_artifacts.build_flash(loaded["baseline"]["path"], doc, temp)
            sectors, target, layout = windows_uboot.load_flash_plan_details(Path(built["planPath"]))
            self.assertEqual([offset for offset, _, _ in sectors], [0x119000, 0x11B000])
            baseline = Path(built["baseline"]["path"]).read_bytes()
            device = bytearray(baseline)
            device[0x124000] ^= 1
            windows_uboot.verify_device_matches_target(
                bytes(device), target, layout,
                tuning_start=layout.resource_start, tuning_end=layout.resource_end,
            )
            device[0x2000] ^= 1
            with self.assertRaisesRegex(ValueError, "does not match the firmware to be flashed"):
                windows_uboot.verify_device_matches_target(
                    bytes(device), target, layout,
                    tuning_start=layout.resource_start, tuning_end=layout.resource_end,
                )


class FakeHardwareTests(unittest.TestCase):
    def test_progress_stamps_multiline_and_fragmented_output(self):
        from misp.hardware_log import ProgressLog, Tee, message_text

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "progress.log"
            with ProgressLog(path) as log:
                log.write("[job] extract\n[status] ")
                log.write("ready\n")
                with Tee(log) as tee:
                    print("Reading flash", "(1/2)", file=tee, flush=True)
                log.write("[error] disconnected\n")
                log.write("[status] stopped\n")
                lines = path.read_text(encoding="utf-8").splitlines()
            for line in lines:
                self.assertRegex(line, r"^\[\d\d:\d\d:\d\d\.\d{3}\] ")
            self.assertEqual([message_text(line) for line in lines], [
                "[job] extract", "[status] ready", "Reading flash (1/2)",
                "[error] disconnected", "[status] stopped",
            ])
            self.assertEqual(hardware_helper._last_error("\n".join(lines)), "[error] disconnected")
            self.assertEqual(hardware_helper._last_error("[error] legacy"), "[error] legacy")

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
            from misp import snapshots
            library = Path(temp) / "history"
            finished = hardware_jobs.extract_finish(job_path, library)
            repeated = hardware_jobs.extract_finish(job_path, library)
            self.assertTrue(finished["snapshotSaved"])
            self.assertEqual(finished["snapshotId"], repeated["snapshotId"])
            self.assertEqual([item["kind"] for item in snapshots.list_snapshots(library)], ["extract"])
            snapshots.clear_snapshots(root_dir=library)
            self.assertFalse(hardware_jobs.extract_finish(job_path, library)["snapshotSaved"])
            self.assertEqual(finished["baseline"]["sha256"], firmware._sha256(STOCK.read_bytes()))
            self.assertEqual(Path(finished["baseline"]["path"]), firmware_path)
            self.assertEqual(list(Path(temp).resolve().glob("*.bin")), [firmware_path])
            self.assertRegex(firmware_path.name, r"^misp-firmware-\d{8}-\d{6}-[a-f0-9]{8}\.bin$")
            self.assertEqual(len(finished["document"]["topology"]["nodes"]), 141)
            self.assertEqual(finished["document"]["name"], firmware_path.stem)
            self.assertTrue(Path(finished["streamPath"]).is_file())
            progress = hardware_jobs.read_progress(str(job_path))
            self.assertTrue(progress["done"])
            self.assertTrue(any("Reading flash (1/2)" in line for line in progress["lines"]))
            for line in progress["lines"]:
                self.assertRegex(line, r"^\[\d\d:\d\d:\d\d\.\d{3}\] ")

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

    def test_studio_rejects_old_build_and_flash_operations(self):
        for op in ("build_flash", "build_sound_target", "flash_prepare", "flash_finish", "save_workspace_snapshot"):
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, "unknown operation"):
                dispatch({"op": op, "payload": {}})

    def test_helper_rejects_offline_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "job.json"
            path.write_text(json.dumps({"op": "flash", "version": 1}))
            result = hardware_helper.run_job(path, runner=lambda *_: self.fail("opened device"))
            self.assertFalse(result["success"])
            self.assertIn("unsupported", result["error"])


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
            report = offline_artifacts.build_flash(loaded["baseline"]["path"], doc, temp)
            self.assertTrue(report["verified"])
            self.assertTrue(report["roundtrip"])
            self.assertEqual([s["offset"] for s in report["sectors"]], [0x119000, 0x11C000])
            verified = offline_artifacts.validate_plan_files(report["planPath"])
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
        target, _ = firmware.build_device_sound_target(CHINA_BACKUP.read_bytes(), doc)
        self.assertEqual(target, CHINA_BACKUP.read_bytes())


if __name__ == "__main__":
    unittest.main()
