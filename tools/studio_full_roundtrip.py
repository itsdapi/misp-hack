"""Offline verification for studiofull production Preview logs. No device I/O.

Reads the four preview JSON files from a studiofull_* directory, checks each
probe plus 28 ordered single-node tuning ACKs against production
build_preview_records/build_preview_batches, verifies the edited trace differs
from stock only at EQ77Media slot10 frequency, and confirms the last call
restored the full stock Document.
"""
from __future__ import annotations

import argparse
import copy
import json
import struct
from pathlib import Path

from misp import firmware, preview
from tools import cfg_tool_probe as cfg

REPO = Path(__file__).resolve().parents[1]
STOCK_DUMP = REPO / "reference/dumps/xiaomi_sound_party_stock_dump1.bin"
EXPECTED_RECORDS = 28
EXPECTED_BATCHES = {"total": 28, "attempted": 28, "applied": 28}
EQ_UUID = 0x737B
EFF_ADJ_CMD = 0x500
EQ_SPECIAL_SEG_CMD = 0xA
EXPECTED_FILES = (
    "preview-1-stock.json",
    "preview-2-HP50.json",
    "preview-3-restore.json",
    "preview-4-final-restore.json",
)
_STOCK_CACHE = None


def _stock_document():
    global _STOCK_CACHE
    if _STOCK_CACHE is None:
        _STOCK_CACHE = firmware.load_firmware(str(STOCK_DUMP))["document"]
    return copy.deepcopy(_STOCK_CACHE)


def build_expected_documents(stock_document=None):
    stock = copy.deepcopy(stock_document) if stock_document is not None else _stock_document()
    edited = copy.deepcopy(stock)
    eq77 = next(node for node in edited["topology"]["nodes"]
                if node.get("protocolName") == "EQ77Media")
    cid = eq77["config"]["standard"]
    value = edited["configs"][cid]["value"]
    if int(round(value["bands"][10]["freq"])) != 45:
        raise ValueError("unexpected stock EQ77Media slot10 frequency")
    value["bands"][10]["freq"] = 50
    _assert_only_edited_field(stock, edited, cid)
    return stock, edited


def _assert_only_edited_field(stock, edited, eq77_cid):
    if stock["topology"] != edited["topology"] or stock["modes"] != edited["modes"]:
        raise ValueError("edited Document changed topology or modes")
    if set(stock["configs"]) != set(edited["configs"]):
        raise ValueError("edited Document changed config IDs")
    for cid, base_entry in stock["configs"].items():
        entry = edited["configs"][cid]
        if cid != eq77_cid:
            if entry != base_entry:
                raise ValueError(f"edited Document changed unrelated config {cid}")
            continue
        if entry.get("kind") != base_entry.get("kind") or entry["kind"] != "eq":
            raise ValueError("edited EQ77Media config kind changed")
        base_value = base_entry["value"]
        value = entry["value"]
        if base_value.get("global_gain") != value.get("global_gain"):
            raise ValueError("edited EQ77Media global_gain changed")
        if base_value.get("is_bypass") != value.get("is_bypass"):
            raise ValueError("edited EQ77Media is_bypass changed")
        if len(base_value["bands"]) != len(value["bands"]):
            raise ValueError("edited EQ77Media band count changed")
        for index, (before, after) in enumerate(zip(base_value["bands"], value["bands"])):
            if before == after:
                continue
            if index != 10 or set(before) != set(after):
                raise ValueError(f"edited EQ77Media band {index} changed beyond slot10 freq")
            diffs = [key for key in before if before[key] != after[key]]
            if diffs != ["freq"] or int(round(before["freq"])) != 45 or int(round(after["freq"])) != 50:
                raise ValueError("edited EQ77Media slot10 must only change frequency 45->50")


def _expected_batches(document):
    snapshot = preview.build_preview_records(document, "standard")
    if len(snapshot["records"]) != EXPECTED_RECORDS or snapshot["skipped"]:
        raise ValueError(
            f"unexpected production records: {len(snapshot['records'])}, "
            f"skipped={snapshot['skipped']}"
        )
    batches = preview.build_preview_batches(
        snapshot["records"], merge_supported=True, max_buffer_size=4118
    )
    if (len(batches) != EXPECTED_RECORDS
            or any(batch["kind"] != "single" for batch in batches)
            or [batch["records"][0] for batch in batches] != snapshot["records"]):
        raise ValueError("unexpected production batch plan")
    return batches


