import copy
import json
import tempfile
import struct
import unittest
from pathlib import Path
from unittest.mock import patch

from misp import config_capabilities as caps
from misp import firmware, preview, worker
from tools import cfg_tool_probe as cfg

ROOT = Path(__file__).resolve().parents[1]
STOCK = ROOT / "reference" / "dumps" / "xiaomi_sound_party_stock_dump1.bin"
_DOC_CACHE = None


def stock_document():
    global _DOC_CACHE
    if _DOC_CACHE is None:
        _DOC_CACHE = firmware.load_firmware(str(STOCK))["document"]
    return copy.deepcopy(_DOC_CACHE)


def proto_nodes(document):
    return {node["protocolName"]: node for node in document["topology"]["nodes"] if node["protocolName"]}


def config_value(document, node, mode="standard"):
    cid = node["config"][mode]
    return document["configs"][cid]["value"]


def basic_info_payload(*, support_merge=1, max_buffer=4118, sdk="jl701n_V100-test"):
    buf = bytearray()
    buf += struct.pack("<H", 0)
    buf += b"prog".ljust(32, b"\0")[:32]
    buf += sdk.encode().ljust(32, b"\0")[:32]
    buf += b"JL701N".ljust(16, b"\0")[:16]
    buf += b"0.01".ljust(16, b"\0")[:16]
    buf += struct.pack("<H", max_buffer)
    buf += bytes([support_merge & 0xFF, 2])
    return bytes(buf).ljust(102, b"\0")


class FakeSerialDevice:
    """In-memory device speaking the real cfg_tool framing via cfg.frame/parse_reply."""

    def __init__(self, *, info=None, fail_preview_at=None, silent_preview=False, silent=False):
        self.info = info if info is not None else basic_info_payload()
        self.fail_preview_at = fail_preview_at
        self.silent_preview = silent_preview
        self.silent = silent
        self.rx_buffer = bytearray()
        self.tx_buffer = bytearray()
        self.requests = []
        self.preview_count = 0
        self.closed = False

    def rx(self, n=4096):
        if not self.rx_buffer:
            return b""
        data = bytes(self.rx_buffer[:n])
        del self.rx_buffer[:n]
        return data

    def tx(self, data):
        if self.silent:
            return
        self.tx_buffer.extend(data)
        while len(self.tx_buffer) >= 9:
            if bytes(self.tx_buffer[:3]) != cfg.H:
                del self.tx_buffer[0]
                continue
            length = struct.unpack_from("<H", self.tx_buffer, 5)[0]
            total = 7 + length
            if len(self.tx_buffer) < total:
                break
            frame = bytes(self.tx_buffer[:total])
            del self.tx_buffer[:total]
            replies = cfg.parse_reply(frame)
            if not replies:
                continue
            _ch, sq, payload = replies[0]
            self.requests.append((sq, payload))
            if payload[:4] == struct.pack("<I", cfg.OP_QUERY_BASIC_INFO):
                if not self.silent:
                    self.rx_buffer += cfg.frame(self.info, ch=0, sq=sq)
                continue
            self.preview_count += 1
            if self.silent_preview:
                continue
            if self.fail_preview_at is not None and self.preview_count == self.fail_preview_at:
                self.rx_buffer += cfg.frame(b"ER:rejected", ch=0, sq=sq)
            else:
                self.rx_buffer += cfg.frame(b"OK", ch=0, sq=sq)

    def close(self):
        self.closed = True


def patched_device(dev, *, ports=("COM9",)):
    return (
        patch.object(cfg, "open_port", lambda port, *, read_available: (dev.rx, dev.tx, dev.close)),
        patch.object(cfg, "find_speaker_ports", lambda: list(ports)),
    )


