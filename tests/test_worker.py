import json
import struct
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from misp import codecs
from misp.tuning import apply_tuning
from tools.stream_tool import StreamFile
from misp import worker
from misp.worker import dispatch, load_stream, read_project, save_stream, validate, write_project
from tools import cfg_tool_probe
from tests.fixtures import require_stream_path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = require_stream_path()


def proto_nodes(document):
    return {node["protocolName"]: node for node in document["topology"]["nodes"] if node["protocolName"]}


class WorkerTests(unittest.TestCase):
    def test_shared_media_blocks(self):
        from misp.config_capabilities import iter_document_configs
        doc = load_stream(SAMPLE)
        nodes = proto_nodes(doc)
        stream = StreamFile(SAMPLE.read_bytes())
        for name, field, offset, new, invalid in (
            ("Gain3Media", "reverse_phase", 4, 1, 2),
            ("Gain4Media", "gain_db", 8, -12.3, -91),
            ("StereoWide88E51", "intensity", 8, 80, 101),
            ("HarmonicMedia", "wet_highpass_freq", 4, 155, 20000),
            ("Vol_BtmMusic", "level_2", 20, -41.2, -30),
        ):
            ref = nodes[name]["config"]
            self.assertEqual(ref["standard"], ref["bass"])
            entry = doc["configs"][ref["standard"]]
            kind, base = entry["kind"], entry["value"]
            raw = stream.block(stream.find_form(name, 0))
            target = dict(base, **{field: new})
            patched = codecs.patch_block(kind, raw, base, target)
            self.assertEqual(raw[:offset] + raw[offset+4:], patched[:offset] + patched[offset+4:])
            self.assertTrue(codecs.values_match(kind, codecs.decode_value(kind, patched), target))
            with self.assertRaises(ValueError):
                codecs.patch_block(kind, raw, base, dict(base, **{field: invalid}))
            entry["value"] = target
            records = iter_document_configs(doc, "standard")["records"]
            frame, = [r["payload"] for r in records if r["nodeName"] == name]
            self.assertEqual(frame[6:8], bytes(2))
            self.assertEqual(frame[24:], patched)

    def test_media_eq_and_vbass_editable_with_alias_derived_sharing(self):
        document = load_stream(str(SAMPLE))
        self.assertEqual(document["version"], 2)
        self.assertNotIn("vbass", document)
        nodes = proto_nodes(document)

        editable_names = {name for name, node in nodes.items() if node["config"]}
        self.assertEqual(editable_names, {
            "Gain3Media", "Gain4Media", "HarmonicMedia", "StereoWide88E51", "Vol_BtmMusic",
            "Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media",
            "EQ80Media", "EQ77Media", "VBassMedia",
            "DynamicMedia", "DynamicEQMedia", "MDRC1Media", "MDRC2Media",
        })
        # Split physical blocks vs shared physical blocks derived from offsets.
        self.assertNotEqual(nodes["EQ75Media"]["config"]["standard"], nodes["EQ75Media"]["config"]["bass"])
        self.assertNotEqual(nodes["EQ76Media"]["config"]["standard"], nodes["EQ76Media"]["config"]["bass"])
        self.assertNotEqual(nodes["EQ80Media"]["config"]["standard"], nodes["EQ80Media"]["config"]["bass"])
        self.assertEqual(nodes["EQ74Media"]["config"]["standard"], nodes["EQ74Media"]["config"]["bass"])
        self.assertEqual(nodes["EQ77Media"]["config"]["standard"], nodes["EQ77Media"]["config"]["bass"])
        self.assertEqual(nodes["Eq0Media"]["config"]["standard"], nodes["Eq0Media"]["config"]["bass"])
        self.assertEqual(nodes["VBassMedia"]["config"]["standard"], nodes["VBassMedia"]["config"]["bass"])

        # Other kinds and non-Media EQs stay read-only.
        for name in ("Gain3Media", "Gain4Media", "HarmonicMedia", "StereoWide88E51", "Vol_BtmMusic",
                     "DynamicEQMedia", "MDRC1Media", "MDRC2Media"):
            self.assertEqual(nodes[name]["config"]["standard"], nodes[name]["config"]["bass"])
        self.assertNotEqual(nodes["DynamicMedia"]["config"]["standard"], nodes["DynamicMedia"]["config"]["bass"])
        self.assertEqual(nodes["EQ70"]["config"], {})

        self.assertEqual(len(document["configs"]), 20)
        vbass_cid = nodes["VBassMedia"]["config"]["standard"]
        self.assertEqual(document["configs"][vbass_cid]["kind"], "vbass")
        self.assertIn("value", document["configs"][vbass_cid])
        self.assertTrue(validate(document)["valid"])

    def test_dynamics_patch_preserves_unedited_bytes_and_modes(self):
        raw = SAMPLE.read_bytes()
        sf = StreamFile(raw)
        doc = load_stream(SAMPLE)
        nodes = proto_nodes(doc)

        def value(name, mode="standard"):
            return doc["configs"][nodes[name]["config"][mode]]["value"]

        for name in ("DynamicMedia", "DynamicEQMedia"):
            for i, mode in enumerate(("standard", "bass")):
                self.assertEqual(codecs.dynamic_live_block(value(name, mode)), sf.block(sf.find_form(name, i)))

        for name in ("MDRC1Media", "MDRC2Media"):
            block = sf.block(sf.find_form(name, 0))
            parts = dict(codecs.mdrc_live_parts(value(name)))
            self.assertEqual(list(parts), [1, 2, 4, 5])
            self.assertEqual(parts[1], block[:20])
            for selector in (2, 4, 5):
                start = 20 + 92 * (selector - 2)
                self.assertEqual(parts[selector], block[start:start + 92])
            three = dict(codecs.mdrc_live_parts({**value(name), "way_num": 3}))
            self.assertEqual(three[3], block[112:204])

        value("DynamicMedia", "bass")["bands"][0]["gain_db"] = -3.25
        value("DynamicEQMedia")["bands"][1]["type"] = 4
        value("MDRC1Media")["bands"][2]["thresholds"][1]["out"] = 99.125
        value("MDRC2Media")["is_bypass"] = 0
        result, _, stats = apply_tuning(raw, doc)
        self.assertEqual(stats["changedConfigCount"], 4)
        expected = bytearray(raw)
        struct.pack_into("<f", expected, sf.block_off(sf.find_form("DynamicMedia", 1)) + 20, -3.25)
        expected[sf.block_off(sf.find_form("DynamicEQMedia", 0)) + 8 + 52 + 28] = 4
        struct.pack_into("<f", expected, sf.block_off(sf.find_form("MDRC1Media", 0)) + 24 + 2 * 92 + 76, 99.125)
        expected[sf.block_off(sf.find_form("MDRC2Media", 0))] = 0
        self.assertEqual(result, expected)
        curve = value("MDRC1Media")["bands"][0]["thresholds"]
        curve[1]["in"] = curve[0]["in"]
        with self.assertRaisesRegex(ValueError, "increase"):
            validate(doc)
        del curve[1]
        with self.assertRaisesRegex(ValueError, "point count"):
            apply_tuning(raw, doc)

    def test_studio_module_catalog_matches_current_profile(self):
        reference = json.loads((ROOT / "studio/frontend/src/lib/demo-stock.json").read_bytes())
        current = load_stream(SAMPLE)
        self.assertEqual(reference["device"], current["device"])
        self.assertEqual(reference["configs"], current["configs"])
        self.assertEqual(reference["topology"], current["topology"])

    def test_sparse_project_changes_only_selected_mode(self):
        doc = load_stream(SAMPLE)
        nodes = proto_nodes(doc)
        for name in ("DynamicEQMedia", "MDRC1Media", "MDRC2Media"):
            node = nodes[name]
            for cid in set(node["config"].values()):
                del doc["configs"][cid]
            node["config"] = {}
        low = nodes["DynamicMedia"]["config"]
        del doc["configs"][low.pop("bass")]
        doc["configs"][low["standard"]]["value"]["bands"][0]["fc"] = 123
        raw = SAMPLE.read_bytes()
        result, _, stats = apply_tuning(raw, doc)
        expected = bytearray(raw)
        sf = StreamFile(raw)
        struct.pack_into("<i", expected, sf.block_off(sf.find_form("DynamicMedia", 0)) + 12, 123)
        self.assertEqual(result, expected)
        self.assertEqual(stats["changedConfigCount"], 1)

    def test_legacy_project_keeps_original_dynamics(self):
        doc = load_stream(SAMPLE)
        for node in doc["topology"]["nodes"]:
            if node["uuid"] in (0x4731, 0x74cb):
                for cid in set(node["config"].values()):
                    del doc["configs"][cid]
                node["config"] = {}
        raw = SAMPLE.read_bytes()
        self.assertEqual(apply_tuning(raw, doc)[0], raw)

    def test_topology_preserves_unnamed_nodes_ports_and_pipelines(self):
        document = load_stream(str(SAMPLE))
        topology = document["topology"]
        node_ids = {node["id"] for node in topology["nodes"]}
        self.assertEqual(len(node_ids), len(topology["nodes"]))
        # SoundSplitter (0xd911:18) has no section-2 protocol name but must exist.
        splitter = next(
            n for n in topology["nodes"] if n["uuid"] == 0xD911 and n["subid"] == 18
        )
        self.assertEqual(splitter["protocolName"], "")
        self.assertEqual(splitter["config"], {})
        self.assertIn(splitter["id"], {e["source"] for e in topology["edges"]})
        self.assertIn(splitter["id"], {e["target"] for e in topology["edges"]})

        for edge in topology["edges"]:
            self.assertIn(edge["source"], node_ids)
            self.assertIn(edge["target"], node_ids)
            self.assertIn("sourcePort", edge)
            self.assertIn("targetPort", edge)
            self.assertIn("order", edge)
            self.assertIn("pipeline", edge)
        self.assertEqual(len(topology["pipelines"]), 7)
        media_edges = [e for e in topology["edges"] if e["pipeline"] == 0x1408]
        self.assertTrue(media_edges)
        # Non-Media pipelines are not flattened into Standard/BASS refs.
        for node in topology["nodes"]:
            if node["config"]:
                self.assertEqual(set(node["config"]), {"standard", "bass"})

    def test_unmodified_roundtrip_is_byte_identical(self):
        document = load_stream(str(SAMPLE))
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "stream.bin"
            result = save_stream(str(SAMPLE), str(output), document)
            self.assertEqual(result["changedConfigCount"], 0)
            self.assertEqual(output.read_bytes(), SAMPLE.read_bytes())

    def test_all_media_eq_and_vbass_editable_and_reload(self):
        document = load_stream(str(SAMPLE))
        nodes = proto_nodes(document)
        edits = {
            "Eq0Media": ("standard", 0, {"gain_db": -1.5}),
            "EQ74Media": ("standard", 1, {"gain_db": 2.5}),
            "EQ75Media": ("standard", 2, {"freq": 1234, "gain_db": -3.25}),
            "EQ76Media": ("bass", 3, {"gain_db": 1.75}),
            "EQ80Media": ("bass", 4, {"q": 2.5}),
            "EQ77Media": ("bass", 5, {"gain_db": -2.0}),
        }
        for name, (mode, band_index, patch_fields) in edits.items():
            cid = nodes[name]["config"][mode]
            band = document["configs"][cid]["value"]["bands"][band_index]
            band.update(patch_fields)

        # Shared EQ74: editing via standard changes the same shared config seen in bass.
        eq74_cid = nodes["EQ74Media"]["config"]["bass"]
        self.assertEqual(document["configs"][eq74_cid]["value"]["bands"][1]["gain_db"], 2.5)

        vbass_cid = nodes["VBassMedia"]["config"]["standard"]
        document["configs"][vbass_cid]["value"].update({
            "is_bypass": 0, "ratio": 42, "boost": 3, "fc": 60, "keep_low_freq": 0,
        })

        # Explicit q=0.0 on an advanced high-pass band must not be skipped.
        eq75_cid = nodes["EQ75Media"]["config"]["standard"]
        document["configs"][eq75_cid]["value"]["bands"][10].update({
            "iir_type": 7, "q": 0.0, "gain_db": 1.0,
        })

        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "edited.bin"
            save_stream(str(SAMPLE), str(out), document)
            loaded = load_stream(str(out))
            lnodes = proto_nodes(loaded)
            for name, (mode, band_index, patch_fields) in edits.items():
                cid = lnodes[name]["config"][mode]
                actual = loaded["configs"][cid]["value"]["bands"][band_index]
                for key, expected in patch_fields.items():
                    self.assertAlmostEqual(actual[key], expected, places=4, msg=f"{name}.{key}")
            vbass_actual = loaded["configs"][lnodes["VBassMedia"]["config"]["bass"]]["value"]
            self.assertEqual(vbass_actual, document["configs"][vbass_cid]["value"])
            eq75_band10 = loaded["configs"][lnodes["EQ75Media"]["config"]["standard"]]["value"]["bands"][10]
            self.assertEqual(eq75_band10["q"], 0.0)
            # EQ75 bass physical block was untouched.
            self.assertEqual(lnodes["EQ75Media"]["config"]["bass"], nodes["EQ75Media"]["config"]["bass"])
            bass_actual = loaded["configs"][lnodes["EQ75Media"]["config"]["bass"]]["value"]
            self.assertEqual(bass_actual, load_stream(str(SAMPLE))["configs"][nodes["EQ75Media"]["config"]["bass"]]["value"])

    def test_field_patch_preserves_header_reserved_and_float_bit_patterns(self):
        # Mutate non-parsed header bytes inside a copy so source SHA matches, then
        # verify field patching preserves them and all untouched float bit patterns.
        raw = bytearray(SAMPLE.read_bytes())
        from tools.stream_tool import StreamFile

        sf = StreamFile(bytes(raw))
        target_desc = next(
            d for d in sf.descriptors
            if d.mode_index == 0 and sf.name_by_id.get(d.node_id) == "EQ75Media"
        )
        off = sf.block_off(target_desc)
        raw[off + 4] = 0xA5  # header byte ignored by parse_eq
        raw[off + 7] = 0x5A  # reserved byte in EQ header
        # VBass reserved int after the five fields.
        vb_desc = next(d for d in sf.descriptors if d.type == 3 and d.uuid == 0xB0D5 and d.mode_index == 0)
        vb_off = sf.block_off(vb_desc)
        raw[vb_off + 20:vb_off + 24] = (123456).to_bytes(4, "little")

        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "custom.bin"
            src.write_bytes(bytes(raw))
            doc = load_stream(str(src))
            nodes = proto_nodes(doc)
            cid = nodes["EQ75Media"]["config"]["standard"]
            doc["configs"][cid]["value"]["bands"][0]["gain_db"] += 0.5
            vbcid = nodes["VBassMedia"]["config"]["standard"]
            doc["configs"][vbcid]["value"]["ratio"] += 1
            out = Path(temp) / "out.bin"
            save_stream(str(src), str(out), doc)
            result = out.read_bytes()

            self.assertEqual(result[off + 4], 0xA5)
            self.assertEqual(result[off + 7], 0x5A)
            self.assertEqual(result[vb_off + 20:vb_off + 24], (123456).to_bytes(4, "little"))
            # Unmodified bands 1..11 of that EQ block are byte-for-byte identical.
            self.assertEqual(result[off + 8 + 16:off + 200], bytes(raw[off + 8 + 16:off + 200]))

    def test_save_rejects_topology_and_reference_changes(self):
        # Config-reference rewiring passes structural validate but is rejected by save.
        doc = load_stream(str(SAMPLE))
        nodes = proto_nodes(doc)
        eq75 = nodes["EQ75Media"]
        eq75["config"]["bass"] = nodes["EQ76Media"]["config"]["standard"]
        doc["configs"] = {k: v for k, v in doc["configs"].items() if k in {
            c for n in doc["topology"]["nodes"] for c in n["config"].values()
        }}
        validate(doc)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "topology or config references"):
                save_stream(str(SAMPLE), str(Path(temp) / "out.bin"), doc)

        # Removing an edge must not silently produce a firmware image.
        doc = load_stream(str(SAMPLE))
        doc["topology"]["edges"].pop()
        validate(doc)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "topology or config references"):
                save_stream(str(SAMPLE), str(Path(temp) / "out.bin"), doc)

        # Adding a config ref to a read-only node is rejected by save.
        doc = load_stream(str(SAMPLE))
        nodes = proto_nodes(doc)
        nodes["Gain3Media"]["config"] = dict(nodes["EQ75Media"]["config"])
        doc["configs"] = {k: v for k, v in doc["configs"].items() if k in {
            c for n in doc["topology"]["nodes"] for c in n["config"].values()
        }}
        validate(doc)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "topology or config references"):
                save_stream(str(SAMPLE), str(Path(temp) / "out.bin"), doc)

    def test_rejects_source_mismatch_and_bad_refs(self):
        document = load_stream(str(SAMPLE))
        document["device"]["sourceSha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                save_stream(str(SAMPLE), str(Path(temp) / "out.bin"), document)

        document = load_stream(str(SAMPLE))
        node = next(n for n in document["topology"]["nodes"] if n["config"])
        node["config"]["standard"] = "missing"
        with self.assertRaises(ValueError):
            validate(document)

    def test_vbass_value_validation(self):
        document = load_stream(str(SAMPLE))
        vb_cid = proto_nodes(document)["VBassMedia"]["config"]["standard"]
        document["configs"][vb_cid]["value"]["boost"] = 13
        with self.assertRaisesRegex(ValueError, "outside supported range"):
            validate(document)

        document = load_stream(str(SAMPLE))
        document["configs"][vb_cid]["value"] = {"ratio": 40}
        with self.assertRaisesRegex(ValueError, "vbass parameters must be integers"):
            validate(document)

    def test_eq_fixed_band_count_and_ranges(self):
        document = load_stream(str(SAMPLE))
        eq_cid = proto_nodes(document)["EQ75Media"]["config"]["standard"]
        document["configs"][eq_cid]["value"]["bands"].pop()
        with self.assertRaisesRegex(ValueError, "12 bands"):
            validate(document)

        document = load_stream(str(SAMPLE))
        eq_cid = proto_nodes(document)["EQ75Media"]["config"]["standard"]
        document["configs"][eq_cid]["value"]["bands"][0]["freq"] = 5
        with self.assertRaises(ValueError):
            validate(document)

        document = load_stream(str(SAMPLE))
        eq_cid = proto_nodes(document)["EQ77Media"]["config"]["standard"]
        document["configs"][eq_cid]["value"]["bands"][0]["q"] = 0.0
        with self.assertRaisesRegex(ValueError, "Q must be"):
            validate(document)

    def test_eq_bypass_is_projected_and_preserved_for_legacy_projects(self):
        document = load_stream(str(SAMPLE))
        nodes = proto_nodes(document)
        for name in ("Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media", "EQ77Media", "EQ80Media"):
            value = document["configs"][nodes[name]["config"]["standard"]]["value"]
            self.assertEqual(value["is_bypass"], 1 if name == "Eq0Media" else 0)

        raw = SAMPLE.read_bytes()
        legacy = load_stream(str(SAMPLE))
        lnodes = proto_nodes(legacy)
        cid = lnodes["EQ77Media"]["config"]["bass"]
        del legacy["configs"][cid]["value"]["is_bypass"]
        validate(legacy)
        unchanged, _, stats = apply_tuning(raw, legacy)
        self.assertEqual(unchanged, raw)
        self.assertEqual(stats["changedConfigCount"], 0)

        legacy["configs"][cid]["value"]["bands"][4]["freq"] += 7
        changed, _, stats = apply_tuning(raw, legacy)
        expected = bytearray(raw)
        sf = StreamFile(raw)
        off = sf.block_off(sf.find_form("EQ77Media", 1))
        current_freq = struct.unpack_from("<I", raw, off + 8 + 16 * 4 + 4)[0]
        struct.pack_into("<I", expected, off + 8 + 16 * 4 + 4, current_freq + 7)
        self.assertEqual(changed, expected)
        self.assertEqual(changed[off + 4], raw[off + 4])
        self.assertEqual(stats["changedConfigCount"], 1)
        decoded = codecs.decode_value("eq", changed[off:off + 200])
        self.assertEqual(decoded["is_bypass"], raw[off + 4])

        for bad in (-1, 256, True, 1.5):
            invalid = load_stream(str(SAMPLE))
            bad_cid = proto_nodes(invalid)["EQ74Media"]["config"]["standard"]
            invalid["configs"][bad_cid]["value"]["is_bypass"] = bad
            with self.assertRaisesRegex(ValueError, "is_bypass"):
                validate(invalid)

    def test_eq_bypass_toggle_patches_only_header_byte_and_restores(self):
        raw = SAMPLE.read_bytes()
        sf = StreamFile(raw)
        off = sf.block_off(sf.find_form("Eq0Media", 0))
        self.assertEqual(raw[off + 4], 1)
        edited = load_stream(str(SAMPLE))
        cid = proto_nodes(edited)["Eq0Media"]["config"]["standard"]
        self.assertEqual(edited["configs"][cid]["value"]["is_bypass"], 1)
        edited["configs"][cid]["value"]["is_bypass"] = 0
        changed, _, stats = apply_tuning(raw, edited)
        expected = bytearray(raw)
        expected[off + 4] = 0
        self.assertEqual(changed, bytes(expected))
        self.assertEqual(stats["changedConfigCount"], 1)
        self.assertEqual(stats["changedByteRanges"], 1)
        restored, _, restore_stats = apply_tuning(changed, load_stream(str(SAMPLE)))
        self.assertEqual(restored, raw)
        self.assertEqual(restore_stats["changedConfigCount"], 1)
        self.assertEqual(restore_stats["changedByteRanges"], 1)

    def test_advanced_eq_order_range(self):
        document = load_stream(str(SAMPLE))
        cid = proto_nodes(document)["EQ77Media"]["config"]["standard"]
        band = document["configs"][cid]["value"]["bands"][10]
        self.assertEqual((band["iir_type"], band["gain_db"]), (7, 3.0))
        validate(document)
        for bad in (-1, 2.5, 7, 24, 25, float("inf"), float("nan")):
            band["gain_db"] = bad
            with self.assertRaisesRegex(ValueError, "order"):
                validate(document)
        for good in range(7):
            band["gain_db"] = good
            validate(document)
        # Stock LP6 (type 8, order 6) loads and validates unchanged.
        lp6 = document["configs"][proto_nodes(document)["EQ76Media"]["config"]["standard"]]["value"]["bands"][11]
        self.assertEqual((lp6["iir_type"], lp6["gain_db"]), (8, 6.0))
        validate(document)

    def test_project_roundtrip(self):
        document = load_stream(str(SAMPLE))
        document["name"] = "测试工程"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "project.json"
            result = write_project(str(path), document)
            self.assertEqual(Path(result["path"]).resolve(), path.resolve())
            loaded = read_project(str(path))
            self.assertEqual(loaded, document)
            self.assertTrue(path.read_text("utf-8").endswith("\n"))
            loaded["name"] = "再次保存"
            write_project(str(path), loaded)
            self.assertEqual(read_project(str(path))["name"], "再次保存")
            self.assertEqual([p.name for p in Path(temp).iterdir()], ["project.json"])

    def test_project_path_and_overwrite_guards(self):
        document = load_stream(str(SAMPLE))
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with self.assertRaisesRegex(ValueError, "absolute"):
                read_project("relative.json")
            with self.assertRaisesRegex(ValueError, ".json"):
                write_project(str(folder / "stream.bin"), document)
            with self.assertRaisesRegex(ValueError, ".json"):
                write_project(str(folder), document)
            with self.assertRaisesRegex(ValueError, "does not exist"):
                read_project(str(folder / "missing.json"))
            existing = folder / "notes.json"
            existing.write_text('{"note": "keep"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
                write_project(str(existing), document)
            self.assertEqual(existing.read_text("utf-8"), '{"note": "keep"}')
            bad = folder / "bad.json"
            bad.write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid project JSON"):
                read_project(str(bad))
            nan = folder / "nan.json"
            nan.write_text('{"format": NaN}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid JSON"):
                read_project(str(nan))
            with self.assertRaisesRegex(ValueError, "must exist|does not exist"):
                write_project(str(folder / "nope" / "x.json"), document)

    def test_worker_ipc_lines_utf8(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ipc.json"
            document = load_stream(str(SAMPLE))
            document["name"] = "中文工程"
            requests = [
                {"op": "write_project", "payload": {"path": str(path), "document": document}},
                {"op": "read_project", "payload": {"path": str(path)}},
                {"op": "read_project", "payload": {"path": str(path) + ".bin"}},
                {"op": "nope", "payload": {}},
            ]
            payload = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in requests).encode("utf-8")
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
            root = Path(__file__).resolve().parents[1]
            proc = subprocess.run([sys.executable, "-m", "misp.worker"], input=payload, cwd=root,
                                  capture_output=True, env=env, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = proc.stdout.decode("utf-8").splitlines()
            self.assertEqual(len(lines), 4, proc.stderr)
            responses = [json.loads(line) for line in lines]
            self.assertTrue(responses[0]["ok"])
            self.assertEqual(responses[1]["data"]["name"], "中文工程")
            self.assertFalse(responses[2]["ok"])
            self.assertFalse(responses[3]["ok"])
            self.assertEqual(set(responses[0]), {"ok", "data"})

    def test_codec_values_match_quantization(self):
        raw = bytearray(codecs.EQ_BLOCK_SIZE)
        raw[5] = 12
        value = codecs.decode_value("eq", bytes(raw))
        value["global_gain"] = 0.123456789
        self.assertTrue(codecs.values_match("eq", {**value, "global_gain": float(f"{0.123456789:.6g}")}, value))


def _basic_info_payload(**overrides):
    info = {
        "protocolVer": 2,
        "progCrc": "crc-123",
        "sdkName": "JL701N",
        "pid": "MID-1",
        "vid": "VID-1",
        "max_buffer_size": 2048,
        "support_node_merge": 1,
        "comm_type": 2,
    }
    info.update(overrides)
    data = bytearray()
    data += info["protocolVer"].to_bytes(2, "little")
    data += info["progCrc"].encode().ljust(32, b"\0")[:32]
    data += info["sdkName"].encode().ljust(32, b"\0")[:32]
    data += info["pid"].encode().ljust(16, b"\0")[:16]
    data += info["vid"].encode().ljust(16, b"\0")[:16]
    data += info["max_buffer_size"].to_bytes(2, "little")
    data += bytes([info["support_node_merge"], info["comm_type"]])
    return bytes(data)


def _fake_serial_modules(ports):
    serial_mod = types.ModuleType("serial")
    tools_mod = types.ModuleType("serial.tools")
    list_mod = types.ModuleType("serial.tools.list_ports")
    list_mod.comports = lambda: ports
    tools_mod.list_ports = list_mod
    serial_mod.tools = tools_mod
    return {
        "serial": serial_mod,
        "serial.tools": tools_mod,
        "serial.tools.list_ports": list_mod,
    }


class SpeakerProbeTests(unittest.TestCase):
    def test_enumeration_filters_speaker_usb_id_only(self):
        ports = [
            SimpleNamespace(device="COM4", vid=0x3654, pid=0x4655),
            SimpleNamespace(device="COM1", vid=0x1234, pid=0x5678),
            SimpleNamespace(device="COM3", vid=0x3654, pid=0x4655),
            SimpleNamespace(device="COM4", vid=0x3654, pid=0x4655),
        ]
        with patch.dict(sys.modules, _fake_serial_modules(ports)):
            self.assertEqual(cfg_tool_probe.find_speaker_ports(), ["COM3", "COM4"])

    def test_zero_and_multiple_ports_route_distinct_states(self):
        with patch("misp.worker.find_speaker_ports", return_value=[]):
            result = dispatch({"op": "probe_speaker", "payload": {}})
        self.assertEqual(result, {"state": "not_found", "ports": [], "info": None})

        with patch("misp.worker.find_speaker_ports", return_value=["COM3", "COM4"]), \
                patch("misp.worker._probe_serial_port") as probe_port:
            result = worker.probe_speaker({})
        self.assertEqual(result, {"state": "multiple", "ports": ["COM3", "COM4"], "info": None})
        probe_port.assert_not_called()

    def test_rejects_arbitrary_port_payload(self):
        with self.assertRaisesRegex(ValueError, "accepts no parameters"):
            dispatch({"op": "probe_speaker", "payload": {"port": "COM1"}})

    def test_busy_port_is_distinct(self):
        class BusySerial:
            def __init__(self, *args, **kwargs):
                raise PermissionError("Access is denied")

        fake = types.ModuleType("serial")
        fake.Serial = BusySerial
        with patch("misp.worker.find_speaker_ports", return_value=["COM3"]), \
                patch.dict(sys.modules, {"serial": fake}):
            result = worker.probe_speaker({})
        self.assertEqual(result["state"], "busy")
        self.assertEqual(result["ports"], ["COM3"])
        self.assertIsNone(result["info"])

    def test_silent_probe_is_bounded_and_closes_port(self):
        created = []

        class SilentSerial:
            def __init__(self, port, baudrate, timeout=None, write_timeout=None):
                self.port = port
                self.written = b""
                self.closed = False
                created.append(self)

            def write(self, data):
                self.written += data
                return len(data)

            def flush(self):
                pass

            def read(self, size):
                time.sleep(0.005)
                return b""

            def close(self):
                self.closed = True

        fake = types.ModuleType("serial")
        fake.Serial = SilentSerial
        with patch("misp.worker.find_speaker_ports", return_value=["COM3"]), \
                patch.dict(sys.modules, {"serial": fake}), \
                patch.object(worker, "SPEAKER_PROBE_TIMEOUT", 0.05):
            started = time.monotonic()
            result = worker.probe_speaker({})
            elapsed = time.monotonic() - started
        self.assertEqual(result, {"state": "silent", "ports": ["COM3"], "info": None})
        self.assertLess(elapsed, 0.5)
        self.assertEqual(len(created), 1)
        self.assertTrue(created[0].closed)
        sent = cfg_tool_probe.parse_reply(created[0].written)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][2], cfg_tool_probe.cmd_payload(cfg_tool_probe.OP_QUERY_BASIC_INFO))

    def test_ready_probe_decodes_basic_info_and_closes_port(self):
        reply = cfg_tool_probe.frame(_basic_info_payload())
        created = []

        class ReplySerial:
            def __init__(self, *args, **kwargs):
                self.sent = False
                self.written = b""
                self.closed = False
                created.append(self)

            def write(self, data):
                self.written += data
                return len(data)

            def flush(self):
                pass

            def read(self, size):
                if self.sent:
                    return b""
                self.sent = True
                return reply

            def close(self):
                self.closed = True

        fake = types.ModuleType("serial")
        fake.Serial = ReplySerial
        with patch("misp.worker.find_speaker_ports", return_value=["COM5"]), \
                patch.dict(sys.modules, {"serial": fake}):
            result = worker.probe_speaker({})
        self.assertEqual(result["state"], "ready")
        self.assertEqual(result["ports"], ["COM5"])
        self.assertEqual(result["info"]["sdkName"], "JL701N")
        self.assertEqual(result["info"]["protocolVer"], 2)
        self.assertEqual(result["info"]["comm_type"], "USB")
        self.assertTrue(created[0].closed)
        self.assertEqual(
            cfg_tool_probe.parse_reply(created[0].written)[0][2],
            cfg_tool_probe.cmd_payload(cfg_tool_probe.OP_QUERY_BASIC_INFO),
        )

    def test_discovery_failure_routes_error(self):
        with patch("misp.worker.find_speaker_ports", side_effect=SystemExit("pyserial missing")):
            result = worker.probe_speaker({})
        self.assertEqual(result["state"], "error")
        self.assertIn("pyserial missing", result["error"])


if __name__ == "__main__":
    unittest.main()
