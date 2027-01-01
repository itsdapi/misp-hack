import copy
import json
import struct
import tempfile
import unittest
from pathlib import Path

from misp import preview
from tools import cfg_tool_probe as cfg
from tools import studio_full_roundtrip as rt

SDK = "jl701n_V100-@20250212-$33cdc64c"


def basic_info_payload():
    buf = bytearray()
    buf += struct.pack("<H", 2)
    buf += b"prog".ljust(32, b"\0")
    buf += SDK.encode().ljust(32, b"\0")
    buf += b"JL701N".ljust(16, b"\0")
    buf += b"0.01".ljust(16, b"\0")
    buf += struct.pack("<H", 4118)
    buf += bytes([1, 2])
    return bytes(buf).ljust(102, b"\0")


def _json_ready(value):
    return json.loads(json.dumps(value, default=lambda item: (
        item.hex() if isinstance(item, (bytes, bytearray)) else str(item)
    )))


def build_records(document):
    snapshot = preview.build_preview_records(document, "standard")
    batches = preview.build_preview_batches(
        snapshot["records"], merge_supported=True, max_buffer_size=4118
    )
    return snapshot, batches


def build_preview_entry(document, *, record_count=28, applied=28, include_ack=True):
    snapshot, batches = build_records(document)
    assert len(snapshot["records"]) == 28 and not snapshot["skipped"]
    assert len(batches) == 28 and all(batch["kind"] == "single" for batch in batches)
    info = basic_info_payload()
    probe_rx = cfg.frame(info, ch=0, sq=1)
    trace = [{
        "sq": 1,
        "kind": "probe",
        "records": [],
        "tx": cfg.frame(cfg.cmd_payload(cfg.OP_QUERY_BASIC_INFO), sq=1),
        "rx": bytearray(probe_rx),
        "sent": True,
        "replies": [{"channel": 0, "payload": info, "tag": None}],
    }]
    for sq, batch in enumerate(batches, start=2):
        frame = cfg.frame(batch["payload"], sq=sq)
        reply_frame = cfg.frame(b"OK", ch=0, sq=sq)
        trace.append({
            "sq": sq,
            "kind": batch["kind"],
            "records": batch["records"],
            "tx": frame,
            "rx": bytearray(reply_frame),
            "sent": True,
            "replies": ([{"channel": 0, "payload": b"OK", "tag": "OK"}]
                        if include_ack else []),
        })
    result = {
        "status": "applied" if applied > 0 else "failed",
        "mode": "standard",
        "recordCount": record_count,
        "nodes": snapshot["nodes"],
        "skipped": [],
        "readonlyNodeCount": snapshot["readonlyNodeCount"],
        "batches": {"total": 28, "attempted": 28, "applied": applied},
        "error": None,
        "warnings": [
            "MDRC1Media: MDRC preview follows the reference SDK and is not hardware-verified."
        ],
        "device": {"protocolVer": 2, "sdkName": SDK},
    }
    return _json_ready({"result": result, "exchanges": trace})


def write_run(directory: Path, docs, **entry_overrides):
    directory.mkdir(parents=True, exist_ok=True)
    for name, doc in zip(rt.EXPECTED_FILES, docs):
        entry = build_preview_entry(doc, **entry_overrides)
        (directory / name).write_text(json.dumps(entry), encoding="utf-8")


class StudioFullRoundtripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock, cls.edited = rt.build_expected_documents()

    def test_verifies_four_previews_and_112_frames(self):
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp) / "studiofull_synthetic"
            write_run(run_dir, [self.stock, self.edited, self.stock, self.stock])
            totals = rt.verify_run(run_dir, stock_document=self.stock, verbose=False)
        self.assertEqual(totals, {"previews": 4, "probes": 4, "tuningFrames": 112})

    def test_rejects_edited_extra_field_change(self):
        bad_edited = copy.deepcopy(self.edited)
        eq77 = next(node for node in bad_edited["topology"]["nodes"]
                    if node.get("protocolName") == "EQ77Media")
        value = bad_edited["configs"][eq77["config"]["standard"]]["value"]
        value["bands"][9]["freq"] = 1000
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp) / "studiofull_bad_edit"
            write_run(run_dir, [self.stock, bad_edited, self.stock, self.stock])
            with self.assertRaisesRegex(ValueError, "TX frame mismatch"):
                rt.verify_run(run_dir, stock_document=self.stock, verbose=False)

    def test_rejects_missing_ack(self):
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp) / "studiofull_missing_ack"
            write_run(run_dir, [self.stock, self.edited, self.stock, self.stock])
            path = run_dir / "preview-2-HP50.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["exchanges"][3]["replies"] = []
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "reply/ACK"):
                rt.verify_run(run_dir, stock_document=self.stock, verbose=False)

    def test_rejects_wrong_batch_count(self):
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp) / "studiofull_bad_batches"
            write_run(run_dir, [self.stock, self.edited, self.stock, self.stock],
                      applied=27)
            with self.assertRaisesRegex(ValueError, "unexpected Preview result"):
                rt.verify_run(run_dir, stock_document=self.stock, verbose=False)

        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp) / "studiofull_missing_exchange"
            write_run(run_dir, [self.stock, self.edited, self.stock, self.stock])
            path = run_dir / "preview-1-stock.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["exchanges"].pop()
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "expected 29 exchanges"):
                rt.verify_run(run_dir, stock_document=self.stock, verbose=False)


if __name__ == "__main__":
    unittest.main()