class PreviewSnapshotTests(unittest.TestCase):
    def test_merge_frame_matches_documented_example(self):
        text = (ROOT / "docs" / "live-tuning.md").read_text(encoding="utf-8")
        vector = None
        for line in text.splitlines():
            if line.startswith("TX: 5a aa a5 1e 1c 5e 00 21 55"):
                vector = bytes.fromhex(line.split("TX: ", 1)[1].split("#", 1)[0].strip())
                break
        self.assertIsNotNone(vector, "documented 2-record merge vector not found")
        r1 = preview.make_eq_band_payload(
            "EQ75Media", {"index": 8, "iir_type": 2, "freq": 7858, "gain_db": -24.0, "q": 0.7}
        )
        r2 = preview.make_eq_band_payload(
            "EQ77Media", {"index": 9, "iir_type": 4, "freq": 1000, "gain_db": -24.0, "q": 0.707}
        )
        payload = preview.build_merge_payload([r1, r2])[0]
        self.assertEqual(cfg.frame(payload, sq=0x55), vector)

    def test_vbass_frame_matches_recorded_hardware_vector(self):
        cfg_data = {"is_bypass": 0, "ratio": 35, "boost": 0, "fc": 50, "keep_low_freq": 1}
        payload = preview.make_vbass_payload("VBassMedia", cfg_data)
        expected = bytes.fromhex(
            "5a aa a5 8e f5 4a 00 21 7c 00 05 00 00 d5 b0 00 00 "
            "56 42 61 73 73 4d 65 64 69 61 00 00 00 00 00 00 "
            "00 00 00 00 23 00 00 00 00 00 00 00 32 00 00 00 01 00 00 00 "
            "1e 00 00 00 1e 00 00 00 1e 00 00 00 1e 00 00 00 1e 00 00 00 "
            "1e 00 00 00 1e 00 00 00"
        )
        self.assertEqual(cfg.frame(payload, sq=0x7C), expected)
        restore = preview.make_vbass_payload("VBassMedia", {**cfg_data, "is_bypass": 1})
        self.assertEqual(struct.unpack_from("<12i", restore, 24)[0], 1)
        self.assertEqual(struct.unpack_from("<12i", restore, 24)[1:5], (35, 0, 50, 1))
        self.assertEqual(struct.unpack_from("<12i", restore, 24)[5:], (30,) * 7)

    def test_snapshot_expands_all_media_eq_and_vbass(self):
        doc = stock_document()
        nodes = proto_nodes(doc)
        eq75_cid = nodes["EQ75Media"]["config"]["standard"]
        doc["configs"][eq75_cid]["value"]["bands"][0]["gain_db"] += 1.5

        result = preview.build_preview_records(doc, "standard")
        self.assertEqual(result["mode"], "standard")
        # 6 Media EQ nodes × (0x9 header + 0xA full 12-record frame) + 1 VBass + 2 Dynamic EQ + 8 MDRC + 5 Media controls = 28 records.
        self.assertEqual(len(result["records"]), 28)
        expected_names = ["HarmonicMedia", "DynamicMedia", "DynamicEQMedia", "Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media", "EQ77Media", "EQ80Media", "MDRC1Media", "MDRC2Media", "Vol_BtmMusic", "StereoWide88E51", "Gain3Media", "Gain4Media", "VBassMedia"]
        self.assertEqual([n["name"] for n in result["nodes"]], expected_names)
        for scope in result["nodes"]:
            self.assertTrue(scope["id"].startswith("n-"))
            self.assertEqual(scope["id"], nodes[scope["name"]]["id"])
            expected_cid = nodes[scope["name"]]["config"]["standard"]
            self.assertEqual(scope["configId"], expected_cid)
        self.assertEqual(result["skipped"], [])
        self.assertEqual(result["readonlyNodeCount"], len(doc["topology"]["nodes"]) - 16)
        self.assertFalse(any(
            "EQ" in w or "bands 10" in w or "skipped" in w for w in result["warnings"]
        ))

        eq75 = [r for r in result["records"] if r["nodeName"] == "EQ75Media"]
        self.assertEqual(len(eq75), 2)
        self.assertEqual(eq75[0]["fields"], ["is_bypass", "global_gain", "seg_num"])
        self.assertEqual(eq75[1]["fields"], [f"bands[{i}]" for i in range(12)])
        self.assertTrue(all(not r["mergeable"] for r in eq75))
        header = eq75[0]["payload"]
        self.assertEqual(struct.unpack_from("<I", header, 0)[0], cfg.EFF_ADJ_CMD)
        self.assertEqual(struct.unpack_from("<HH", header, 4), (cfg.NODE_UUID_EQ, 0))
        self.assertEqual(header[8:24].split(b"\0")[0].decode(), "EQ75Media")
        self.assertEqual(struct.unpack_from("<I", header, 24)[0], caps.EQ_SPECIAL_CMD)
        bypass, gain, count = struct.unpack_from("<ifi", header, 28)
        eq75_value = config_value(doc, nodes["EQ75Media"], "standard")
        self.assertEqual(bypass, eq75_value["is_bypass"])
        self.assertAlmostEqual(gain, eq75_value["global_gain"], places=5)
        self.assertEqual(count, 12)

        seg = eq75[1]["payload"]
        self.assertEqual(struct.unpack_from("<I", seg, 0)[0], cfg.EFF_ADJ_CMD)
        self.assertEqual(struct.unpack_from("<HH", seg, 4), (cfg.NODE_UUID_EQ, 0))
        self.assertEqual(seg[8:24].split(b"\0")[0].decode(), "EQ75Media")
        self.assertEqual(struct.unpack_from("<I", seg, 24)[0], caps.EQ_SPECIAL_SEG_CMD)
        self.assertEqual(len(seg) - 28, 12 * 16)
        bands = list(struct.iter_unpack("<HHiff", seg[28:]))
        self.assertEqual([row[0] for row in bands], list(range(12)))
        for index, (idx, typ, freq, band_gain, band_q) in enumerate(bands):
            band = eq75_value["bands"][index]
            self.assertEqual(idx, index)
            self.assertEqual(typ, band["iir_type"])
            self.assertEqual(freq, int(round(band["freq"])))
            self.assertAlmostEqual(band_gain, band["gain_db"], places=5)
            self.assertAlmostEqual(band_q, band["q"], places=5)

        eq75_scope = next(n for n in result["nodes"] if n["name"] == "EQ75Media")
        self.assertEqual(
            eq75_scope["fields"],
            ["is_bypass", "global_gain", "seg_num", "bands[0..11]"],
        )
        self.assertEqual(len([r for r in result["records"] if r["nodeName"] == "EQ75Media"]), 2)

        vbass_rec = next(r for r in result["records"] if r["nodeName"] == "VBassMedia")
        self.assertEqual(vbass_rec["fields"], list(caps.VBASS_FIELDS))
        self.assertEqual(struct.unpack_from("<I", vbass_rec["payload"], 0)[0], cfg.EFF_ADJ_CMD)
        self.assertEqual(struct.unpack_from("<HH", vbass_rec["payload"], 4), (caps.NODE_UUID_VBASS, 0))

        bass = preview.build_preview_records(doc, "bass")
        bass_eq75_scope = next(n for n in bass["nodes"] if n["name"] == "EQ75Media")
        self.assertEqual(bass_eq75_scope["configId"], nodes["EQ75Media"]["config"]["bass"])
        self.assertNotEqual(bass_eq75_scope["configId"], nodes["EQ75Media"]["config"]["standard"])
        eq77_bass_scope = next(n for n in bass["nodes"] if n["name"] == "EQ77Media")
        eq77_std_scope = next(n for n in result["nodes"] if n["name"] == "EQ77Media")
        self.assertEqual(eq77_bass_scope["configId"], eq77_std_scope["configId"])

    def test_mdrc_preview_order_and_three_way_skip(self):
        doc = stock_document()
        nodes = proto_nodes(doc)
        config_value(doc, nodes["MDRC2Media"])["way_num"] = 3
        snapshot = preview.build_preview_records(doc, "standard")
        parts = [r["payload"] for r in snapshot["records"] if r["nodeName"].startswith("MDRC")]
        self.assertEqual([struct.unpack_from("<I", p, 24)[0] for p in parts], [1, 2, 4, 5])
        self.assertEqual([len(p) for p in parts], [48, 120, 120, 120])
        self.assertTrue(all(p[4:8] == struct.pack("<HH", 0x74CB, 0) for p in parts))
        self.assertIn("MDRC2Media", [r["node"] for r in snapshot["skipped"]])

    def test_wire_name_comes_from_protocol_name_not_node_id(self):
        doc = stock_document()
        target = proto_nodes(doc)["EQ75Media"]
        old_id = target["id"]
        target["id"] = "user-renamed-instance-id"
        for edge in doc["topology"]["edges"]:
            if edge["source"] == old_id:
                edge["source"] = target["id"]
            if edge["target"] == old_id:
                edge["target"] = target["id"]
        result = preview.build_preview_records(doc, "standard")
        custom = next(r for r in result["records"] if r["node"] == "user-renamed-instance-id")
        self.assertEqual(custom["nodeName"], "EQ75Media")
        self.assertEqual(custom["payload"][8:24].split(b"\0")[0], b"EQ75Media")

        target["protocolName"] = "CustomWireName"
        worker.validate(doc)
        result2 = preview.build_preview_records(doc, "standard")
        renamed = next(r for r in result2["records"] if r["node"] == "user-renamed-instance-id")
        self.assertEqual(renamed["nodeName"], "CustomWireName")
        self.assertEqual(renamed["payload"][8:24].split(b"\0")[0], b"CustomWireName")

    def test_unregistered_kind_skipped_by_expander_and_rejected_by_validate(self):
        caps_result = caps.iter_document_configs({
            "modes": ["standard"],
            "topology": {"nodes": [
                {"id": "n1", "type": "X", "protocolName": "AnyNode", "config": {"standard": "x"}},
                {"id": "n2", "type": "Y", "protocolName": "ReadOnly", "config": {}},
            ]},
            "configs": {"x": {"kind": "future_kind", "value": {"foo": 1}}},
        }, "standard")
        self.assertEqual(caps_result["records"], [])
        self.assertEqual(caps_result["skipped"][0]["node"], "AnyNode")
        self.assertIn("no registered live encoder", caps_result["skipped"][0]["reason"])
        self.assertEqual(caps_result["readonlyNodeCount"], 1)

        bad = stock_document()
        bad["configs"]["unknown-entry"] = {"kind": "future_kind", "value": {}}
        with self.assertRaisesRegex(ValueError, "unsupported config kind"):
            preview.build_preview_records(bad, "standard")

    def test_batch_plan_keeps_nonmergeable_eq_pairs_in_order(self):
        doc = stock_document()
        snapshot = preview.build_preview_records(doc, "standard")
        for merge_supported in (True, False):
            with self.subTest(merge_supported=merge_supported):
                batches = preview.build_preview_batches(
                    snapshot["records"], merge_supported=merge_supported, max_buffer_size=4118
                )
                self.assertEqual([b["kind"] for b in batches], ["single"] * 28)
                self.assertEqual([len(b["records"]) for b in batches], [1] * 28)
                self.assertEqual(
                    [b["records"][0]["payload"] for b in batches],
                    [r["payload"] for r in snapshot["records"]],
                )
                for batch in batches:
                    if len(batch["payload"]) >= 8:
                        self.assertNotEqual(
                            struct.unpack_from("<IHH", batch["payload"], 0),
                            (cfg.EFF_ADJ_CMD, 0, 1),
                        )

    def test_batch_plan_merges_only_contiguous_mergeable_runs_without_reordering(self):
        def record(name, mergeable):
            return {"nodeName": name, "payload": name.encode(), "mergeable": mergeable, "fields": []}

        records = [
            record("A", False),
            record("B", True),
            record("C", True),
            record("D", False),
            record("E", True),
            record("F", True),
        ]
        batches = preview.build_preview_batches(
            records, merge_supported=True, max_buffer_size=4118, merge_limit=5
        )
        self.assertEqual([b["kind"] for b in batches], ["single", "merge", "single", "merge"])
        self.assertEqual(
            [r["nodeName"] for b in batches for r in b["records"]],
            ["A", "B", "C", "D", "E", "F"],
        )

    def test_invalid_document_or_mode_rejected(self):
        doc = stock_document()
        with self.assertRaisesRegex(ValueError, "unsupported mode"):
            preview.build_preview_records(doc, "missing")
        bad = stock_document()
        eq_cid = proto_nodes(bad)["EQ75Media"]["config"]["standard"]
        bad["configs"][eq_cid]["value"]["bands"][0]["iir_type"] = 99
        with self.assertRaises(ValueError):
            preview.build_preview_records(bad, "standard")