def _assert_edited_frame_difference(stock_batches, edited_batches):
    stock = [batch["payload"] for batch in stock_batches]
    edited = [batch["payload"] for batch in edited_batches]
    if len(stock) != len(edited):
        raise ValueError("stock/edited batch counts differ")
    diffs = [index for index, (a, b) in enumerate(zip(stock, edited)) if a != b]
    if len(diffs) != 1:
        raise ValueError(f"edited preview should change exactly one frame, found {len(diffs)}")
    index = diffs[0]
    before, after = stock[index], edited[index]
    if len(before) != 220 or len(after) != 220:
        raise ValueError("edited EQ frame is not the expected 220-byte 0xA payload")
    if (struct.unpack_from("<I", before, 0)[0] != EFF_ADJ_CMD
            or struct.unpack_from("<H", before, 4)[0] != EQ_UUID
            or before[8:24].split(b"\0", 1)[0] != b"EQ77Media"
            or struct.unpack_from("<I", before, 24)[0] != EQ_SPECIAL_SEG_CMD):
        raise ValueError("edited frame is not EQ77Media 0xA records")
    if before[:24] != after[:24] or before[24:28] != after[24:28]:
        raise ValueError("edited frame header changed")
    allowed = range(28 + 10 * 16 + 4, 28 + 10 * 16 + 8)
    for pos, (a, b) in enumerate(zip(before, after)):
        if a != b and pos not in allowed:
            raise ValueError(f"edited frame changed byte outside slot10 freq: {pos}")
    if (struct.unpack_from("<I", before, 28 + 10 * 16 + 4)[0] != 45
            or struct.unpack_from("<I", after, 28 + 10 * 16 + 4)[0] != 50):
        raise ValueError("edited slot10 frequency is not 45->50")


def _hex_bytes(value, where):
    if not isinstance(value, str):
        raise ValueError(f"{where}: expected hex string")
    try:
        return bytes.fromhex(value)
    except ValueError as error:
        raise ValueError(f"{where}: invalid hex") from error


def _verify_reply(event, sq, payload, where, *, require_ok_tag):
    replies = event.get("replies")
    if not isinstance(replies, list) or len(replies) != 1:
        raise ValueError(f"{where}: expected exactly one reply/ACK")
    reply = replies[0]
    if not isinstance(reply, dict) or reply.get("channel") != 0:
        raise ValueError(f"{where}: unexpected reply channel")
    reply_payload = _hex_bytes(reply.get("payload"), f"{where} reply payload")
    if reply_payload != payload:
        raise ValueError(f"{where}: ACK payload mismatch")
    if require_ok_tag:
        if reply.get("tag") != "OK" or reply_payload != b"OK":
            raise ValueError(f"{where}: missing OK ACK")
    rx = event.get("rx")
    if rx is not None:
        rx_bytes = _hex_bytes(rx, f"{where} rx")
        parsed = cfg.parse_reply(rx_bytes)
        if not any(ch == 0 and seq == sq and body == payload for ch, seq, body in parsed):
            raise ValueError(f"{where}: RX bytes do not contain expected reply")


