"""Offline checks for EQ filter-order RAM experiments. No device I/O.

Reads an order12 experiment directory, independently rebuilds every expected
0x9/0xA TX frame from the stock 200-byte block, checks all OK ACKs and the
final stock restore, then summarizes the acoustic deltas and 44.1 kHz digital
Butterworth order predictions/RMS from response.csv.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import struct
from pathlib import Path

import numpy as np

from tools.cfg_tool_probe import frame
from tools.eq_tail_compare import band, db, inverse_butter

REPO = Path(__file__).resolve().parents[1]
STREAM_SHA256 = "a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5"
NODE_UUID_EQ = 0x737B
EFF_ADJ_CMD = 0x500
SDK_NAME = "jl701n_V100-@20250212-$33cdc64c"

CASES = {
    "nonzero": {
        "node": "EQ77Media",
        "offset": 0x28F6,
        "measures": ("pre", "sync", "HP2", "HP2_stock", "LP3", "restored", "final"),
        "edits": [
            {
                "edit": "HP45 order 3->2",
                "kind": "HP",
                "cutoff_hz": 45.0,
                "highpass": True,
                "old_order": 3,
                "new_order": 2,
                "slot": 10,
                "measure": "HP2",
                "baseline": "sync",
                "bracket_measure": "HP2_stock",
                "bands": (("35-80 Hz", 35.0, 80.0),),
            },
            {
                "edit": "LP4000 order 2->3",
                "kind": "LP",
                "cutoff_hz": 4000.0,
                "highpass": False,
                "old_order": 2,
                "new_order": 3,
                "slot": 11,
                "measure": "LP3",
                "baseline": "HP2_stock",
                "bracket_measure": "restored",
                "bands": (("1000-2500 Hz", 1000.0, 2500.0),
                          ("2500-4500 Hz", 2500.0, 4500.0)),
            },
        ],
    },
    "zero-eq77": {
        "node": "EQ77Media",
        "offset": 0x28F6,
        "measures": ("pre", "sync", "HP0", "HP0_stock", "restored", "final"),
        "edits": [
            {
                "edit": "HP45 order 3->0",
                "kind": "HP",
                "cutoff_hz": 45.0,
                "highpass": True,
                "old_order": 3,
                "new_order": 0,
                "slot": 10,
                "measure": "HP0",
                "baseline": "sync",
                "bracket_measure": "HP0_stock",
                "bands": (("35-80 Hz", 35.0, 80.0),),
            },
        ],
    },
    "zero-eq80": {
        "node": "EQ80Media",
        "offset": 0x29BE,
        "measures": ("pre", "sync", "HP2", "HP2_stock", "restored", "final"),
        "restored_baseline": "sync",
        "final_baseline": "sync",
        "edits": [
            {
                "edit": "HP40 order 0->2",
                "kind": "HP",
                "cutoff_hz": 40.0,
                "highpass": True,
                "old_order": 0,
                "new_order": 2,
                "slot": 10,
                "measure": "HP2",
                "baseline": "sync",
                "bracket_measure": "HP2_stock",
                "bands": (("35-80 Hz", 35.0, 80.0),),
            },
        ],
    },
    "zero-eq80-focused": {
        "node": "EQ80Media",
        "offset": 0x29BE,
        "measures": ("pre", "sync", "HP2a", "stock1", "HP2b", "stock2", "restored", "final"),
        "restored_baseline": "stock2",
        "final_baseline": "stock2",
        "edits": [
            {
                "edit": "HP40 order 0->2 round a",
                "kind": "HP",
                "cutoff_hz": 40.0,
                "highpass": True,
                "old_order": 0,
                "new_order": 2,
                "slot": 10,
                "measure": "HP2a",
                "baseline": "sync",
                "bracket_measure": "stock1",
                "pair_key": "HP40",
                "bands": (("35-80 Hz", 35.0, 80.0),),
            },
            {
                "edit": "HP40 order 0->2 round b",
                "kind": "HP",
                "cutoff_hz": 40.0,
                "highpass": True,
                "old_order": 0,
                "new_order": 2,
                "slot": 10,
                "measure": "HP2b",
                "baseline": "stock1",
                "bracket_measure": "stock2",
                "pair_key": "HP40",
                "bands": (("35-80 Hz", 35.0, 80.0),),
            },
        ],
    },
}

CSV_FIELDS = (
    "case", "edit", "kind", "cutoff_hz", "old_order", "new_order", "slot",
    "metric_band", "band_low_hz", "band_high_hz",
    "measured_bracket_median_db", "measured_simple_median_db",
    "model_median_db", "model_rms_db", "stock_return_median_db",
    "sync_pre_median_db", "restored_median_db", "final_median_db",
    "baseline", "bracket_measure",
    "restored_baseline", "final_baseline",
    "paired_correlation", "model_rms_avg_db",
    "offset_500_2000_db", "model_rms_corrected_db",
)


def _wire_payload(node: str, cmd: int, body: bytes) -> bytes:
    return (struct.pack("<IHH16sI", EFF_ADJ_CMD, NODE_UUID_EQ, 0,
                        node.encode("ascii").ljust(16, b"\0"), cmd) + body)


def expected_packet(node: str, cmd: int, body: bytes, sq: int) -> bytes:
    packet = frame(_wire_payload(node, cmd, body), sq=sq)
    expected_len = {9: 49, 10: 229}.get(cmd)
    if expected_len is None or len(packet) != expected_len:
        raise ValueError(f"unexpected {cmd:#x} frame length {len(packet)}")
    return packet


def parse_stock_block(block: bytes) -> tuple[float, int, int, bytes]:
    if len(block) != 200:
        raise ValueError(f"expected 200-byte EQ block, got {len(block)}")
    gain, bypass, count, _reserved = struct.unpack_from("<fBBH", block, 0)
    if count != 12:
        raise ValueError(f"unexpected EQ record count {count}")
    records = block[8:]
    indices = [row[0] for row in struct.iter_unpack("<HHiff", records)]
    if indices != list(range(12)):
        raise ValueError(f"unexpected EQ record indices: {indices}")
    return gain, bypass, int(count), records


def edit_order_records(records: bytes, slot: int, new_order: float) -> bytes:
    """Change only the target record's +8 float order field."""
    if len(records) != 192:
        raise ValueError(f"expected 12 records (192 bytes), got {len(records)}")
    if not 0 <= slot < 12:
        raise ValueError(f"invalid slot {slot}")
    offset = slot * 16 + 8
    changed = bytearray(records)
    struct.pack_into("<f", changed, offset, float(new_order))
    changed = bytes(changed)
    if changed[:offset] != records[:offset] or changed[offset + 4:] != records[offset + 4:]:
        raise ValueError("order edit modified bytes outside the target +8 float")
    return changed