class EqWireSyncTests(unittest.TestCase):
    def test_eq77_full_sync_wire_frames_all_12_records_tail_and_restore(self):
        raw = (Path(__file__).resolve().parents[1] / "reference/unpacked/files/stream.bin").read_bytes()
        stock_block = raw[0x28F6:0x28F6 + 200]
        stock_gain, stock_bypass, stock_count, stock_reserved = struct.unpack_from("<fBBH", stock_block)
        self.assertEqual((stock_bypass, stock_count, stock_reserved), (0, 12, 0))
        self.assertAlmostEqual(stock_gain, 17.7, places=5)

        def eq77_frames(document):
            result = preview.build_preview_records(document, "standard")
            records = [r for r in result["records"] if r["nodeName"] == "EQ77Media"]
            self.assertEqual(len(records), 2)
            self.assertEqual(
                [struct.unpack_from("<I", r["payload"], 24)[0] for r in records],
                [caps.EQ_SPECIAL_CMD, caps.EQ_SPECIAL_SEG_CMD],
            )
            frames = [cfg.frame(r["payload"], sq=sq) for sq, r in enumerate(records, 1)]
            self.assertEqual([len(frame) for frame in frames], [49, 229])
            return frames

        # Independent wire decode: transport framing then command/header/records.
        stock_frames = eq77_frames(stock_document())
        decoded = cfg.parse_reply(b"".join(stock_frames))
        self.assertEqual([(ch, sq) for ch, sq, _ in decoded], [(0x21, 1), (0x21, 2)])
        header_app = decoded[0][2]
        self.assertEqual(
            struct.unpack_from("<IHH16sI", header_app),
            (0x500, 0x737B, 0, b"EQ77Media".ljust(16, b"\0"), 9),
        )
        bypass, gain, count = struct.unpack_from("<ifi", header_app, 28)
        self.assertEqual((bypass, count), (stock_bypass, stock_count))
        self.assertAlmostEqual(gain, stock_gain, places=5)
        records_app = decoded[1][2]
        self.assertEqual(
            struct.unpack_from("<IHH16sI", records_app),
            (0x500, 0x737B, 0, b"EQ77Media".ljust(16, b"\0"), 10),
        )
        self.assertEqual(len(records_app) - 28, 12 * 16)
        rows = list(struct.iter_unpack("<HHiff", records_app[28:]))
        self.assertEqual([row[0] for row in rows], list(range(12)))
        self.assertEqual(struct.pack("<fBBH", gain, bypass, count, 0) + records_app[28:], stock_block)

        # Tail edit (slot 10/11) then restore: independent expected block bytes.
        doc = stock_document()
        cid = proto_nodes(doc)["EQ77Media"]["config"]["standard"]
        doc["configs"][cid]["value"]["bands"][10]["freq"] = 50
        doc["configs"][cid]["value"]["bands"][11]["freq"] = 3800
        edited_frames = eq77_frames(doc)
        decode = cfg.parse_reply(b"".join(edited_frames))
        edited_bypass, edited_gain, edited_count = struct.unpack_from("<ifi", decode[0][2], 28)
        self.assertEqual(edited_bypass, stock_bypass)
        self.assertEqual(edited_count, 12)
        edited_rows = list(struct.iter_unpack("<HHiff", decode[1][2][28:]))
        self.assertEqual([row[0] for row in edited_rows], list(range(12)))
        self.assertEqual(edited_rows[10][2], 50)
        self.assertEqual(edited_rows[11][2], 3800)
        expected = bytearray(stock_block)
        struct.pack_into("<I", expected, 8 + 16 * 10 + 4, 50)
        struct.pack_into("<I", expected, 8 + 16 * 11 + 4, 3800)
        self.assertEqual(
            struct.pack("<fBBH", edited_gain, edited_bypass, edited_count, 0) + decode[1][2][28:],
            bytes(expected),
        )
        restored_frames = eq77_frames(stock_document())
        restored = cfg.parse_reply(b"".join(restored_frames))
        restored_bypass, restored_gain, restored_count = struct.unpack_from("<ifi", restored[0][2], 28)
        self.assertEqual(
            struct.pack("<fBBH", restored_gain, restored_bypass, restored_count, 0) + restored[1][2][28:],
            stock_block,
        )

    def test_multi_node_eq_frames_are_adjacent_ordered_and_preserve_bypass(self):
        doc = stock_document()
        nodes = proto_nodes(doc)
        expected_eq = ["Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media", "EQ77Media", "EQ80Media"]
        result = preview.build_preview_records(doc, "standard")
        records = result["records"]
        positions = {}
        for name in expected_eq:
            matching = [(i, r) for i, r in enumerate(records) if r["nodeName"] == name]
            self.assertEqual(len(matching), 2, name)
            self.assertEqual(matching[1][0], matching[0][0] + 1, name)
            positions[name] = matching[0][0]
            header, seg = matching[0][1], matching[1][1]
            self.assertEqual(header["node"], nodes[name]["id"])
            self.assertEqual(header["node"], seg["node"])
            self.assertFalse(header["mergeable"])
            self.assertFalse(seg["mergeable"])
            self.assertEqual(struct.unpack_from("<I", header["payload"], 24)[0], caps.EQ_SPECIAL_CMD)
            self.assertEqual(struct.unpack_from("<I", seg["payload"], 24)[0], caps.EQ_SPECIAL_SEG_CMD)
            bypass, gain, count = struct.unpack_from("<ifi", header["payload"], 28)
            value = config_value(doc, nodes[name], "standard")
            self.assertEqual(bypass, value["is_bypass"])
            self.assertEqual(bypass, 1 if name == "Eq0Media" else 0)
            self.assertAlmostEqual(gain, value["global_gain"], places=5)
            self.assertEqual(count, 12)
            self.assertEqual(len(seg["payload"]), 28 + 12 * 16)
            self.assertEqual(
                [row[0] for row in struct.iter_unpack("<HHiff", seg["payload"][28:])],
                list(range(12)),
            )
        self.assertEqual([positions[name] for name in expected_eq], sorted(positions.values()))
        for record in records:
            if record["nodeName"] in expected_eq:
                self.assertNotIn(
                    struct.unpack_from("<I", record["payload"], 24)[0],
                    (caps.EQ_SEG_NUM_CMD, caps.EQ_SEG_CMD, caps.EQ_GLOBAL_GAIN_CMD),
                )

    def test_legacy_eq_missing_bypass_is_skipped_with_warning_not_guessed(self):
        doc = stock_document()
        nodes = proto_nodes(doc)
        cid = nodes["EQ75Media"]["config"]["standard"]
        del doc["configs"][cid]["value"]["is_bypass"]
        result = preview.build_preview_records(doc, "standard")
        self.assertEqual(len(result["records"]), 26)
        self.assertFalse(any(r["nodeName"] == "EQ75Media" for r in result["records"]))
        self.assertEqual(len(result["skipped"]), 1)
        skipped = result["skipped"][0]
        self.assertEqual(skipped["node"], "EQ75Media")
        self.assertIn("is_bypass", skipped["reason"])
        self.assertTrue(any("EQ75Media" in w and "is_bypass" in w for w in result["warnings"]))
        self.assertFalse(any(n["name"] == "EQ75Media" for n in result["nodes"]))
        for record in result["records"]:
            self.assertNotIn(
                struct.unpack_from("<I", record["payload"], 24)[0],
                (caps.EQ_SEG_NUM_CMD, caps.EQ_SEG_CMD, caps.EQ_GLOBAL_GAIN_CMD),
            )

        dev = FakeSerialDevice()
        p_open, p_ports = patched_device(dev)
        with p_open, p_ports:
            applied = preview.run_preview(doc, "standard", reply_timeout=0.05, probe_timeout=0.05)
        self.assertEqual(applied["status"], "applied", applied)
        self.assertEqual(applied["batches"], {"total": 26, "attempted": 26, "applied": 26})
        self.assertEqual(len(dev.requests), 1 + 26)
        self.assertFalse(any(
            payload[8:24].split(b"\0")[0] == b"EQ75Media"
            for _sq, payload in dev.requests[1:]
        ))


