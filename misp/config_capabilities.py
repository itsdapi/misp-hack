"""Configuration-kind live Preview capability registry for MISP Studio.

Hardware protocol facts (UUIDs, subcommands, struct layouts, online cache
limits) live here and are keyed by configuration *kind*, never by node
instance ID. Wire names come from each node's ``protocolName`` in the
Document; values come from ``config["value"]``.
"""
from __future__ import annotations

import struct
from typing import Any

from functools import partial
from misp import profile, media_effects
from misp.codecs import dynamic_live_block, mdrc_live_parts

EFF_ADJ_CMD = 0x500
NODE_UUID_EQ = 0x737B
NODE_UUID_VBASS = 0xB0D5
EQ_SEG_NUM_CMD = 0x3
EQ_SEG_CMD = 0x7
EQ_GLOBAL_GAIN_CMD = 0x8
EQ_IS_BYPASS_CMD = 0x2
EQ_SPECIAL_CMD = 0x9
EQ_SPECIAL_SEG_CMD = 0xA

VBASS_FIELDS = ("is_bypass", "ratio", "boost", "fc", "keep_low_freq")
# The verified live VBass frame carries the seven reserved stock ints (all 30)
# after the five tunable fields.
VBASS_RESERVED = (30, 30, 30, 30, 30, 30, 30)


def _name_bytes(node_name: str) -> bytes:
    return node_name.encode("ascii").ljust(16, b"\0")[:16]


def eq_record_payload(node_name: str, sub_cmd: int, data: bytes) -> bytes:
    """Single-node EFF_ADJ_CMD payload for one EQ record."""
    return (
        struct.pack("<I", EFF_ADJ_CMD)
        + struct.pack("<HH", NODE_UUID_EQ, 0)
        + _name_bytes(node_name)
        + struct.pack("<I", sub_cmd)
        + data
    )


def _pack_eq_band(index: int, band: dict[str, Any]) -> bytes:
    return struct.pack(
        "<HHiff",
        int(index) & 0xFFFF,
        int(band["iir_type"]) & 0xFFFF,
        int(round(float(band["freq"]))),
        float(band["gain_db"]),
        float(band["q"]),
    )


def make_eq_band_payload(node_name: str, band: dict[str, Any]) -> bytes:
    """Legacy single-band EQ_SEG_CMD (0x7) payload; protocol helper only."""
    index = int(band.get("index", 0))
    return eq_record_payload(node_name, EQ_SEG_CMD, _pack_eq_band(index, band))


def make_eq_special_payload(node_name: str, is_bypass: int, global_gain: float, seg_num: int) -> bytes:
    """EQ_SPECIAL_CMD (0x9): preserved bypass, global gain and record count."""
    data = struct.pack("<ifi", int(is_bypass), float(global_gain), int(seg_num))
    return eq_record_payload(node_name, EQ_SPECIAL_CMD, data)


def make_eq_special_seg_payload(node_name: str, bands: list[dict[str, Any]]) -> bytes:
    """EQ_SPECIAL_SEG_CMD (0xA): all band records in original slot order."""
    data = b"".join(_pack_eq_band(index, band) for index, band in enumerate(bands))
    return eq_record_payload(node_name, EQ_SPECIAL_SEG_CMD, data)


def make_eq_global_gain_payload(node_name: str, gain_db: float) -> bytes:
    return eq_record_payload(node_name, EQ_GLOBAL_GAIN_CMD, struct.pack("<f", float(gain_db)))


def make_eq_seg_num_payload(node_name: str, seg_num: int) -> bytes:
    return eq_record_payload(node_name, EQ_SEG_NUM_CMD, struct.pack("<i", int(seg_num)))


def make_vbass_payload(node_name: str, config: dict[str, Any]) -> bytes:
    """Full VBass live payload (verified in the 2026-12-21 hardware session)."""
    values = [int(config[key]) for key in VBASS_FIELDS]
    data = struct.pack("<12i", *(values + list(VBASS_RESERVED)))
    return (
        struct.pack("<I", EFF_ADJ_CMD)
        + struct.pack("<HH", NODE_UUID_VBASS, 0)
        + _name_bytes(node_name)
        + data
    )