def build_expected_frames(case: str, block: bytes) -> list[tuple[int, bytes]]:
    """Independently rebuild the exact ordered (subcommand, body) TX list."""
    spec = CASES[case]
    gain, bypass, count, records = parse_stock_block(block)
    header = struct.pack("<ifi", bypass, gain, count)
    if case == "nonzero":
        if [row[0] for row in struct.iter_unpack("<HHiff", records)] != list(range(12)):
            raise ValueError("unexpected record order")
        _require_order(records, 10, 3.0)
        _require_order(records, 11, 2.0)
        r10 = edit_order_records(records, 10, 2.0)
        r11 = edit_order_records(records, 11, 3.0)
        return [
            (9, header), (10, records),
            (10, r10), (10, records),
            (10, r11),
            (9, header), (10, records),
            (9, header), (10, records),
        ]
    if case == "zero-eq77":
        _require_order(records, 10, 3.0)
        r10 = edit_order_records(records, 10, 0.0)
        return [
            (9, header), (10, records),
            (10, r10), (10, records),
            (9, header), (10, records),
            (9, header), (10, records),
        ]
    if case == "zero-eq80":
        _require_order(records, 10, 0.0)
        r10 = edit_order_records(records, 10, 2.0)
        return [
            (9, header), (10, records),
            (10, r10), (10, records),
            (9, header), (10, records),
            (9, header), (10, records),
        ]
    if case == "zero-eq80-focused":
        _require_order(records, 10, 0.0)
        r10 = edit_order_records(records, 10, 2.0)
        return [
            (9, header), (10, records),
            (10, r10), (10, records),
            (10, r10), (10, records),
            (9, header), (10, records),
            (9, header), (10, records),
        ]
    raise ValueError(f"unsupported case {case!r}")


