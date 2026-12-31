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
        # 6 Media EQ nodes × (global gain + seg_num + 10 live bands) + 1 VBass + 2 Dynamic EQ + 8 MDRC + 5 Media controls = 88 records.
        self.assertEqual(len(result["records"]), 88)
        expected_names = ["HarmonicMedia", "DynamicMedia", "DynamicEQMedia", "Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media", "EQ77Media", "EQ80Media", "MDRC1Media", "MDRC2Media", "Vol_BtmMusic", "StereoWide88E51", "Gain3Media", "Gain4Media", "VBassMedia"]
        self.assertEqual([n["name"] for n in result["nodes"]], expected_names)
        for scope in result["nodes"]:
            self.assertTrue(scope["id"].startswith("n-"))
            self.assertEqual(scope["id"], nodes[scope["name"]]["id"])
            expected_cid = nodes[scope["name"]]["config"]["standard"]
            self.assertEqual(scope["configId"], expected_cid)
        self.assertEqual(len(result["skipped"]), 6)
        self.assertEqual(result["skipped"][0]["fields"], ["bands[10]", "bands[11]"])
        self.assertEqual(result["readonlyNodeCount"], len(doc["topology"]["nodes"]) - 16)
        self.assertEqual(sum("bands 10" in w for w in result["warnings"]), 6)

        eq75 = [r for r in result["records"] if r["nodeName"] == "EQ75Media"]
        self.assertEqual([r["fields"] for r in eq75[:2]], [["global_gain"], ["seg_num"]])
        self.assertEqual(len(eq75), 12)
        seg = eq75[1]["payload"]
        self.assertEqual(struct.unpack_from("<I", seg, 0)[0], cfg.EFF_ADJ_CMD)
        self.assertEqual(struct.unpack_from("<HH", seg, 4), (cfg.NODE_UUID_EQ, 0))
        self.assertEqual(seg[8:24].split(b"\0")[0].decode(), "EQ75Media")
        self.assertEqual(struct.unpack_from("<I", seg, 24)[0], caps.EQ_SEG_NUM_CMD)
        self.assertEqual(struct.unpack_from("<i", seg, 28)[0], 10)

        band0 = next(r for r in eq75 if r["fields"] == ["bands[0]"])
        idx, typ, freq, gain, q = struct.unpack_from("<HHiff", band0["payload"], 28)
        band = config_value(doc, nodes["EQ75Media"], "standard")["bands"][0]
        self.assertEqual(idx, 0)
        self.assertEqual(typ, band["iir_type"])
        self.assertEqual(freq, int(round(band["freq"])))
        self.assertAlmostEqual(gain, band["gain_db"], places=5)
        self.assertAlmostEqual(q, band["q"], places=5)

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

    def test_batch_plan_separates_merge_and_single_frames(self):
        doc = stock_document()
        snapshot = preview.build_preview_records(doc, "standard")
        batches = preview.build_preview_batches(
            snapshot["records"], merge_supported=True, max_buffer_size=4118
        )
        # 6 EQ × (global gain + seg_num) = 12 singles + 1 VBass + 2 Dynamic EQ + 8 MDRC + 5 Media controls = 28 singles;
        # 60 live EQ bands -> one merge frame of 60 records.
        self.assertEqual([b["kind"] for b in batches], ["single"] * 28 + ["merge"])
        self.assertEqual([len(b["records"]) for b in batches], [1] * 28 + [60])
        for merge in batches[-1:]:
            self.assertEqual(struct.unpack_from("<IHH", merge["payload"], 0), (cfg.EFF_ADJ_CMD, 0, 1))

    def test_invalid_document_or_mode_rejected(self):
        doc = stock_document()
        with self.assertRaisesRegex(ValueError, "unsupported mode"):
            preview.build_preview_records(doc, "missing")
        bad = stock_document()
        eq_cid = proto_nodes(bad)["EQ75Media"]["config"]["standard"]
        bad["configs"][eq_cid]["value"]["bands"][0]["iir_type"] = 99
        with self.assertRaises(ValueError):
            preview.build_preview_records(bad, "standard")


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
        dev = FakeSerialDevice()
        p_open, p_ports = patched_device(dev)
        with p_open, p_ports:
            result = preview.run_preview(doc, "standard", reply_timeout=0.05, probe_timeout=0.05)
        self.assertEqual(result["status"], "applied", result)
        self.assertIsNone(result["error"])
        self.assertEqual(result["batches"], {"total": 29, "attempted": 29, "applied": 29})
        self.assertEqual(result["recordCount"], 88)
        self.assertEqual(len(result["skipped"]), 6)
        self.assertTrue(dev.closed)
        self.assertEqual(len(dev.requests), 1 + 29)

        vbass_value = config_value(doc, nodes["VBassMedia"])
        vbass_reqs = [
            payload for _sq, payload in dev.requests
            if payload[8:24].split(b"\0")[0] == b"VBassMedia"
        ]
        self.assertEqual(vbass_reqs, [preview.make_vbass_payload("VBassMedia", vbass_value)])

        merged_blob = b"".join(
            payload for _sq, payload in dev.requests
            if len(payload) >= 8 and struct.unpack_from("<IHH", payload, 0) == (cfg.EFF_ADJ_CMD, 0, 1)
        )
        self.assertIn(b"EQ77Media", merged_blob)
        self.assertIn(b"EQ80Media", merged_blob)
        self.assertIn(b"Eq0Media", merged_blob)
        self.assertIn(struct.pack("<HHiff", 9, 4, 1000, -24.0, 0.707), merged_blob)
        for index in (10, 11):
            b = config_value(doc, nodes["EQ77Media"])["bands"][index]
            self.assertNotIn(
                struct.pack("<HHiff", index, b["iir_type"], int(round(b["freq"])), b["gain_db"], b["q"]),
                merged_blob,
            )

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
        self.assertEqual(result["batches"], {"total": 88, "attempted": 88, "applied": 88})
        self.assertEqual(len(dev.requests), 1 + 88)
        for _sq, payload in dev.requests[1:]:
            self.assertEqual(struct.unpack_from("<I", payload, 0)[0], cfg.EFF_ADJ_CMD)
        self.assertTrue(any(payload[8:24].split(b"\0")[0] == b"VBassMedia" for _sq, payload in dev.requests[1:]))
        for name in ("Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media", "EQ80Media", "EQ77Media"):
            matching = [p for _sq, p in dev.requests[1:] if p[8:24].split(b"\0")[0].decode() == name]
            self.assertEqual(len(matching), 12)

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
        self.assertEqual(result["batches"], {"total": 29, "attempted": 1, "applied": 0})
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
                    self.assertEqual(diff["eqSegmentCounts"]["EQ77Media"], {"flash": 12, "sent": 10})
                    self.assertEqual(sum(len(e["records"]) for e in frames), 88)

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
