"""Offline tests for the independent sound flash module.

Uses the REAL unchanged ``tools.windows_uboot.flash_sectors`` / ``read_flash``
against an in-memory FakeLoader — no hardware, serial or USB access.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from tools import windows_uboot
from tools.build_stream_patch import build_full_image
from tools.firmware_layout import detect_image_layout

from misp import sound_flash

STOCK_DUMP = Path(__file__).resolve().parents[1] / "reference" / "dumps" / "xiaomi_sound_party_stock_dump1.bin"
STOCK_IMAGE = STOCK_DUMP.read_bytes()
STOCK_INFO = detect_image_layout(STOCK_IMAGE)
STOCK_LAYOUT = STOCK_INFO.layout
SOUND_SECTORS = sound_flash.sectors_for_layout(STOCK_LAYOUT)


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

    def test_target_builds_fixed_layout_for_real_stock(self):
        stock = Path("reference/dumps/xiaomi_sound_party_stock_dump1.bin").resolve()
        if not stock.is_file():
            self.skipTest("stock 2 MiB dump not available")
        from misp import firmware

        stream = firmware.load_firmware(str(stock))["document"]
        with tempfile.TemporaryDirectory() as temp:
            built = firmware.build_sound_target(str(stock), stream, temp)
            target = Path(built["targetImagePath"]).read_bytes()
            # Extract embedded stream from the complete target image and verify layout.
            from tools.build_tuning import extract_stock_stream_bytes
            from tools.stream_tool import StreamFile

            embedded = extract_stock_stream_bytes(target)
            self.assertEqual(embedded, Path(built["targetStreamPath"]).read_bytes())
            target_stream = firmware.load_stream(built["targetStreamPath"])
            self.assertEqual(target_stream["device"]["sourceSha256"], built["sourceStreamSha256"])
            self.assertEqual(len(target), sound_flash.IMAGE_SIZE)
            self.assertIsNotNone(StreamFile(embedded).validate())


class SoundFlashSessionTests(unittest.TestCase):
    def setUp(self):
        self._lock_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._lock_tmp.cleanup)
        self._lock_patch = patch.object(
            sound_flash, "_lock_path", return_value=Path(self._lock_tmp.name) / "helper.lock"
        )
        self._lock_patch.start()
        self.addCleanup(self._lock_patch.stop)

    def _make_env(self, temp_dir: Path):
        # Start from a real, structurally valid international image and change
        # bytes inside the stream entry so every sound sector differs.
        before_flash = bytearray(STOCK_IMAGE)
        before_flash[0x124000:0x124100] = b"\x11" * 256
        target_stream = bytearray(STOCK_INFO.stream)
        data_start = STOCK_LAYOUT.stream_entry_start + 32
        for i, off in enumerate(SOUND_SECTORS):
            lo = max(off, data_start)
            hi = min(off + 4096, STOCK_LAYOUT.stream_entry_end)
            pos = (lo + hi) // 2 - data_start
            target_stream[pos:pos + 8] = bytes([0x30 + i]) * 8
        target_bytes = build_full_image(STOCK_IMAGE, bytes(target_stream))
        target_sha = sound_flash.sha256_hex(target_bytes)
        loader = FakeLoader(bytes(before_flash))
        resets: list[int] = []

        class Session:
            def __init__(self, ld):
                self.loader = ld
                self.block_size = 512

            def reset(self):
                self.loader.reset_calls += 1
                resets.append(1)

        @contextmanager
        def factory(progress):
            yield Session(loader)

        job_dir = temp_dir / "job"
        job_dir.mkdir()
        progress_path = job_dir / "progress.log"
        return target_bytes, target_sha, loader, resets, factory, job_dir, progress_path

    def test_happy_path_uses_real_flash_sectors_and_writes_only_6_sectors(self):
        with tempfile.TemporaryDirectory() as td:
            target, tsha, loader, resets, factory, job_dir, ppath = self._make_env(Path(td))
            with ppath.open("w", encoding="utf-8") as progress:
                result = sound_flash.run_sound_flash_session(
                    job_dir,
                    target,
                    tsha,
                    "job-abc",
                    progress,
                    session_factory=factory,
                    normal_mode_check=lambda: True,
                )
            self.assertTrue(result["success"], result)
            self.assertEqual(result["status"], "written")
            self.assertEqual(result["jobId"], "job-abc")
            self.assertEqual(result["offsets"], list(SOUND_SECTORS))
            # Exactly the detected sectors erased once each; VM sector 0x124000 NOT erased.
            self.assertEqual(loader.erase_calls, list(SOUND_SECTORS))
            self.assertNotIn(0x124000, loader.erase_calls)
            # VM byte change between device and target must NOT be written.
            self.assertEqual(loader.data[0x124000:0x124100], b"\x11" * 256)
            # Resets exactly once after writes.
            self.assertEqual(len(resets), 1)
            self.assertEqual(loader.reset_calls, 1)

            captures = job_dir / "sound-captures"
            for off in SOUND_SECTORS:
                back = (captures / f"readback-{off:06x}.bin").read_bytes()
                self.assertEqual(len(back), 4096)
            # Reconstruct full stream entry region equals target's entry bytes.
            entry_got = bytearray()
            for off in SOUND_SECTORS:
                s = loader.data[off : off + 4096]
                ov_s, ov_e = max(off, STOCK_LAYOUT.stream_entry_start), min(off + 4096, STOCK_LAYOUT.stream_entry_end)
                entry_got.extend(s[ov_s - off : ov_e - off])
            self.assertEqual(bytes(entry_got), target[STOCK_LAYOUT.stream_entry_start : STOCK_LAYOUT.stream_entry_end])
            log = ppath.read_text(encoding="utf-8")
            self.assertIn(sound_flash.PASS_MARKER, log)

    def test_write_failure_stops_without_retry_and_without_reset(self):
        with tempfile.TemporaryDirectory() as td:
            target, tsha, loader, resets, factory, job_dir, ppath = self._make_env(Path(td))
            loader.fail_erase_at = SOUND_SECTORS[2]
            with ppath.open("w", encoding="utf-8") as progress:
                result = sound_flash.run_sound_flash_session(
                    job_dir, target, tsha, "job-fail", progress,
                    session_factory=factory, normal_mode_check=lambda: True,
                )
            self.assertFalse(result["success"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["exitCode"], 1)
            # Erased sector 0 and 1 succeeded before failure at sector 2; sector 2 raised once (no retry).
            self.assertEqual(loader.erase_calls[:2], list(SOUND_SECTORS[:2]))
            self.assertEqual(loader.erase_calls.count(SOUND_SECTORS[2]), 0, "erase raised before appending")
            self.assertEqual(len(resets), 0, "no reset on mid-write failure (matches verified CLI)")
            saved = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["jobId"], "job-fail")
            self.assertFalse(saved["success"])
            self.assertNotIn(sound_flash.PASS_MARKER, ppath.read_text(encoding="utf-8"))

    def test_readback_mismatch_fails_without_pass_and_without_reset(self):
        with tempfile.TemporaryDirectory() as td:
            target, tsha, loader, resets, factory, job_dir, ppath = self._make_env(Path(td))
            # Corrupt readback of second sector after it has been written; baseline
            # pre-read happens before any write so it still passes.
            loader.corrupt_sector = SOUND_SECTORS[1]
            with ppath.open("w", encoding="utf-8") as progress:
                result = sound_flash.run_sound_flash_session(
                    job_dir, target, tsha, "job-rb", progress,
                    session_factory=factory, normal_mode_check=lambda: True,
                )
            self.assertFalse(result["success"])
            self.assertEqual(len(resets), 0)
            self.assertNotIn(sound_flash.PASS_MARKER, ppath.read_text(encoding="utf-8"))

    def test_tampered_target_hash_rejected_before_opening_session(self):
        with tempfile.TemporaryDirectory() as td:
            target, _tsha, _loader, resets, factory, job_dir, ppath = self._make_env(Path(td))
            called = []

            @contextmanager
            def spy_factory(progress):
                called.append(1)
                yield from factory(progress)

            with ppath.open("w", encoding="utf-8") as progress:
                result = sound_flash.run_sound_flash_session(
                    job_dir, target, "0" * 64, "job-t", progress,
                    session_factory=spy_factory, normal_mode_check=lambda: True,
                )
            self.assertFalse(result["success"])
            self.assertEqual(called, [], "device session must not open on hash mismatch")
            self.assertEqual(resets, [])


@unittest.skipUnless(STOCK_DUMP.is_file(), "stock 2 MiB dump not available")
class SoundFlashJobIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._lock_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._lock_tmp.cleanup)
        p = patch.object(sound_flash, "_lock_path", return_value=Path(self._lock_tmp.name) / "helper.lock")
        p.start()
        self.addCleanup(p.stop)

    def _edited_doc(self):
        from misp import firmware

        doc = firmware.load_firmware(str(STOCK_DUMP))["document"]
        for node in doc["topology"]["nodes"]:
            if node["protocolName"] == "EQ75Media":
                cid = node["config"]["standard"]
                doc["configs"][cid]["value"]["global_gain"] = float(doc["configs"][cid]["value"]["global_gain"]) + 1.5
            if node["protocolName"] == "VBassMedia":
                cid = node["config"]["standard"]
                doc["configs"][cid]["value"]["is_bypass"] = 0
                doc["configs"][cid]["value"]["ratio"] = 55
        return doc

    def _fake_factory_for_loader(self, loader: FakeLoader):
        resets = []

        class Session:
            def __init__(self):
                self.loader = loader
                self.block_size = 512

            def reset(self_inner):
                loader.reset_calls += 1
                resets.append(1)

        @contextmanager
        def factory(progress):
            yield Session()

        return factory, resets

    def test_end_to_end_job_saves_snapshot_once_and_flashes_any_prior_device_state(self):
        from misp import firmware, hardware_helper, hardware_jobs, snapshots

        doc = self._edited_doc()
        stock_bytes = STOCK_DUMP.read_bytes()
        # Simulate device currently holding a DIFFERENT modified version (not stock).
        device_prior = bytearray(stock_bytes)
        for off in SOUND_SECTORS:
            device_prior[off + 200 : off + 260] = b"\x99" * 60
        device_prior[0x123000 : 0x123100] = b"\x77" * 256  # device VM settings differ; must never be touched

        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            built = firmware.build_sound_target(str(STOCK_DUMP), doc, temp / "build")
            snaps_root = temp / "snaps"
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True}):
                prepared = hardware_jobs.sound_flash_prepare(
                    built["targetImagePath"],
                    built["targetSha256"],
                    built["baselinePath"],
                    doc,
                    work_root_dir=temp / "jobs",
                )
            loader = FakeLoader(bytes(device_prior))
            factory, resets = self._fake_factory_for_loader(loader)
            result = hardware_helper.run_sound_flash_job(
                Path(prepared["jobPath"]), session_factory=factory, normal_mode_check=lambda: True
            )
            self.assertTrue(result["success"], result)
            self.assertEqual(loader.erase_calls, list(SOUND_SECTORS))
            self.assertEqual(len(resets), 1)
            # Device VM settings remained exactly what device had before.
            self.assertEqual(loader.data[0x123000:0x123100], b"\x77" * 256)

            finished = hardware_jobs.sound_flash_finish(prepared["jobPath"], snapshots_root=snaps_root)
            self.assertTrue(finished["verified"])
            self.assertTrue(finished["snapshotSaved"])
            self.assertEqual(finished["sectorCount"], 6)
            sid = finished["snapshotId"]
            self.assertIsInstance(sid, str)

            loaded = snapshots.load_snapshot(sid, root_dir=snaps_root)
            self.assertEqual(loaded["meta"]["targetSha256"], built["targetSha256"])
            self.assertEqual(loaded["document"]["device"]["sourceSha256"], doc["device"]["sourceSha256"])
            self.assertTrue(Path(loaded["paths"]["baselineImage"]).is_file())
            self.assertTrue(Path(loaded["paths"]["targetImage"]).is_file())
            self.assertTrue(Path(loaded["paths"]["sourceStream"]).is_file())

            # Repeated finish for the SAME job does not duplicate the snapshot.
            finished2 = hardware_jobs.sound_flash_finish(prepared["jobPath"], snapshots_root=snaps_root)
            self.assertEqual(finished2["snapshotId"], sid)
            self.assertEqual(len(snapshots.list_snapshots(root_dir=snaps_root)), 1)

    def test_zero_diff_workspace_target_can_build_and_already_matching_device_succeeds(self):
        from misp import firmware, hardware_helper, hardware_jobs

        doc = firmware.load_firmware(str(STOCK_DUMP))["document"]
        stock_bytes = STOCK_DUMP.read_bytes()
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            built = firmware.build_sound_target(str(STOCK_DUMP), doc, temp / "build")
            self.assertEqual(built["changedStreamBytes"], 0, "zero sound diff target still builds full image")
            snaps_root = temp / "snaps"
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True}):
                prepared = hardware_jobs.sound_flash_prepare(
                    built["targetImagePath"],
                    built["targetSha256"],
                    built["baselinePath"],
                    doc,
                    work_root_dir=temp / "jobs",
                )
            loader = FakeLoader(stock_bytes)  # device already equals target in sound sectors
            factory, _ = self._fake_factory_for_loader(loader)
            result = hardware_helper.run_sound_flash_job(
                Path(prepared["jobPath"]), session_factory=factory, normal_mode_check=lambda: True
            )
            self.assertTrue(result["success"], result)
            finished = hardware_jobs.sound_flash_finish(prepared["jobPath"], snapshots_root=snaps_root)
            self.assertTrue(finished["verified"])
            self.assertTrue(finished["snapshotSaved"])

    def test_prepare_rejects_tampered_target_and_live_helper_process(self):
        from misp import firmware, hardware_jobs

        doc = self._edited_doc()
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            built = firmware.build_sound_target(str(STOCK_DUMP), doc, temp / "build")
            target_path = Path(built["targetImagePath"])

            # 1. Live helper lock blocks prepare even with valid target.
            with patch.object(sound_flash, "has_running_sound_flash_helper", return_value=4321):
                with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True}):
                    with self.assertRaisesRegex(ValueError, "still running"):
                        hardware_jobs.sound_flash_prepare(
                            str(target_path), built["targetSha256"], built["baselinePath"], doc, work_root_dir=temp / "jobs"
                        )

            # 2. Tampered target hash rejected (no job dir created).
            jobs_dir = temp / "jobs"
            before_jobs = list(jobs_dir.iterdir()) if jobs_dir.exists() else []
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True}):
                with self.assertRaisesRegex(ValueError, "hash mismatch"):
                    hardware_jobs.sound_flash_prepare(
                        str(target_path), "0" * 64, built["baselinePath"], doc, work_root_dir=temp / "jobs"
                    )
            after_jobs = list(jobs_dir.iterdir()) if jobs_dir.exists() else []
            self.assertEqual(len(after_jobs), len(before_jobs))

    def test_finish_rejects_mismatched_jobId_and_missing_pass(self):
        from misp import firmware, hardware_helper, hardware_jobs

        doc = self._edited_doc()
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            built = firmware.build_sound_target(str(STOCK_DUMP), doc, temp / "build")
            snaps_root = temp / "snaps"
            with patch.object(hardware_jobs, "_preflight_device", return_value={"ok": True}):
                prepared = hardware_jobs.sound_flash_prepare(
                    built["targetImagePath"], built["targetSha256"], built["baselinePath"], doc, work_root_dir=temp / "jobs"
                )
            job_dir = Path(prepared["jobDir"])
            loader = FakeLoader(STOCK_DUMP.read_bytes())
            factory, _ = self._fake_factory_for_loader(loader)
            hardware_helper.run_sound_flash_job(
                Path(prepared["jobPath"]), session_factory=factory, normal_mode_check=lambda: True
            )

            # Wrong jobId in result.json -> rejected
            res_path = job_dir / "result.json"
            orig = res_path.read_text(encoding="utf-8")
            bad = json.loads(orig)
            bad["jobId"] = "other-job"
            res_path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "jobId"):
                hardware_jobs.sound_flash_finish(prepared["jobPath"], snapshots_root=snaps_root)
            self.assertFalse((snaps_root).exists() and snapshots_has_entries(snaps_root))

            # Restore result but strip PASS marker from progress log -> rejected
            res_path.write_text(orig, encoding="utf-8")
            p_path = job_dir / "progress.log"
            p_orig = p_path.read_text(encoding="utf-8")
            p_path.write_text(p_orig.replace(sound_flash.PASS_MARKER, "NO-PASS"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "PASS"):
                hardware_jobs.sound_flash_finish(prepared["jobPath"], snapshots_root=snaps_root)


def snapshots_has_entries(root: Path) -> bool:
    return any(p.is_dir() and p.name.startswith("s-") for p in root.iterdir())


if __name__ == "__main__":
    unittest.main()