def _require_order(records: bytes, slot: int, order: float) -> None:
    actual = struct.unpack_from("<f", records, slot * 16 + 8)[0]
    if not np.isclose(actual, order, atol=1e-6):
        raise ValueError(f"slot {slot} stock order is {actual}, expected {order}")


def parse_events_log(path: Path) -> tuple[list[str], list[str]]:
    tx: list[str] = []
    rx: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if " " not in line:
            continue
        _, event = line.split(" ", 1)
        if event.startswith("TX "):
            tx.append(event[3:].strip())
        elif event.startswith("RX "):
            rx.append(event[3:].strip())
    return tx, rx


def verify_log(path: Path, case: str, block: bytes) -> int:
    """Verify every TX frame, every exact OK ACK, and the final stock restore."""
    spec = CASES[case]
    node = spec["node"]
    expected = build_expected_frames(case, block)
    tx, rx = parse_events_log(path)
    if len(tx) != len(expected) or len(rx) != len(expected):
        raise ValueError(
            f"{path}: expected {len(expected)} TX/RX pairs, found {len(tx)}/{len(rx)}"
        )
    for sq, ((cmd, body), tx_text, rx_text) in enumerate(zip(expected, tx, rx), start=2):
        packet = expected_packet(node, cmd, body, sq)
        try:
            actual = bytes.fromhex(tx_text)
        except ValueError as error:
            raise ValueError(f"{path}: invalid TX hex at frame {sq}") from error
        if actual != packet:
            raise ValueError(f"{path}: TX frame {sq} does not match expected bytes")
        expected_rx = str([(0, sq, b"OK")])
        if rx_text != expected_rx:
            raise ValueError(f"{path}: frame {sq} ACK mismatch: {rx_text!r}")
    gain, bypass, count, records = parse_stock_block(block)
    header = struct.pack("<ifi", bypass, gain, count)
    if expected[-2:] != [(9, header), (10, records)]:
        raise ValueError(f"{path}: final full stock restore frames missing")
    return len(expected)


def _select_run_dir(root: Path, case: str, run_dir: Path | None) -> Path:
    if run_dir is not None:
        if not run_dir.is_dir():
            raise ValueError(f"run directory does not exist: {run_dir}")
        return run_dir
    matches = sorted(path for path in root.glob(f"order12_{case}_*") if path.is_dir())
    if len(matches) != 1:
        raise ValueError(
            f"expected exactly one order12_{case}_* directory under {root}, "
            f"found {len(matches)}; pass --run-dir explicitly"
        )
    return matches[0]


def load_reference_block(case: str, stream: Path) -> bytes:
    raw = stream.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != STREAM_SHA256:
        raise ValueError(f"{stream}: unexpected stream SHA-256 {digest}")
    offset = CASES[case]["offset"]
    block = raw[offset:offset + 200]
    parse_stock_block(block)
    return block


def load_response(path: Path, case: str) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    spec = CASES[case]
    data = np.genfromtxt(path, delimiter=",", names=True)
    fields = data.dtype.names or ()
    if "Hz" not in fields:
        raise ValueError(f"{path}: missing Hz column")
    missing = [name for name in spec["measures"] if name not in fields]
    if missing:
        raise ValueError(f"{path}: missing measurement columns {missing}")
    f = np.asarray(data["Hz"], dtype=float)
    if not np.all(np.isfinite(f)) or np.any(np.diff(f) <= 0):
        raise ValueError(f"{path}: invalid frequency grid")
    curves = {}
    for name in spec["measures"]:
        values = np.asarray(data[name], dtype=float)
        if len(values) != len(f) or not np.all(np.isfinite(values)):
            raise ValueError(f"{path}: invalid curve {name}")
        curves[name] = values
    return f, curves


