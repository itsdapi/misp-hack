"""Tests for the local-disk snapshot library (misp.snapshots).

Every test runs against a temporary directory. Synthetic 2 MiB images and a
synthetic 19,689-byte source stream keep the suite independent of real
firmware samples; one optional integration test uses a real image when it is
present in the repository.
"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from misp import snapshots

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_IMAGE = REPO_ROOT / "builds" / "xiaomi_sound_party_bass_poc.bin"
IMAGE_SIZE = 2 * 1024 * 1024
STREAM_SIZE = 19689
SUMMARY_KEYS = {
    "id",
    "kind",
    "createdAt",
    "note",
    "baselineSha256",
    "targetSha256",
    "sourceStreamSha256",
    "model",
    "dirPath",
    "valid",
}
MANIFEST_KEYS = {
    "version",
    "id",
    "kind",
    "createdAt",
    "baselineSha256",
    "targetSha256",
    "sourceStreamSha256",
    "model",
    "profileId",
}


def _image(seed: int) -> bytes:
    data = bytearray(bytes(range(256)) * (IMAGE_SIZE // 256))
    for block in range(0, IMAGE_SIZE, 65536):
        data[block] = (seed + block // 65536) & 0xFF
    return bytes(data)


def _stream(tag: bytes) -> bytes:
    seed = hashlib.sha256(tag).digest()
    out = bytearray()
    counter = 0
    while len(out) < STREAM_SIZE:
        out.extend(hashlib.sha256(seed + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(out[:STREAM_SIZE])


def _document(
    stream: bytes,
    *,
    model: str = "Xiaomi Sound Party",
    profile_id="jl701n-sound-party",
) -> dict:
    device = {"model": model, "sourceSha256": hashlib.sha256(stream).hexdigest()}
    if profile_id is not None:
        device["profileId"] = profile_id
    return {
        "format": "misp-document",
        "version": 2,
        "name": "snapshot-test",
        "device": device,
    }


class LibraryRootTests(unittest.TestCase):
    def test_explicit_root_wins_over_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            explicit = Path(tmp) / "explicit"
            env_dir = Path(tmp) / "env"
            with mock.patch.dict(os.environ, {"MISP_SNAPSHOT_DIR": str(env_dir)}):
                root = snapshots.get_library_root(explicit)
            self.assertEqual(root, explicit)
            self.assertTrue(explicit.is_dir())
            self.assertFalse(env_dir.exists())

    def test_environment_root_used_without_argument(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_dir = Path(tmp) / "env-snapshots"
            with mock.patch.dict(os.environ, {"MISP_SNAPSHOT_DIR": str(env_dir)}):
                root = snapshots.get_library_root()
            self.assertEqual(root, env_dir)
            self.assertTrue(env_dir.is_dir())

    def test_root_is_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "deep" / "nested" / "snapshots"
            self.assertFalse(root.exists())
            returned = snapshots.get_library_root(root)
            self.assertEqual(returned, root)
            self.assertTrue(root.is_dir())


class SnapshotTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "snapshots"
        self.baseline = _image(1)
        self.target = _image(2)
        self.stream = _stream(b"baseline-one")
        self.document = _document(self.stream)
        self._streams = {hashlib.sha256(self.baseline).hexdigest(): self.stream}
        patcher = mock.patch.object(snapshots, "_extract_source_stream", self._fake_extract)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _fake_extract(self, image):
        key = hashlib.sha256(image).hexdigest()
        try:
            return self._streams[key]
        except KeyError:
            raise ValueError("no synthetic stream registered for this image") from None

    def _save(self, **overrides):
        kwargs = {
            "target_image": self.target,
            "baseline_image": self.baseline,
            "document": self.document,
            "kind": "flash",
            "root_dir": self.root,
        }
        kwargs.update(overrides)
        return snapshots.save_snapshot(**kwargs)

    def _snapshot_dirs(self):
        if not self.root.is_dir():
            return []
        return sorted(
            path
            for path in self.root.iterdir()
            if path.is_dir() and path.name.startswith("s-")
        )


class SaveListLoadTests(SnapshotTestCase):
    def test_roundtrip(self):
        summary = self._save(kind="flash", note="first snapshot")
        self.assertFalse(summary["alreadyExisted"])
        self.assertEqual(set(summary), SUMMARY_KEYS | {"alreadyExisted"})
        self.assertTrue(summary["valid"])
        self.assertEqual(summary["kind"], "flash")
        self.assertEqual(summary["model"], "Xiaomi Sound Party")
        self.assertEqual(summary["note"], "first snapshot")
        self.assertRegex(summary["id"], r"^s-\d{8}-\d{6}-[0-9a-f]{8}$")

        dir_path = Path(summary["dirPath"])
        self.assertEqual(dir_path.name, summary["id"])
        for name in (
            "firmware.bin",
            "baseline.bin",
            "source-stream.bin",
            "document.json",
            "manifest.json",
            "metadata.json",
        ):
            self.assertTrue((dir_path / name).is_file(), name)

        manifest = json.loads((dir_path / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(set(manifest), MANIFEST_KEYS)
        self.assertEqual(manifest["version"], 1)
        self.assertEqual(manifest["id"], summary["id"])
        self.assertEqual(manifest["kind"], "flash")
        self.assertEqual(manifest["profileId"], "jl701n-sound-party")
        self.assertEqual(manifest["baselineSha256"], hashlib.sha256(self.baseline).hexdigest())
        self.assertEqual(manifest["targetSha256"], hashlib.sha256(self.target).hexdigest())
        self.assertEqual(manifest["sourceStreamSha256"], hashlib.sha256(self.stream).hexdigest())
        self.assertIsInstance(manifest["createdAt"], int)
        self.assertEqual((dir_path / "firmware.bin").read_bytes(), self.target)
        self.assertEqual((dir_path / "baseline.bin").read_bytes(), self.baseline)
        self.assertEqual((dir_path / "source-stream.bin").read_bytes(), self.stream)
        self.assertEqual(
            json.loads((dir_path / "document.json").read_text(encoding="utf-8")),
            self.document,
        )

        listed = snapshots.list_snapshots(root_dir=self.root)
        self.assertEqual(len(listed), 1)
        self.assertEqual(set(listed[0]), SUMMARY_KEYS)
        self.assertEqual(listed[0]["id"], summary["id"])
        self.assertEqual(listed[0]["note"], "first snapshot")

        loaded = snapshots.load_snapshot(summary["id"], root_dir=self.root)
        self.assertEqual(set(loaded), {"meta", "document", "paths"})
        self.assertEqual(loaded["document"], self.document)
        self.assertEqual(loaded["meta"]["id"], summary["id"])
        self.assertEqual(loaded["meta"]["note"], "first snapshot")
        self.assertTrue(loaded["meta"]["valid"])
        self.assertEqual(Path(loaded["paths"]["baselineImage"]).read_bytes(), self.baseline)
        self.assertEqual(Path(loaded["paths"]["targetImage"]).read_bytes(), self.target)
        self.assertEqual(Path(loaded["paths"]["sourceStream"]).read_bytes(), self.stream)

    def test_profile_id_missing_becomes_null(self):
        document = _document(self.stream, profile_id=None)
        summary = self._save(kind="flash", document=document)
        manifest = json.loads(
            (Path(summary["dirPath"]) / "manifest.json").read_text(encoding="utf-8")
        )
        self.assertIsNone(manifest["profileId"])

    def test_save_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            self._save(kind="other")
        with self.assertRaises(ValueError):
            self._save(target_image=self.target[:-1])
        with self.assertRaises(ValueError):
            self._save(baseline_image=b"short")
        with self.assertRaises(ValueError):
            self._save(document={"device": {"sourceSha256": "abc", "model": "m"}})
        with self.assertRaises(ValueError):
            self._save(document={"device": {"sourceSha256": hashlib.sha256(self.stream).hexdigest()}})
        with self.assertRaises(ValueError):
            self._save(document="not a document")
        self.assertEqual(self._snapshot_dirs(), [])

    def test_stream_hash_mismatch_fails_before_root_creation(self):
        # Register a stream whose hash does not match the document's sourceSha256.
        mismatch_stream = _stream(b"something-else")
        self._streams[hashlib.sha256(self.baseline).hexdigest()] = mismatch_stream
        with self.assertRaises(ValueError):
            self._save(kind="flash")
        self.assertFalse(self.root.exists())

    def test_initial_is_idempotent_for_same_baseline(self):
        first = self._save(kind="initial")
        second = self._save(kind="initial")
        self.assertFalse(first["alreadyExisted"])
        self.assertTrue(second["alreadyExisted"])
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self._snapshot_dirs()), 1)

    def test_identical_target_and_baseline_use_one_image(self):
        saved = self._save(kind="initial", target_image=self.baseline)
        directory = Path(saved["dirPath"])
        self.assertFalse((directory / "baseline.bin").exists())
        loaded = snapshots.load_snapshot(saved["id"], root_dir=self.root)
        self.assertEqual(loaded["paths"]["baselineImage"], loaded["paths"]["targetImage"])
        self.assertEqual(Path(loaded["paths"]["targetImage"]).read_bytes(), self.baseline)

    def test_initial_with_new_baseline_creates_new_snapshot(self):
        first = self._save(kind="initial")
        other_baseline = _image(7)
        other_stream = _stream(b"baseline-seven")
        self._streams[hashlib.sha256(other_baseline).hexdigest()] = other_stream
        second = self._save(
            kind="initial",
            baseline_image=other_baseline,
            document=_document(other_stream),
        )
        self.assertFalse(second["alreadyExisted"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(len(self._snapshot_dirs()), 2)

    def test_flash_snapshots_are_independent(self):
        first = self._save(kind="flash")
        second = self._save(kind="flash")
        self.assertFalse(first["alreadyExisted"])
        self.assertFalse(second["alreadyExisted"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(len(self._snapshot_dirs()), 2)

    def test_load_rejects_corrupt_firmware(self):
        summary = self._save(kind="flash")
        path = Path(summary["dirPath"]) / "firmware.bin"
        data = bytearray(path.read_bytes())
        data[12345] ^= 0xFF
        path.write_bytes(bytes(data))
        with self.assertRaises(ValueError):
            snapshots.load_snapshot(summary["id"], root_dir=self.root)

    def test_load_rejects_truncated_baseline(self):
        summary = self._save(kind="flash")
        path = Path(summary["dirPath"]) / "baseline.bin"
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            snapshots.load_snapshot(summary["id"], root_dir=self.root)

    def test_load_rejects_tampered_source_stream(self):
        summary = self._save(kind="flash")
        path = Path(summary["dirPath"]) / "source-stream.bin"
        data = bytearray(path.read_bytes())
        data[0] ^= 0xFF
        path.write_bytes(bytes(data))
        with self.assertRaises(ValueError):
            snapshots.load_snapshot(summary["id"], root_dir=self.root)

    def test_load_rejects_tampered_document_hash(self):
        summary = self._save(kind="flash")
        path = Path(summary["dirPath"]) / "document.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["device"]["sourceSha256"] = "0" * 64
        path.write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaises(ValueError):
            snapshots.load_snapshot(summary["id"], root_dir=self.root)

    def test_load_missing_snapshot(self):
        with self.assertRaises(ValueError):
            snapshots.load_snapshot("s-20260101-000000-deadbeef", root_dir=self.root)

    def test_invalid_ids_rejected_everywhere(self):
        bad_ids = [
            "",
            ".",
            "..",
            "../x",
            "a/b",
            "a\\b",
            "/absolute",
            "C:\\windows",
            "a b",
            "under_score",
            "s-20260101-120000-abcdefgh/..",
        ]
        for bad in bad_ids:
            with self.assertRaises(ValueError, msg=repr(bad)):
                snapshots.load_snapshot(bad, root_dir=self.root)
            with self.assertRaises(ValueError, msg=repr(bad)):
                snapshots.update_note(bad, "note", root_dir=self.root)
            with self.assertRaises(ValueError, msg=repr(bad)):
                snapshots.delete_snapshot(bad, root_dir=self.root)

    def test_staging_directories_are_ignored(self):
        summary = self._save(kind="flash")
        staging = self.root / ".staging-deadbeef"
        staging.mkdir()
        (staging / "manifest.json").write_text("{}", encoding="utf-8")
        (staging / "firmware.bin").write_bytes(b"partial")
        listed = snapshots.list_snapshots(root_dir=self.root)
        self.assertEqual([entry["id"] for entry in listed], [summary["id"]])

    def test_incomplete_directory_is_skipped(self):
        incomplete = self.root / "s-20260101-000000-deadbeef"
        incomplete.mkdir(parents=True)
        (incomplete / "firmware.bin").write_bytes(b"x")
        self.assertEqual(snapshots.list_snapshots(root_dir=self.root), [])

    def test_list_marks_broken_snapshot_invalid_without_raising(self):
        summary = self._save(kind="flash")
        dir_path = Path(summary["dirPath"])
        (dir_path / "manifest.json").write_text("{not json", encoding="utf-8")
        listed = snapshots.list_snapshots(root_dir=self.root)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["id"], summary["id"])
        self.assertFalse(listed[0]["valid"])
        self.assertEqual(set(listed[0]), SUMMARY_KEYS)

    def test_list_marks_unparseable_metadata_invalid(self):
        summary = self._save(kind="flash")
        (Path(summary["dirPath"]) / "metadata.json").write_text("[]", encoding="utf-8")
        listed = snapshots.list_snapshots(root_dir=self.root)
        self.assertEqual(len(listed), 1)
        self.assertFalse(listed[0]["valid"])

    def test_list_sorts_initial_first_then_created_at(self):
        with mock.patch.object(snapshots, "_now_ms", return_value=3000):
            flash_late = self._save(kind="flash")
        with mock.patch.object(snapshots, "_now_ms", return_value=1000):
            initial = self._save(kind="initial")
        with mock.patch.object(snapshots, "_now_ms", return_value=2000):
            flash_early = self._save(kind="flash")
        listed = snapshots.list_snapshots(root_dir=self.root)
        self.assertEqual(
            [entry["id"] for entry in listed],
            [initial["id"], flash_early["id"], flash_late["id"]],
        )

    def test_update_note_only_touches_metadata(self):
        summary = self._save(kind="flash")
        dir_path = Path(summary["dirPath"])
        manifest_before = (dir_path / "manifest.json").read_bytes()
        firmware_before = (dir_path / "firmware.bin").read_bytes()
        updated = snapshots.update_note(summary["id"], "新备注", root_dir=self.root)
        self.assertEqual(updated["note"], "新备注")
        self.assertTrue(updated["valid"])
        self.assertEqual((dir_path / "manifest.json").read_bytes(), manifest_before)
        self.assertEqual((dir_path / "firmware.bin").read_bytes(), firmware_before)
        self.assertEqual(
            json.loads((dir_path / "metadata.json").read_text(encoding="utf-8")),
            {"note": "新备注"},
        )
        loaded = snapshots.load_snapshot(summary["id"], root_dir=self.root)
        self.assertEqual(loaded["meta"]["note"], "新备注")

    def test_note_is_truncated_to_200_characters(self):
        long_note = "n" * 250
        summary = self._save(kind="flash", note=long_note)
        self.assertEqual(summary["note"], "n" * 200)
        updated = snapshots.update_note(summary["id"], long_note, root_dir=self.root)
        self.assertEqual(updated["note"], "n" * 200)
        metadata = json.loads(
            (Path(summary["dirPath"]) / "metadata.json").read_text(encoding="utf-8")
        )
        self.assertEqual(metadata["note"], "n" * 200)

    def test_unicode_note_roundtrip(self):
        note = "中文备注 with emoji 🎛️"
        summary = self._save(kind="flash", note=note)
        listed = snapshots.list_snapshots(root_dir=self.root)
        self.assertEqual(listed[0]["note"], note)
        self.assertEqual(summary["note"], note)

    def test_delete_rejects_initial(self):
        summary = self._save(kind="initial")
        with self.assertRaises(ValueError):
            snapshots.delete_snapshot(summary["id"], root_dir=self.root)
        self.assertTrue(Path(summary["dirPath"]).is_dir())

    def test_delete_rejects_protected_paths(self):
        summary = self._save(kind="flash")
        dir_path = Path(summary["dirPath"])
        protected_file = dir_path / "firmware.bin"
        with self.assertRaises(ValueError):
            snapshots.delete_snapshot(
                summary["id"], protected_paths=[protected_file], root_dir=self.root
            )
        with self.assertRaises(ValueError):
            snapshots.delete_snapshot(
                summary["id"], protected_paths=[dir_path], root_dir=self.root
            )
        self.assertTrue(dir_path.is_dir())

    def test_delete_allows_unrelated_protected_path(self):
        summary = self._save(kind="flash")
        unrelated = Path(self._tmp.name) / "unrelated.bin"
        result = snapshots.delete_snapshot(
            summary["id"], protected_paths=[unrelated], root_dir=self.root
        )
        self.assertEqual(result, {"deleted": summary["id"]})

    def test_delete_flash(self):
        summary = self._save(kind="flash")
        result = snapshots.delete_snapshot(summary["id"], root_dir=self.root)
        self.assertEqual(result, {"deleted": summary["id"]})
        self.assertFalse(Path(summary["dirPath"]).exists())
        self.assertEqual(snapshots.list_snapshots(root_dir=self.root), [])

    def test_delete_missing_snapshot(self):
        with self.assertRaises(ValueError):
            snapshots.delete_snapshot("s-20260101-000000-deadbeef", root_dir=self.root)

    def test_clear_keeps_initial_and_protected_flash_snapshots(self):
        initial = self._save(kind="initial")
        first = self._save(kind="flash", target_image=_image(3))
        second = self._save(kind="flash", target_image=_image(4))
        protected_file = Path(second["dirPath"]) / "baseline.bin"
        result = snapshots.clear_snapshots(
            protected_paths=[protected_file], root_dir=self.root
        )
        self.assertEqual(result, {"deleted": [first["id"]], "skipped": [second["id"]]})
        self.assertTrue(Path(initial["dirPath"]).is_dir())
        self.assertFalse(Path(first["dirPath"]).exists())
        self.assertTrue(Path(second["dirPath"]).is_dir())

        result = snapshots.clear_snapshots(root_dir=self.root)
        self.assertEqual(result, {"deleted": [second["id"]], "skipped": []})
        self.assertEqual(
            [entry["id"] for entry in snapshots.list_snapshots(root_dir=self.root)],
            [initial["id"]],
        )

    def test_update_note_missing_snapshot(self):
        with self.assertRaises(ValueError):
            snapshots.update_note("s-20260101-000000-deadbeef", "x", root_dir=self.root)


class RealExtractionIntegrationTests(unittest.TestCase):
    def test_real_image_roundtrip_without_monkeypatch(self):
        if not REAL_IMAGE.is_file():
            self.skipTest(f"real image not available: {REAL_IMAGE}")
        image = REAL_IMAGE.read_bytes()
        if len(image) != IMAGE_SIZE:
            self.skipTest("real image is not a 2 MiB target image")
        stream = snapshots._extract_source_stream(image)
        self.assertEqual(len(stream), STREAM_SIZE)
        document = _document(stream)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "snapshots"
            summary = snapshots.save_snapshot(
                target_image=image,
                baseline_image=image,
                document=document,
                kind="initial",
                root_dir=root,
            )
            loaded = snapshots.load_snapshot(summary["id"], root_dir=root)
            self.assertEqual(loaded["document"], document)
            stored = Path(loaded["paths"]["sourceStream"]).read_bytes()
            self.assertEqual(stored, stream)
            self.assertEqual(
                hashlib.sha256(stored).hexdigest(),
                document["device"]["sourceSha256"],
            )


if __name__ == "__main__":
    unittest.main()
