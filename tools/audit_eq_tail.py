"""Offline EQ tail audit. Run python -m tools.audit_eq_tail from the repo root.

All changes live in memory. This tool neither opens a device nor emits frames
or firmware files. Offsets refer to stream.bin, not the full Flash image.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import struct
from pathlib import Path

from misp import firmware, tuning
from tools.stream_tool import StreamFile

STOCK = Path(__file__).resolve().parents[1] / "reference/dumps/xiaomi_sound_party_stock_dump1.bin"
FIELDS = {"freq": (4, "<I"), "gain_db": (8, "<f")}


def check_edit(raw, doc, cid, slot, field, offsets):
    """Exercise the actual Studio persistence path and independently check every byte."""
    edited = copy.deepcopy(doc)
    band = edited["configs"][cid]["value"]["bands"][slot]
    if field == "freq":
        value = int(band[field]) + (1 if slot == 10 else -1)
    else:
        value = 2 if band[field] != 2 else 3
    band[field] = value
    changed, _, _ = tuning.apply_tuning(raw, edited)
    expected = bytearray(raw)
    delta, fmt = FIELDS[field]
    for off in offsets:
        struct.pack_into(fmt, expected, off + 8 + 16 * slot + delta, value)
    if changed == raw or changed != expected:
        raise ValueError(f"{cid} slot {slot + 1} {field}: unexpected byte changes")
    restored, _, _ = tuning.apply_tuning(changed, doc)
    if restored != raw:
        raise ValueError(f"{cid} slot {slot + 1} {field}: restore mismatch")


def audit(raw):
    sf = StreamFile(raw)
    doc, bindings = tuning.build_projection(sf, "EQ audit", raw)
    descriptors = [d for d in sf.descriptors if d.type == 1]
    for d in descriptors:
        bands = sf.parse_eq(sf.block(d))["bands"]
        if ([b["index"] for b in bands] != list(range(12))
                or [b["iir_type"] for b in bands[-2:]] != [7, 8]
                or any(b["iir_type"] > 6 for b in bands[:10])):
            raise ValueError(f"Unexpected layout at descriptor {d.index}")

    rows = []
    checks = 0
    for cid, entry in doc["configs"].items():
        if entry["kind"] != "eq":
            continue
        offsets = [block["offset"] for block in bindings["configBlocks"][cid]]
        refs = [(node["protocolName"], mode) for node in doc["topology"]["nodes"]
                for mode, ref in node.get("config", {}).items() if ref == cid]
        tail = []
        for slot in (10, 11):
            band = entry["value"]["bands"][slot]
            order = int(band["gain_db"])
            if order < 0 or order != band["gain_db"]:
                raise ValueError(f"{cid}: unexpected filter order")
            tail.append({"slot": slot + 1, "type": band["iir_type"], "Hz": band["freq"],
                         "order": order, "qStored": band["q"],
                         "referenceSections": (order + 1) // 2})
            for field in FIELDS:
                check_edit(raw, doc, cid, slot, field, offsets)
                checks += 1
        rows.append({"config": cid, "references": refs,
                     "blocks": [{"offset": hex(off), "bypass": raw[off + 4],
                                 "slot11": hex(off + 168), "slot12": hex(off + 184)}
                                for off in offsets],
                     "tail": tail,
                     "referenceSections": 10 + sum(b["referenceSections"] for b in tail)})
    return {"streamSha256": hashlib.sha256(raw).hexdigest(), "eqDescriptors": len(descriptors),
            "uniqueDescriptorOffsets": len({sf.block_off(d) for d in descriptors}),
            "mediaConfigs": rows, "editRestoreChecks": checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, default=STOCK)
    args = parser.parse_args()
    raw = args.path.read_bytes()
    if len(raw) == firmware.IMAGE_SIZE:
        raw = firmware.detect_image_layout(raw).stream
    print(json.dumps(audit(raw), indent=2))


if __name__ == "__main__":
    main()