def _median(values: np.ndarray, f: np.ndarray, lo: float, hi: float) -> float:
    mask = band(f, (lo, hi))
    if not mask.any():
        raise ValueError(f"no frequency samples in {lo}-{hi} Hz")
    return float(np.median(values[mask]))


def order_filter_db(f: np.ndarray, cutoff: float, order: int, highpass: bool) -> np.ndarray:
    """Single-filter magnitude response in dB (order 0 is unity)."""
    return db(inverse_butter(f, cutoff, order, highpass))


def order_prediction_db(
    f: np.ndarray, cutoff: float, old_order: int, new_order: int, highpass: bool
) -> np.ndarray:
    """Predicted new/old response ratio for an order change at fixed cutoff."""
    old = inverse_butter(f, cutoff, old_order, highpass)
    new = inverse_butter(f, cutoff, new_order, highpass)
    return db(old / new)


def analyze_case(
    case: str, f: np.ndarray, curves: dict[str, np.ndarray]
) -> list[dict[str, object]]:
    spec = CASES[case]
    restored_baseline = spec.get("restored_baseline", "sync")
    final_baseline = spec.get("final_baseline", "sync")
    restored_delta = curves["restored"] - curves[restored_baseline]
    final_delta = curves["final"] - curves[final_baseline]
    sync_pre = curves["sync"] - curves["pre"]

    calculated = []
    for edit in spec["edits"]:
        measured = curves[edit["measure"]]
        baseline = curves[edit["baseline"]]
        bracket_other = curves[edit["bracket_measure"]]
        simple_delta = measured - baseline
        bracket_delta = measured - (baseline + bracket_other) / 2.0
        prediction = order_prediction_db(
            f, edit["cutoff_hz"], edit["old_order"], edit["new_order"], edit["highpass"]
        )
        stock_return = curves[edit["bracket_measure"]] - baseline
        calculated.append((edit, simple_delta, bracket_delta, prediction, stock_return))

    paired: dict[tuple[str, str], tuple[float, float]] = {}
    grouped: dict[str, list] = {}
    for item in calculated:
        key = item[0].get("pair_key")
        if key:
            grouped.setdefault(key, []).append(item)
    for key, items in grouped.items():
        if len(items) != 2:
            raise ValueError(f"expected two paired rounds for {key}, got {len(items)}")
        (edit_a, _, bracket_a, pred_a, _), (edit_b, _, bracket_b, pred_b, _) = items
        if not np.allclose(pred_a, pred_b) or edit_a["bands"] != edit_b["bands"]:
            raise ValueError(f"paired rounds {key} do not share model/bands")
        for band_name, lo, hi in edit_a["bands"]:
            mask = band(f, (lo, hi))
            if not mask.any():
                raise ValueError(f"no frequency samples in {lo}-{hi} Hz")
            corr = float(np.corrcoef(bracket_a[mask], bracket_b[mask])[0, 1])
            average = (bracket_a + bracket_b) / 2.0
            avg_rms = float(np.sqrt(np.mean((average[mask] - pred_a[mask]) ** 2)))
            paired[(key, band_name)] = (corr, avg_rms)

    rows: list[dict[str, object]] = []
    for edit, simple_delta, bracket_delta, prediction, stock_return in calculated:
        pair_key = edit.get("pair_key")
        for band_name, lo, hi in edit["bands"]:
            mask = band(f, (lo, hi))
            if not mask.any():
                raise ValueError(f"no frequency samples in {lo}-{hi} Hz")
            rms = float(np.sqrt(np.mean((bracket_delta[mask] - prediction[mask]) ** 2)))
            paired_info = paired.get((pair_key, band_name)) if pair_key else None
            offset = None
            corrected_rms = None
            if case == "nonzero":
                offset_mask = band(f, (500.0, 2000.0))
                if not offset_mask.any():
                    raise ValueError("no frequency samples in 500-2000 Hz")
                offset = float(np.median((bracket_delta - prediction)[offset_mask]))
                corrected_rms = float(np.sqrt(np.mean(
                    (bracket_delta - offset - prediction)[mask] ** 2
                )))
            rows.append({
                "case": case,
                "edit": edit["edit"],
                "kind": edit["kind"],
                "cutoff_hz": edit["cutoff_hz"],
                "old_order": edit["old_order"],
                "new_order": edit["new_order"],
                "slot": edit["slot"],
                "metric_band": band_name,
                "band_low_hz": lo,
                "band_high_hz": hi,
                "measured_bracket_median_db": round(_median(bracket_delta, f, lo, hi), 5),
                "measured_simple_median_db": round(_median(simple_delta, f, lo, hi), 5),
                "model_median_db": round(float(np.median(prediction[mask])), 5),
                "model_rms_db": round(rms, 5),
                "stock_return_median_db": round(_median(stock_return, f, lo, hi), 5),
                "sync_pre_median_db": round(_median(sync_pre, f, lo, hi), 5),
                "restored_median_db": round(_median(restored_delta, f, lo, hi), 5),
                "final_median_db": round(_median(final_delta, f, lo, hi), 5),
                "baseline": edit["baseline"],
                "bracket_measure": edit["bracket_measure"],
                "restored_baseline": restored_baseline,
                "final_baseline": final_baseline,
                "paired_correlation": round(paired_info[0], 5) if paired_info else None,
                "model_rms_avg_db": round(paired_info[1], 5) if paired_info else None,
                "offset_500_2000_db": round(offset, 5) if offset is not None else None,
                "model_rms_corrected_db": (
                    round(corrected_rms, 5) if corrected_rms is not None else None
                ),
            })
    return rows