def _merge_inner(payload: bytes) -> bytes:
    """Build one merge inner record: uuid + reserve + name + type + data."""
    # A single-node payload is: cmd(4) + uuid(2) + reserve(2) + name(16) + type(4) + data
    return payload[4:]


def build_merge_payload(records: list[bytes], chunk_size: int = 60) -> list[bytes]:
    """Split single-node EQ payloads into EFF_NODE_MERGE_UPDATE frames."""
    chunks: list[bytes] = []
    for index in range(0, len(records), max(1, chunk_size)):
        part = records[index:index + max(1, chunk_size)]
        header = struct.pack("<IHH", EFF_ADJ_CMD, 0, 1)
        body = bytearray()
        for payload in part:
            inner = _merge_inner(payload)
            body += struct.pack("<H", len(inner)) + inner
        chunks.append(header + bytes(body))
    return chunks


def _expand_eq(wire_name: str, node: dict[str, Any], config_id: str, value: dict[str, Any]) -> dict[str, Any]:
    node_id = node["id"]
    bands = value["bands"]
    # Preview mirrors the verified full-table RAM sequence: one non-mergeable
    # 0x9 header (preserved bypass, global gain, record count), then one
    # non-mergeable 0xA frame with every record in original slot order.
    records = [
        {
            "node": node_id,
            "nodeName": wire_name,
            "nodeType": node["type"],
            "configId": config_id,
            "fields": ["is_bypass", "global_gain", "seg_num"],
            "payload": make_eq_special_payload(
                wire_name, value["is_bypass"], value["global_gain"], len(bands)
            ),
            "mergeable": False,
            "cardinality": 1,
        },
        {
            "node": node_id,
            "nodeName": wire_name,
            "nodeType": node["type"],
            "configId": config_id,
            "fields": [f"bands[{index}]" for index in range(len(bands))],
            "payload": make_eq_special_seg_payload(wire_name, bands),
            "mergeable": False,
            "cardinality": 1,
        },
    ]
    return {
        "records": records,
        "scope": {
            "id": node_id,
            "name": wire_name,
            "type": node["type"],
            "configId": config_id,
            "fields": [
                "is_bypass",
                "global_gain",
                "seg_num",
                f"bands[0..{len(bands) - 1}]",
            ],
        },
        "warnings": [],
        "skipped": [],
    }


def _expand_mdrc(wire_name, node, config_id, value):
    prefix = struct.pack("<IHH", EFF_ADJ_CMD, 0x74CB, 0) + _name_bytes(wire_name)
    records = []
    fields = []
    for selector, data in mdrc_live_parts(value):
        part = (["is_bypass", "way_num", "order", "low_freq", "high_freq"]
                if selector == 1 else [f"bands[{selector - 2}]"])
        payload = prefix + struct.pack("<I", selector) + data
        fields.extend(part)
        records.append(_single_record(wire_name, node, config_id, part, payload)["records"][0])
    return {
        "records": records,
        "scope": {"id": node["id"], "name": wire_name, "type": node["type"],
                  "configId": config_id, "fields": fields},
        "warnings": [f"{wire_name}: MDRC preview follows the reference SDK and is not hardware-verified."],
        "skipped": [],
    }


def _expand_dynamic(wire_name, node, config_id, value):
    payload = (struct.pack("<IHH", EFF_ADJ_CMD, 0x4731, 0)
               + _name_bytes(wire_name) + dynamic_live_block(value))
    fields = ["is_bypass", "n_section", "bands[0..3]"]
    return _single_record(wire_name, node, config_id, fields, payload)


def _expand_vbass(wire_name: str, node: dict[str, Any], config_id: str, value: dict[str, Any]) -> dict[str, Any]:
    return _single_record(wire_name, node, config_id, list(VBASS_FIELDS), make_vbass_payload(wire_name, value))