class FakeDevicePreviewTests(unittest.TestCase):
    def test_preview_reads_fragmented_ack_without_waiting_for_buffer_fill(self):
        class Port:
            def __init__(self):
                self.pending = bytearray()
                self.reads = []

            @property
            def in_waiting(self):
                return min(4, len(self.pending))

            def write(self, data):
                self.reply = cfg.frame(b"OK", sq=1) + cfg.frame(b"OK", sq=2)

            def read(self, n):
                self.reads.append((n, self.in_waiting))
                if not self.pending:
                    self.pending.extend(self.reply)
                chunk = self.pending[:n]
                del self.pending[:n]
                return bytes(chunk)

            def close(self):
                pass

        port = Port()
        session = preview._SerialSession("COM9")
        with patch.dict("sys.modules", {"serial": unittest.mock.Mock(Serial=lambda *a, **kw: port)}):
            session.open()
            try:
                replies = session.exchange(b"test", 2, 0.1)
            finally:
                session.close_quietly()
        self.assertEqual([(sq, data) for _, sq, data in replies], [(2, b"OK")])
        self.assertEqual(port.reads[0], (1, 0))
        self.assertTrue(all(n == available for n, available in port.reads[1:]))

    def test_full_snapshot_applied_over_fake_serial(self):
        doc = stock_document()
        nodes = proto_nodes(doc)
        eq77_cid = nodes["EQ77Media"]["config"]["standard"]
        doc["configs"][eq77_cid]["value"]["bands"][9].update(
            {"freq": 1000.0, "gain_db": -24.0, "q": 0.707, "iir_type": 4}
        )
        doc["configs"][eq77_cid]["value"]["bands"][10]["freq"] = 50
        dev = FakeSerialDevice()
        p_open, p_ports = patched_device(dev)
        with p_open, p_ports:
            result = preview.run_preview(doc, "standard", reply_timeout=0.05, probe_timeout=0.05)
        self.assertEqual(result["status"], "applied", result)
        self.assertIsNone(result["error"])
        self.assertEqual(result["batches"], {"total": 28, "attempted": 28, "applied": 28})
        self.assertEqual(result["recordCount"], 28)
        self.assertEqual(result["skipped"], [])
        self.assertTrue(dev.closed)
        self.assertEqual(len(dev.requests), 1 + 28)

        vbass_value = config_value(doc, nodes["VBassMedia"])
        vbass_reqs = [
            payload for _sq, payload in dev.requests
            if payload[8:24].split(b"\0")[0] == b"VBassMedia"
        ]
        self.assertEqual(vbass_reqs, [preview.make_vbass_payload("VBassMedia", vbass_value)])

        # Merge-capable device still receives no merge frames for formal EQ sync.
        self.assertFalse(any(
            len(payload) >= 8
            and struct.unpack_from("<IHH", payload, 0) == (cfg.EFF_ADJ_CMD, 0, 1)
            for _sq, payload in dev.requests[1:]
        ))
        eq_requests = [
            payload for _sq, payload in dev.requests[1:]
            if payload[:8] == struct.pack("<IHH", cfg.EFF_ADJ_CMD, cfg.NODE_UUID_EQ, 0)
        ]
        self.assertEqual(len(eq_requests), 12)
        self.assertEqual(
            [struct.unpack_from("<I", payload, 24)[0] for payload in eq_requests],
            [caps.EQ_SPECIAL_CMD, caps.EQ_SPECIAL_SEG_CMD] * 6,
        )
        eq77_reqs = [p for p in eq_requests if p[8:24].split(b"\0")[0] == b"EQ77Media"]
        self.assertEqual(len(eq77_reqs), 2)
        bypass, gain, count = struct.unpack_from("<ifi", eq77_reqs[0], 28)
        value = config_value(doc, nodes["EQ77Media"])
        self.assertEqual(bypass, value["is_bypass"])
        self.assertAlmostEqual(gain, value["global_gain"], places=5)
        self.assertEqual(count, 12)
        rows = list(struct.iter_unpack("<HHiff", eq77_reqs[1][28:]))
        self.assertEqual([row[0] for row in rows], list(range(12)))
        self.assertEqual(rows[9][2], 1000)
        self.assertEqual(rows[10][2], 50)
        self.assertEqual(
            rows[10][2:],
            (50, value["bands"][10]["gain_db"], value["bands"][10]["q"]),
        )
        self.assertEqual(rows[11][2], int(round(value["bands"][11]["freq"])))

    def test_merge_and_non_merge_devices_receive_identical_ordered_eq_frames(self):
        doc = stock_document()
        nodes = proto_nodes(doc)
        doc["configs"][nodes["EQ77Media"]["config"]["standard"]]["value"]["bands"][11]["freq"] = 3800
        payloads = {}
        for support_merge in (1, 0):
            dev = FakeSerialDevice(info=basic_info_payload(support_merge=support_merge))
            p_open, p_ports = patched_device(dev)
            with p_open, p_ports:
                result = preview.run_preview(doc, "standard", reply_timeout=0.05, probe_timeout=0.05)
            self.assertEqual(result["status"], "applied", result)
            self.assertEqual(result["batches"], {"total": 28, "attempted": 28, "applied": 28})
            payloads[support_merge] = [payload for _sq, payload in dev.requests[1:]]
        self.assertEqual(payloads[1], payloads[0])
        eq_names = ("Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media", "EQ77Media", "EQ80Media")
        seen = []
        index = 0
        while index < len(payloads[1]):
            payload = payloads[1][index]
            if payload[:8] == struct.pack("<IHH", cfg.EFF_ADJ_CMD, cfg.NODE_UUID_EQ, 0):
                name = payload[8:24].split(b"\0")[0].decode()
                self.assertEqual(name, eq_names[len(seen)])
                self.assertEqual(struct.unpack_from("<I", payload, 24)[0], caps.EQ_SPECIAL_CMD)
                nxt = payloads[1][index + 1]
                self.assertEqual(nxt[8:24].split(b"\0")[0].decode(), name)
                self.assertEqual(struct.unpack_from("<I", nxt, 24)[0], caps.EQ_SPECIAL_SEG_CMD)
                seen.append(name)
                index += 2
            else:
                index += 1
        self.assertEqual(seen, list(eq_names))

    def test_partial_failure_stops_and_reports_batches(self):
        doc = stock_document()
        snapshot = preview.build_preview_records(doc, "standard")
        planned = preview.build_preview_batches(snapshot["records"], merge_supported=True, max_buffer_size=4118, merge_limit=5)
        dev = FakeSerialDevice(fail_preview_at=4)
        p_open, p_ports = patched_device(dev)
        with p_open, p_ports:
            result = preview.run_preview(
                doc, "standard", reply_timeout=0.05, probe_timeout=0.05, merge_limit=5
            )
        self.assertEqual(result["status"], "partial", result)
        self.assertEqual(result["batches"], {"total": len(planned), "attempted": 4, "applied": 3})
        self.assertIn(f"Batch 4/{len(planned)}", result["error"])
        self.assertIn("ER:rejected", result["error"])
        self.assertIn("parameters may already be applied", result["error"])
        self.assertEqual(dev.preview_count, 4)
        self.assertEqual(len(dev.requests), 1 + 4)
        self.assertTrue(dev.closed)

    def test_non_merge_device_falls_back_to_single_frames(self):
        doc = stock_document()
        dev = FakeSerialDevice(info=basic_info_payload(support_merge=0))
        p_open, p_ports = patched_device(dev)
        with p_open, p_ports:
            result = preview.run_preview(doc, "standard", reply_timeout=0.05, probe_timeout=0.05)
        self.assertEqual(result["status"], "applied", result)
        self.assertEqual(result["batches"], {"total": 28, "attempted": 28, "applied": 28})
        self.assertEqual(len(dev.requests), 1 + 28)
        for _sq, payload in dev.requests[1:]:
            self.assertEqual(struct.unpack_from("<I", payload, 0)[0], cfg.EFF_ADJ_CMD)
        self.assertTrue(any(payload[8:24].split(b"\0")[0] == b"VBassMedia" for _sq, payload in dev.requests[1:]))
        for name in ("Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media", "EQ80Media", "EQ77Media"):
            matching = [p for _sq, p in dev.requests[1:] if p[8:24].split(b"\0")[0].decode() == name]
            self.assertEqual(len(matching), 2)
            self.assertEqual(
                [struct.unpack_from("<I", p, 24)[0] for p in matching],
                [caps.EQ_SPECIAL_CMD, caps.EQ_SPECIAL_SEG_CMD],
            )

    def test_no_reply_at_batch_marks_partial(self):
        doc = stock_document()
        dev = FakeSerialDevice(silent_preview=True)
        p_open, p_ports = patched_device(dev)
        trace = []
        with p_open, p_ports:
            result = preview.run_preview(doc, "standard", reply_timeout=0.01, probe_timeout=0.05, trace=trace)
        self.assertTrue(trace[-1]["sent"])
        self.assertEqual(trace[-1]["replies"], [])
        self.assertEqual(trace[-1]["rx"], b"")
        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["batches"], {"total": 28, "attempted": 1, "applied": 0})
        self.assertIn("received no device reply", result["error"])
        self.assertIn("parameters may already be applied", result["error"])
        self.assertTrue(dev.closed)

    def test_connection_failures_are_structured(self):
        doc = stock_document()
        with patch.object(cfg, "find_speaker_ports", lambda: []):
            result = preview.run_preview(doc, "standard")
        self.assertEqual(result["status"], "failed")
        self.assertIn("No normal-mode speaker serial port found", result["error"])

        with patch.object(cfg, "find_speaker_ports", lambda: ["COM3", "COM4"]):
            result = preview.run_preview(doc, "standard")
        self.assertIn("Multiple speaker serial ports found", result["error"])

        with patch.object(cfg, "find_speaker_ports", lambda: ["COM3"]), patch.object(
            cfg, "open_port", side_effect=PermissionError("Access is denied")
        ):
            result = preview.run_preview(doc, "standard")
        self.assertIn("Serial port is busy or access is denied", result["error"])

        dev = FakeSerialDevice(silent=True)
        p_open, p_ports = patched_device(dev)
        with p_open, p_ports:
            result = preview.run_preview(doc, "standard", reply_timeout=0.01, probe_timeout=0.01)
        self.assertEqual(result["status"], "failed")
        self.assertIn("no basic device information was received", result["error"])
        self.assertTrue(dev.closed)

    def test_preview_log_matches_wire_and_latest_flash(self):
        doc = stock_document()
        with tempfile.TemporaryDirectory() as tmp, patch("misp.preview_log.work_root", return_value=Path(tmp)):
            job = Path(tmp) / "jobs/job-test"
            job.mkdir(parents=True)
            (job / "result.json").write_text(json.dumps({
                "op": "sound_flash", "success": True, "status": "unchanged", "finishedAt": 1}))
            (job / "document.json").write_text(json.dumps(doc))
            config_value(doc, proto_nodes(doc)["EQ77Media"])["bands"][10]["freq"] = 50
            payload = {"document": doc, "mode": "standard", "side": "A", "source": "baseline"}
            for failure in (None, 3):
                dev = FakeSerialDevice(fail_preview_at=failure)
                opened, ports = patched_device(dev)
                with opened, ports, patch("misp.preview_log.KEEP", 1):
                    result = worker.dispatch({"op": "preview", "payload": payload})
                files = list((Path(tmp) / "previews").glob("*.json"))
                self.assertEqual(len(files), 1, result["warnings"])
                log = json.loads(files[0].read_bytes())
                self.assertEqual(log["side"], "A")
                self.assertEqual(log["document"], doc)
                self.assertEqual(log["result"]["skipped"], result["skipped"])
                frames = log["exchanges"]
                self.assertEqual([e["tx"] for e in frames],
                                 [cfg.frame(data, sq=sq).hex() for sq, data in dev.requests])
                last = frames[-1]
                tag = "ER:rejected" if failure else "OK"
                self.assertEqual(last["replies"][0]["tag"], tag)
                self.assertEqual(last["rx"], cfg.frame(tag.encode(), ch=0, sq=last["sq"]).hex())
                diff = log["flashComparison"]
                self.assertEqual(diff["requestedChanges"], [
                    {"field": "EQ77Media.bands[10].freq", "flash": 45, "requested": 50}])
                if not failure:
                    self.assertEqual(diff["eqSegmentCounts"]["EQ77Media"], {"flash": 12, "sent": 12})
                    self.assertEqual(sum(len(e["records"]) for e in frames), 28)
                    eq77_records = [
                        record for e in frames for record in e["records"]
                        if record.get("nodeName") == "EQ77Media"
                    ]
                    self.assertEqual(
                        [record["fields"] for record in eq77_records],
                        [["is_bypass", "global_gain", "seg_num"], [f"bands[{i}]" for i in range(12)]],
                    )

    def test_preview_log_failure_does_not_change_device_result(self):
        opened, ports = patched_device(FakeSerialDevice())
        with opened, ports, patch("misp.preview_log.work_root", side_effect=OSError("disk full")):
            result = worker.dispatch({"op": "preview", "payload": {"document": stock_document(), "mode": "bass"}})
        self.assertEqual(result["status"], "applied")
        self.assertIn("disk full", result["warnings"][-1])

    def test_worker_dispatches_preview_without_hardware(self):
        doc = stock_document()
        with tempfile.TemporaryDirectory() as tmp, patch("misp.preview_log.work_root", return_value=Path(tmp)), \
                patch.object(cfg, "find_speaker_ports", lambda: []):
            result = worker.dispatch({"op": "preview", "payload": {"document": doc, "mode": "standard"}})
            log = json.loads(next((Path(tmp) / "previews").glob("*.json")).read_bytes())
            self.assertEqual(log["exchanges"], [])
        self.assertEqual(result["status"], "failed")
        self.assertIn("No normal-mode speaker serial port found", result["error"])
        with self.assertRaisesRegex(ValueError, "unsupported mode"):
            worker.dispatch({"op": "preview", "payload": {"document": doc, "mode": "nope"}})


if __name__ == "__main__":
    unittest.main()