def analyze_run(
    case: str,
    run_dir: Path,
    out: Path,
    *,
    block: bytes | None = None,
    stream: Path | None = None,
) -> list[dict[str, object]]:
    if block is None:
        if stream is None:
            raise ValueError("a stock stream or explicit block is required")
        block = load_reference_block(case, stream)
    frame_count = verify_log(run_dir / "events.log", case, block)
    f, curves = load_response(run_dir / "response.csv", case)
    rows = analyze_case(case, f, curves)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{run_dir}: {frame_count} TX frames and ACKs verified; final restore OK")
    for row in rows:
        extra = ""
        if row.get("paired_correlation") is not None:
            extra += (
                f", pair corr {row['paired_correlation']:.5f}, "
                f"avg RMS {row['model_rms_avg_db']:.4f} dB"
            )
        if row.get("offset_500_2000_db") is not None:
            extra += (
                f", offset500-2000 {row['offset_500_2000_db']:+.5f} dB, "
                f"corrected RMS {row['model_rms_corrected_db']:.4f} dB"
            )
        print(
            f"{case} {row['edit']} {row['metric_band']}: "
            f"bracket {row['measured_bracket_median_db']:+.4f} dB "
            f"(simple {row['measured_simple_median_db']:+.4f}), "
            f"model {row['model_median_db']:+.4f} dB, "
            f"RMS {row['model_rms_db']:.4f} dB{extra}, "
            f"stock return {row['stock_return_median_db']:+.4f}, "
            f"restored-{row['restored_baseline']} {row['restored_median_db']:+.4f}, "
            f"final-{row['final_baseline']} {row['final_median_db']:+.4f}, "
            f"sync-pre {row['sync_pre_median_db']:+.4f}"
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("builds/sweep/mac100"))
    parser.add_argument("--case", choices=sorted(CASES), required=True)
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stream", type=Path, required=True,
                        help="stock unpacked stream.bin")
    args = parser.parse_args(argv)
    run_dir = _select_run_dir(args.root, args.case, args.run_dir)
    analyze_run(args.case, run_dir, args.out, stream=args.stream)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
