"""Offline tests for the independent sound flash module.

Uses the REAL unchanged ``tools.windows_uboot.flash_sectors`` / ``read_flash``
against an in-memory FakeLoader — no hardware, serial or USB access.
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools.firmware_layout import detect_image_layout

from misp import sound_flash

STOCK_DUMP = Path(__file__).resolve().parents[1] / "reference" / "dumps" / "xiaomi_sound_party_stock_dump1.bin"
STOCK_IMAGE = STOCK_DUMP.read_bytes()
STOCK_INFO = detect_image_layout(STOCK_IMAGE)
STOCK_LAYOUT = STOCK_INFO.layout
SOUND_SECTORS = sound_flash.sectors_for_layout(STOCK_LAYOUT)
CHINA_DUMP = STOCK_DUMP.parents[2] / "builds" / "china-backup" / "backup1.bin"


class FakeLoaderDev:
    def __init__(self) -> None:
        self.residue = 0


class FakeLoader:
    """In-memory SPI NOR stand-in compatible with windows_uboot helpers."""

    def __init__(self, flash: bytes, fail_erase_at: int | None = None, corrupt_readback_at: int | None = None):
        self.data = bytearray(flash)
        self.dev = FakeLoaderDev()
        self.erase_calls: list[int] = []
        self.fail_erase_at = fail_erase_at
        self.corrupt_sector: int | None = corrupt_readback_at
        self.written_sectors: set[int] = set()
        self.reset_calls = 0

    def flash_read(self, offset: int, size: int) -> bytes:
        out = bytes(self.data[offset : offset + size])
        if self.corrupt_sector is not None and self.corrupt_sector in self.written_sectors:
            out = bytes([out[0] ^ 0xFF]) + out[1:]
        return out

    def flash_erase_sector(self, offset: int) -> None:
        if self.fail_erase_at is not None and offset == self.fail_erase_at:
            raise RuntimeError("simulated erase failure")
        self.erase_calls.append(offset)
        self.data[offset : offset + 4096] = b"\xff" * 4096

    def flash_write(self, offset: int, payload: bytes) -> None:
        self.data[offset : offset + len(payload)] = payload
        self.written_sectors.add(offset & ~0xFFF)
        self.dev.residue = 0


class SoundFlashPureTests(unittest.TestCase):
    def test_detected_sectors_and_bounds(self):
        self.assertEqual(STOCK_LAYOUT.stream_entry_end - STOCK_LAYOUT.stream_entry_start, 32 + 19689)
        self.assertEqual(len(SOUND_SECTORS), 6)
        self.assertEqual(list(SOUND_SECTORS), [0x119000, 0x11A000, 0x11B000, 0x11C000, 0x11D000, 0x11E000])
        for off in SOUND_SECTORS:
            self.assertLessEqual(STOCK_LAYOUT.resource_start, STOCK_LAYOUT.stream_entry_start)
            self.assertLessEqual(STOCK_LAYOUT.stream_entry_end, STOCK_LAYOUT.resource_end)
            self.assertLessEqual(off, STOCK_LAYOUT.stream_entry_end - 1)
            self.assertGreaterEqual(off + 4096, STOCK_LAYOUT.stream_entry_start)
            self.assertNotIn(off, (0x123000, 0x124000), "never touches VM/settings sectors 291/292")

    def test_entry_only_patch_preserves_non_entry_sector_bytes(self):
        before = {off: bytes([0xAA]) * 4096 for off in SOUND_SECTORS}
        target = bytes([0x55]) * sound_flash.IMAGE_SIZE
        tuples = sound_flash.sector_write_tuples(before, target, STOCK_LAYOUT)
        self.assertEqual([t[0] for t in tuples], list(SOUND_SECTORS))
        for off, before_chunk, after_chunk in tuples:
            self.assertEqual(before_chunk, before[off])
            self.assertEqual(len(after_chunk), 4096)
            # Byte-by-byte equality outside the detected stream entry range.
            for i in range(4096):
                abs_pos = off + i
                if STOCK_LAYOUT.stream_entry_start <= abs_pos < STOCK_LAYOUT.stream_entry_end:
                    self.assertEqual(after_chunk[i], 0x55)
                else:
                    self.assertEqual(after_chunk[i], 0xAA, f"non-entry byte modified at {abs_pos:#x}")

    def test_rejects_non_fixed_sector_keys(self):
        before = {off: b"\0" * 4096 for off in SOUND_SECTORS}
        before[0x124000] = b"\0" * 4096  # attempt to add VM sector
        with self.assertRaises(ValueError):
            sound_flash.sector_write_tuples(before, b"\0" * sound_flash.IMAGE_SIZE, STOCK_LAYOUT)
        partial = {off: b"\0" * 4096 for off in SOUND_SECTORS[:-1]}
        with self.assertRaises(ValueError):
            sound_flash.sector_write_tuples(partial, b"\0" * sound_flash.IMAGE_SIZE, STOCK_LAYOUT)

class SoundFlashSessionTests(unittest.TestCase):
    def setUp(self):
        self._lock_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._lock_tmp.cleanup)
        self._lock_patch = patch.object(
            sound_flash, "_lock_path", return_value=Path(self._lock_tmp.name) / "helper.lock"
        )
        self._lock_patch.start()
        self.addCleanup(self._lock_patch.stop)

    def _apply_device_tuning(self, root, loader, document, *, restored=True):
        from misp import hardware_helper, hardware_jobs, worker

        @contextmanager
        def factory(progress):
            def reset():
                loader.reset_calls += 1

            yield SimpleNamespace(loader=loader, block_size=512, reset=reset)

        with patch.object(hardware_jobs, "_preflight_device"):
            job = worker.dispatch({"op": "sound_flash_prepare", "payload": {
                "document": document, "workRootDir": str(root / "jobs"),
            }})
        self.assertFalse((Path(job["jobDir"]) / "target.bin").exists())
        result = hardware_helper.run_sound_flash_job(
            Path(job["jobPath"]), session_factory=factory, normal_mode_check=lambda: restored,
        )
        lines = hardware_jobs.read_progress(job["jobPath"])["lines"]
        for line in lines:
            self.assertRegex(line, r"^\[\d\d:\d\d:\d\d\.\d{3}\] ")
        if result["success"]:
            self.assertTrue(any("Pre-reading sector" in line for line in lines))
            self.assertTrue(any("Requesting device reset" in line for line in lines))
        else:
            self.assertIn("[error]", lines[-1])
        return job, result

    def _assert_complete_tuning_round_trip(self, source, device_image):
        from misp import hardware_jobs, snapshots
        from misp.firmware import load_firmware
        from misp.stream_model import build_projection
        from tools.stream_tool import StreamFile

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            loader = FakeLoader(device_image)
            layout = detect_image_layout(device_image).layout
            original = load_firmware(source)["document"]
            edited = copy.deepcopy(original)
            eq_ids = [key for key, value in edited["configs"].items() if value["kind"] == "eq"]
            for index, key in enumerate(eq_ids[:2], start=1):
                edited["configs"][key]["value"]["global_gain"] += index

            job, result = self._apply_device_tuning(root, loader, edited)
            self.assertTrue(result["success"], result)
            self.assertGreater(len(loader.erase_calls), 0)
            self.assertLess(len(loader.erase_calls), len(sound_flash.sectors_for_layout(layout)))
            self.assertEqual(bytes(loader.data[:layout.stream_entry_start]), device_image[:layout.stream_entry_start])
            self.assertEqual(bytes(loader.data[layout.stream_entry_end:]), device_image[layout.stream_entry_end:])
            stream = detect_image_layout(bytes(loader.data)).stream
            applied, _ = build_projection(StreamFile(stream), "readback", stream)
            self.assertEqual(applied["configs"], edited["configs"])
            library = root / "snapshots"
            finished = hardware_jobs.sound_flash_finish(job["jobPath"], snapshots_root=library)
            self.assertTrue(finished["snapshotSaved"], finished)
            snapshot = snapshots.load_snapshot(finished["snapshotId"], root_dir=library)
            self.assertEqual(snapshot["document"]["configs"], edited["configs"])
            self.assertEqual((Path(job["jobDir"]) / "baseline.bin").read_bytes(), device_image)
            self.assertFalse(list(library.rglob("*.bin")))
            self.assertEqual(hardware_jobs.sound_flash_finish(job["jobPath"], library)["snapshotId"], finished["snapshotId"])

            loader.erase_calls.clear()
            job, result = self._apply_device_tuning(root, loader, edited)
            self.assertEqual(result["status"], "unchanged", result)
            self.assertEqual(loader.erase_calls, [])
            finished = hardware_jobs.sound_flash_finish(job["jobPath"], snapshots_root=library)
            self.assertEqual(finished["sectorCount"], 0)
            self.assertFalse(finished["snapshotSaved"])
            self.assertEqual(len(snapshots.list_snapshots(library)), 1)

            job, result = self._apply_device_tuning(root, loader, original)
            self.assertTrue(result["success"], result)
            self.assertGreater(len(loader.erase_calls), 0)
            restored = detect_image_layout(bytes(loader.data)).stream
            applied, _ = build_projection(StreamFile(restored), "restored", restored)
            self.assertEqual(applied["configs"], original["configs"])
            self.assertEqual(bytes(loader.data[:layout.stream_entry_start]), device_image[:layout.stream_entry_start])
            self.assertEqual(bytes(loader.data[layout.stream_entry_end:]), device_image[layout.stream_entry_end:])
            self.assertEqual(loader.reset_calls, 3)

    def test_device_tuning_restores_all_defaults_and_reapplying_is_zero_writes(self):
        self._assert_complete_tuning_round_trip(STOCK_DUMP, STOCK_IMAGE)

    @unittest.skipUnless(CHINA_DUMP.is_file(), "Local China firmware sample unavailable")
    def test_device_tuning_uses_connected_layout_in_both_directions(self):
        self._assert_complete_tuning_round_trip(CHINA_DUMP, STOCK_IMAGE)
        self._assert_complete_tuning_round_trip(STOCK_DUMP, CHINA_DUMP.read_bytes())

    def test_device_tuning_refuses_mismatched_configuration_before_erase(self):
        from misp.firmware import load_firmware

        with tempfile.TemporaryDirectory() as td:
            doc = load_firmware(STOCK_DUMP)["document"]
            next(iter(doc["topology"]["pipelines"]))["name"] = "different pipeline"
            loader = FakeLoader(STOCK_IMAGE)
            _, result = self._apply_device_tuning(Path(td), loader, doc)
            self.assertFalse(result["success"], result)
            self.assertIn("configuration layout", result["error"])
            self.assertEqual(loader.erase_calls, [])

    def test_reject_legacy_job_and_tampered_request_before_session(self):
        from misp import firmware, hardware_helper, hardware_jobs

        with tempfile.TemporaryDirectory() as td, patch.object(hardware_jobs, "_preflight_device"):
            doc = firmware.load_firmware(STOCK_DUMP)["document"]
            for version in (3, 2):
                prepared = hardware_jobs.prepare_device_tuning(doc, td)
                path = Path(prepared["jobPath"])
                self.assertFalse(hardware_jobs.read_progress(path)["done"])
                (path.parent / "requested-tuning.json").write_bytes(b"{}")
                job = json.loads(path.read_bytes())
                job["version"] = version
                path.write_text(json.dumps(job))
                result = hardware_helper.run_sound_flash_job(path, session_factory=lambda _: self.fail("opened"))
                self.assertFalse(result["success"])
                self.assertIn("unsupported" if version == 2 else "confirmed tuning", result["error"])

    def test_relaunch_preserves_incident_records(self):
        from misp import hardware_helper

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in ("progress.log", "result.json"):
                (root / name).write_bytes(b"previous attempt")
            (root / "job.json").write_text('{"op":"sound_flash","version":2}')
            with self.assertRaisesRegex(hardware_helper.JobError, "already ran"):
                hardware_helper.run_sound_flash_job(root / "job.json", session_factory=lambda _: self.fail("opened"))
            for name in ("progress.log", "result.json"):
                self.assertEqual((root / name).read_bytes(), b"previous attempt")

    def test_write_errors_stop_without_reset_or_retry(self):
        from misp import firmware

        doc = firmware.load_firmware(STOCK_DUMP)["document"]
        eq = next(c for c in doc["configs"].values() if c["kind"] == "eq")
        eq["value"]["global_gain"] += 1
        for fault in ("fail_erase_at", "corrupt_readback_at"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as td:
                loader = FakeLoader(STOCK_IMAGE, **{fault: SOUND_SECTORS[0]})
                _, result = self._apply_device_tuning(Path(td), loader, doc)
                self.assertFalse(result["success"])
                self.assertEqual(loader.reset_calls, 0)
                self.assertEqual(len(loader.erase_calls), int(fault == "corrupt_readback_at"))

    def test_cross_region_incident_from_portable_json(self):
        # Reproduce the two EQ edits from the cross-layout incident without the
        # user's firmware, job directory or any external China dump.
        from misp import firmware, hardware_jobs, snapshots, worker

        doc = firmware.load_firmware(STOCK_DUMP)["document"]
        doc["device"]["sourceSha256"] = "a" * 64
        high = doc["configs"]["eq-737b-74-0"]["value"]["bands"]
        high[0].update(freq=12092, gain_db=0.8)
        high[1].update(freq=14335, gain_db=-1.1, q=1.45)
        high[9].update(freq=14436, iir_type=1)
        low = doc["configs"]["eq-737b-83-1"]["value"]
        low["global_gain"] = -1.4
        low["bands"][0].update(freq=88, gain_db=-2.9, q=1.84)
        low["bands"][4].update(gain_db=5.7, q=2.58)
        low["bands"][5].update(freq=153, gain_db=-2.8, q=2.31)
        low["bands"][6].update(freq=214, gain_db=-1.2)

        loader = FakeLoader(STOCK_IMAGE)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = str(root / "preset.json")
            worker.write_project(project, doc)
            job, result = self._apply_device_tuning(root, loader, worker.read_project(project), restored=False)
            self.assertEqual(result["offsets"], [0x119000, 0x11B000, 0x11C000])
            actual = bytes(loader.data)
            self.assertEqual(detect_image_layout(actual).layout, STOCK_LAYOUT)
            self.assertEqual(actual[:0x119641], STOCK_IMAGE[:0x119641])
            self.assertEqual(actual[0x11E34A:], STOCK_IMAGE[0x11E34A:])
            self.assertEqual(sum(a != b for a, b in zip(actual, STOCK_IMAGE)), 60)
            library = root / "history"
            finished = hardware_jobs.sound_flash_finish(job["jobPath"], library)
            self.assertFalse(finished["normalModeRestored"])
            self.assertTrue(finished["warnings"])
            saved = snapshots.load_snapshot(finished["snapshotId"], library)
            self.assertEqual(saved["document"]["configs"], doc["configs"])
            self.assertEqual(worker.read_project(project), doc)

    def test_runtime_state_preserved_and_tampered_capture_rejected(self):
        from misp import firmware, hardware_jobs

        doc = firmware.load_firmware(STOCK_DUMP)["document"]
        eq = next(c for c in doc["configs"].values() if c["kind"] == "eq")
        eq["value"]["global_gain"] += 1
        loader = FakeLoader(STOCK_IMAGE)
        loader.data[0x124000] ^= 1
        with tempfile.TemporaryDirectory() as td:
            job, result = self._apply_device_tuning(Path(td), loader, doc)
            self.assertTrue(result["success"], result)
            self.assertEqual(loader.data[0x124000], STOCK_IMAGE[0x124000] ^ 1)
            captures = Path(job["jobDir"]) / "sound-captures"
            next(captures.glob("readback-*.bin")).write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "verification failed"):
                hardware_jobs.sound_flash_finish(job["jobPath"], Path(td) / "library")


if __name__ == "__main__":
    unittest.main()