def _verify_preview(path: Path, batches):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"{path.name}: invalid preview JSON") from error
    if not isinstance(data, dict) or "result" not in data or "exchanges" not in data:
        raise ValueError(f"{path.name}: missing result/exchanges")
    result = data["result"]
    if not isinstance(result, dict):
        raise ValueError(f"{path.name}: invalid result object")
    if (result.get("status") != "applied" or result.get("error") is not None
            or result.get("recordCount") != EXPECTED_RECORDS
            or result.get("batches") != EXPECTED_BATCHES
            or result.get("skipped")):
        raise ValueError(f"{path.name}: unexpected Preview result {result.get('status')}/{result.get('batches')}")
    exchanges = data["exchanges"]
    expected_exchanges = 1 + EXPECTED_RECORDS
    if not isinstance(exchanges, list) or len(exchanges) != expected_exchanges:
        raise ValueError(
            f"{path.name}: expected {expected_exchanges} exchanges, got "
            f"{len(exchanges) if isinstance(exchanges, list) else 'non-list'}"
        )

    probe = exchanges[0]
    if (not isinstance(probe, dict) or probe.get("kind") != "probe"
            or probe.get("sq") != 1 or probe.get("sent") is not True
            or probe.get("records") != []):
        raise ValueError(f"{path.name}: invalid basic-info probe exchange")
    expected_probe_tx = cfg.frame(cfg.cmd_payload(cfg.OP_QUERY_BASIC_INFO), sq=1)
    if _hex_bytes(probe.get("tx"), f"{path.name} probe tx") != expected_probe_tx:
        raise ValueError(f"{path.name}: basic-info probe TX mismatch")
    replies = probe.get("replies")
    if (not isinstance(replies, list) or len(replies) != 1
            or not isinstance(replies[0], dict)):
        raise ValueError(f"{path.name} probe: expected exactly one reply/ACK")
    probe_reply = _hex_bytes(replies[0].get("payload"), f"{path.name} probe reply")
    _verify_reply(probe, 1, probe_reply, f"{path.name} probe", require_ok_tag=False)
    probe_info = cfg.decode_basic_info(probe_reply)
    if probe_info is None:
        raise ValueError(f"{path.name}: probe reply is not basic device info")

    tuning = exchanges[1:]
    for offset, (event, batch) in enumerate(zip(tuning, batches)):
        sq = offset + 2
        where = f"{path.name} frame {sq}"
        if not isinstance(event, dict):
            raise ValueError(f"{where}: invalid exchange")
        if (event.get("sq") != sq or event.get("sent") is not True
                or event.get("kind") != batch["kind"]
                or len(event.get("records") or []) != len(batch["records"])):
            raise ValueError(f"{where}: exchange order/kind/record mismatch")
        expected_frame = cfg.frame(batch["payload"], sq=sq)
        if _hex_bytes(event.get("tx"), f"{where} tx") != expected_frame:
            raise ValueError(f"{where}: TX frame mismatch for production order")
        _verify_reply(event, sq, b"OK", where, require_ok_tag=True)
    return {"probe": 1, "tuning": len(tuning), "probeInfo": probe_info}


def verify_run(run_dir: Path, *, stock_document=None, verbose=True):
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise ValueError(f"run directory does not exist: {run_dir}")
    files = [path for path in sorted(run_dir.glob("preview-*.json"))]
    if len(files) != 4:
        raise ValueError(f"expected 4 preview JSON files, found {len(files)}")
    names = tuple(path.name for path in files)
    if names != EXPECTED_FILES:
        raise ValueError(f"unexpected preview file names/order: {names}")
    stock, edited = build_expected_documents(stock_document)
    stock_batches = _expected_batches(stock)
    edited_batches = _expected_batches(edited)
    _assert_edited_frame_difference(stock_batches, edited_batches)

    first_info = None
    totals = {"previews": 0, "probes": 0, "tuningFrames": 0}
    docs_batches = (stock_batches, edited_batches, stock_batches, stock_batches)
    for path, batches, expect_stock in zip(files, docs_batches, (True, False, True, True)):
        counts = _verify_preview(path, batches)
        info = counts["probeInfo"]
        if first_info is None:
            first_info = info
        elif info.get("sdkName") != first_info.get("sdkName"):
            raise ValueError(f"{path.name}: basic-info sdkName changed across previews")
        totals["previews"] += 1
        totals["probes"] += counts["probe"]
        totals["tuningFrames"] += counts["tuning"]
        if verbose:
            print(
                f"{path.name}: basic-info probe OK; "
                f"{counts['tuning']} tuning frames/ACKs OK "
                f"({'stock' if expect_stock else 'edited EQ77 slot10 45->50'})"
            )
    if totals["tuningFrames"] != 4 * EXPECTED_RECORDS or totals["probes"] != 4:
        raise ValueError(f"unexpected totals: {totals}")
    if verbose:
        print(
            f"PASS: 4 previews, {totals['probes']} basic-info probes, "
            f"{totals['tuningFrames']} tuning frames with OK ACKs; final stock restored"
        )
    return totals


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", nargs="?", type=Path)
    parser.add_argument("--run-dir", dest="run_dir_opt", type=Path)
    args = parser.parse_args(argv)
    if args.run_dir is not None and args.run_dir_opt is not None:
        parser.error("provide either positional run_dir or --run-dir, not both")
    run_dir = args.run_dir or args.run_dir_opt
    if run_dir is None:
        parser.error("a studiofull run directory is required")
    verify_run(run_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
