"""Offline tuning-only snapshot tests."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from misp import firmware, snapshots, worker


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


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = firmware.load_firmware(Path(__file__).resolve().parents[1] / "tests/eq_playground_stock_copy.bin")["document"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def create(self, kind="flash"):
        return snapshots.save_snapshot(document=self.doc, kind=kind, root_dir=self.root)["id"]

    def test_document_is_portable_json_and_only_json_is_written(self):
        sid = self.create()
        directory = self.root / sid
        self.assertEqual({p.name for p in directory.iterdir()}, {"manifest.json", "document.json", "metadata.json"})
        self.assertEqual(worker.read_project(str(directory / "document.json")), self.doc)
        loaded = worker.dispatch({"op": "load_snapshot", "payload": {"snapshotId": sid, "rootDir": str(self.root)}})
        self.assertEqual(loaded["document"], self.doc)
        self.assertEqual(set(loaded), {"meta", "document"})

    def test_legacy_snapshot_reads_document_without_firmware(self):
        sid = self.create()
        manifest = self.root / sid / "manifest.json"
        data = json.loads(manifest.read_bytes())
        data.update(version=1, sourceStreamSha256=self.doc["device"]["sourceSha256"])
        manifest.write_text(json.dumps(data))
        self.assertEqual(snapshots.load_snapshot(sid, self.root)["document"], self.doc)
        data["sourceStreamSha256"] = "0" * 64
        manifest.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            snapshots.load_snapshot(sid, self.root)

    def test_repeated_extractions_are_independent_and_all_sources_can_be_deleted(self):
        a = self.create("extract")
        b = self.create("flash")
        c = self.create("extract")
        self.assertNotEqual(a, c)
        snapshots.delete_snapshot(a, root_dir=self.root)
        self.assertEqual(set(snapshots.clear_snapshots(root_dir=self.root)["deleted"]), {b, c})
        self.assertEqual(snapshots.list_snapshots(self.root), [])

    def test_legacy_initial_is_listed_by_time_and_deletable(self):
        flash = self.create()
        sid = self.create("extract")
        manifest = self.root / sid / "manifest.json"
        data = json.loads(manifest.read_bytes())
        data.update(kind="initial", createdAt=data["createdAt"] + 1000)
        manifest.write_text(json.dumps(data))
        self.assertEqual([item["id"] for item in snapshots.list_snapshots(self.root)], [flash, sid])
        self.assertEqual(snapshots.load_snapshot(sid, self.root)["meta"]["kind"], "extract")
        self.assertEqual(json.loads(manifest.read_bytes())["kind"], "initial")
        snapshots.delete_snapshot(sid, root_dir=self.root)
        self.assertFalse(manifest.exists())

    def test_notes_and_corruption(self):
        sid = self.create()
        doc_path = self.root / sid / "document.json"
        before = doc_path.read_bytes()
        snapshots.update_note(sid, "é" * 250, self.root)
        self.assertEqual(snapshots.list_snapshots(self.root)[0]["note"], "é" * 200)
        self.assertEqual(before, doc_path.read_bytes())
        doc_path.write_bytes(before + b" ")
        with self.assertRaisesRegex(ValueError, "checksum"):
            snapshots.load_snapshot(sid, self.root)

    def test_create_snapshot_saves_named_software_snapshot_without_hardware(self):
        edited = json.loads(json.dumps(self.doc))
        edited["name"] = "manual-snapshot-source"

        with mock.patch("misp.worker.find_speaker_ports", side_effect=AssertionError("hardware touched")), \
                mock.patch("misp.tuning.apply_tuning", side_effect=AssertionError("firmware built")), \
                mock.patch("misp.preview.run_preview", side_effect=AssertionError("preview sent")):
            meta = worker.dispatch({
                "op": "create_snapshot",
                "payload": {"document": edited, "name": "  低音增强 A  ", "rootDir": str(self.root)},
            })

        self.assertEqual(meta["kind"], "manual")
        self.assertEqual(meta["note"], "低音增强 A")
        self.assertTrue(meta["valid"])
        sid = meta["id"]
        directory = self.root / sid
        self.assertEqual({p.name for p in directory.iterdir()}, {"manifest.json", "document.json", "metadata.json"})
        self.assertEqual(json.loads((directory / "manifest.json").read_text(encoding="utf-8"))["kind"], "manual")
        self.assertEqual(snapshots.load_snapshot(sid, self.root)["document"], edited)
        self.assertEqual([item["id"] for item in snapshots.list_snapshots(self.root)], [sid])
        self.assertFalse(list(self.root.rglob("*.bin")))

    def test_create_snapshot_allows_blank_name_and_rejects_invalid_input(self):
        for name in ("", "   ", None):
            with self.subTest(name=name):
                meta = worker.dispatch({
                    "op": "create_snapshot",
                    "payload": {"document": self.doc, "name": name, "rootDir": str(self.root)},
                })
                self.assertEqual(meta["kind"], "manual")
                self.assertEqual(meta["note"], "")
                self.assertTrue(meta["valid"])
                self.assertEqual(snapshots.load_snapshot(meta["id"], self.root)["document"], self.doc)

        for bad_name in (123, []):
            with self.subTest(bad_name=bad_name), self.assertRaises(ValueError):
                worker.dispatch({
                    "op": "create_snapshot",
                    "payload": {"document": self.doc, "name": bad_name, "rootDir": str(self.root)},
                })
        with self.assertRaises(ValueError):
            worker.dispatch({
                "op": "create_snapshot",
                "payload": {"document": {"format": "bad"}, "name": "ok", "rootDir": str(self.root)},
            })
        self.assertEqual(len(snapshots.list_snapshots(self.root)), 3)

        meta = snapshots.save_snapshot(document=self.doc, kind="manual", note="é" * 250, root_dir=self.root)
        self.assertEqual(meta["note"], "é" * 200)

    def test_invalid_inputs_and_incomplete_staging(self):
        (self.root / ".staging-hidden").mkdir()
        with self.assertRaises(ValueError):
            snapshots.save_snapshot(document={}, kind="flash", root_dir=self.root)
        self.assertEqual(snapshots.list_snapshots(self.root), [])
        for sid in ("../bad", "s-a/b", "", "s-x\\y", "s-foo.bar"):
            with self.assertRaises(ValueError):
                snapshots.delete_snapshot(sid, root_dir=self.root)


if __name__ == "__main__":
    unittest.main()