def _single_record(wire_name, node, config_id, fields, payload):
    return {
        "records": [{
            "node": node["id"],
            "nodeName": wire_name,
            "nodeType": node["type"],
            "configId": config_id,
            "fields": fields,
            "payload": payload,
            "mergeable": False,
            "cardinality": 1,
        }],
        "scope": {
            "id": node["id"],
            "name": wire_name,
            "type": node["type"],
            "configId": config_id,
            "fields": fields,
        },
        "warnings": [],
        "skipped": [],
    }


def _expand_media(kind, wire_name, node, config_id, value):
    uuid, _ = profile.MEDIA_EFFECTS[kind]
    payload = (struct.pack("<IHH", EFF_ADJ_CMD, uuid, 0)
               + _name_bytes(wire_name) + media_effects.live_block(kind, value))
    return _single_record(wire_name, node, config_id, list(value), payload)


KIND_EXPANDERS = {
    **{k: partial(_expand_media, k) for k in profile.MEDIA_EFFECTS},
    "mdrc": _expand_mdrc,
    "dynamic_eq": _expand_dynamic,
    "eq": _expand_eq,
    "vbass": _expand_vbass,
}


def iter_document_configs(document: dict[str, Any], mode: str) -> dict[str, Any]:
    """Expand every config referenced by the Document for ``mode``.

    Kind comes explicitly from ``config["kind"]`` and protocol names come from
    ``node["protocolName"]``; neither is inferred from node IDs or field shapes.
    """
    records: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    warnings: list[str] = []
    readonly_count = 0
    configs = document.get("configs", {})
    for node in document["topology"]["nodes"]:
        node_id = node["id"]
        node_type = node["type"]
        mapping = node.get("config") or {}
        config_id = mapping.get(mode)
        if not config_id or config_id not in configs:
            readonly_count += 1
            continue
        entry = configs[config_id]
        kind = entry.get("kind")
        value = entry.get("value")
        wire_name = node.get("protocolName") or ""
        # Stock opens two ways without a mid-band DRC handle. Updating
        # crossover parameters alone cannot allocate the missing handle.
        if kind == "mdrc" and value["way_num"] != 2:
            reason = "Three-way MDRC needs a firmware reload. Live preview skipped this node."
            skipped.append({"node": wire_name, "type": node_type, "fields": list(value), "reason": reason})
            warnings.append(f"{wire_name}: {reason}")
            continue
        # Old project JSON predating preserved EQ bypass must never guess the
        # raw header byte; skip the whole EQ instead of using an unsafe fallback.
        if kind == "eq" and "is_bypass" not in value:
            fields = ["is_bypass", "global_gain", f"bands[0..{len(value['bands']) - 1}]"]
            reason = (
                "EQ config is missing the preserved is_bypass value; live Preview skipped this "
                "EQ instead of guessing bypass. Re-import the source firmware to restore it."
            )
            skipped.append({"node": wire_name, "type": node_type, "fields": fields, "reason": reason})
            warnings.append(f"{wire_name}: {reason}")
            continue
        expander = KIND_EXPANDERS.get(kind or "")
        if expander is None or not wire_name.strip():
            reason = (
                "This config kind has no registered live encoder; it was not sent and is only saved/flashed."
                if expander is None
                else "Node is missing protocolName; cannot build live frames."
            )
            skipped.append({
                "node": wire_name or node_id,
                "type": node_type,
                "fields": sorted(value.keys()) if isinstance(value, dict) else [],
                "reason": reason,
            })
            continue
        expanded = expander(wire_name, node, config_id, value)
        records.extend(expanded["records"])
        nodes.append(expanded["scope"])
        skipped.extend(expanded["skipped"])
        for warning in expanded["warnings"]:
            if warning not in warnings:
                warnings.append(warning)
    return {
        "records": records,
        "nodes": nodes,
        "skipped": skipped,
        "warnings": warnings,
        "readonlyNodeCount": readonly_count,
    }
