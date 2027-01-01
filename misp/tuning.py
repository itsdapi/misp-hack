"""Studio document schema and in-memory encoding against a supplied stream."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from misp import codecs
from misp.stream_model import (
    DOCUMENT_FORMAT,
    DOCUMENT_VERSION,
    build_projection,
    topology_signature,
)
from tools.stream_tool import StreamFile

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


# Original v2 editors always supplied both of these kinds in full. Later
# modules may be absent from old documents or only edited in one mode.
_REQUIRED_KINDS = {"eq", "vbass"}


def load_stream(path: str) -> dict[str, Any]:
    if not isinstance(path, (str, os.PathLike)):
        raise ValueError("stream path must be a string")
    source = Path(path)
    raw = source.read_bytes()
    document, _source_map = build_projection(StreamFile(raw), source.stem, raw)
    return document


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def normalize_document(document: Any) -> dict[str, Any]:
    """Validate a Document against the single supported Studio schema."""
    validate(document)
    return document


def validate(document: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(document, dict):
        raise ValueError("document must be a JSON object")
    if document.get("format") != DOCUMENT_FORMAT or document.get("version") != DOCUMENT_VERSION:
        raise ValueError("unsupported document format/version")
    if not isinstance(document.get("name"), str):
        raise ValueError("name must be a string")
    device = document.get("device")
    if not isinstance(device, dict):
        raise ValueError("device must be an object")
    if not isinstance(device.get("model"), str) or not device["model"].strip():
        raise ValueError("device.model must be a non-empty string")
    digest = device.get("sourceSha256")
    if not isinstance(digest, str) or not _HEX64.match(digest):
        raise ValueError("device.sourceSha256 must be a 64-character hex SHA-256 string")
    modes = document.get("modes")
    if not isinstance(modes, list) or not modes or any(not isinstance(m, str) or not m.strip() for m in modes):
        raise ValueError("modes must be a non-empty array of strings")
    if len(set(modes)) != len(modes):
        raise ValueError("modes must not contain duplicates")
    configs = document.get("configs")
    if not isinstance(configs, dict):
        raise ValueError("configs must be an object")

    for config_id, entry in configs.items():
        where = f"configs[{config_id}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{where}: config entry must be an object")
        kind = entry.get("kind")
        if not isinstance(kind, str):
            raise ValueError(f"{where}: kind must be a string")
        codecs.validate_value(kind, entry.get("value"), where)

    topology = document.get("topology")
    if not isinstance(topology, dict):
        raise ValueError("topology must be an object")
    nodes = topology.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("topology.nodes must be a non-empty array")
    edges = topology.get("edges")
    if not isinstance(edges, list):
        raise ValueError("topology.edges must be an array")

    node_ids: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("each topology node must be an object")
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id.strip():
            raise ValueError("node id must be a non-empty string")
        if node_id in node_ids:
            raise ValueError(f"duplicate node id {node_id}")
        node_ids.add(node_id)
        node_type = node.get("type")
        if not isinstance(node_type, str) or not node_type.strip():
            raise ValueError(f"{node_id}: node type must be a non-empty string")
        if not isinstance(node.get("protocolName"), str):
            raise ValueError(f"{node_id}: protocolName must be a string")
        if "uuid" in node and not _is_int(node["uuid"]):
            raise ValueError(f"{node_id}: uuid must be an integer")
        if "subid" in node and not _is_int(node["subid"]):
            raise ValueError(f"{node_id}: subid must be an integer")
        mapping = node.get("config")
        if not isinstance(mapping, dict):
            raise ValueError(f"{node_id}: config must be a mode-to-config map")
        for mode, config_id in mapping.items():
            if not isinstance(mode, str) or mode not in modes:
                raise ValueError(f"{node_id}: config references unknown mode {mode}")
            if not isinstance(config_id, str) or not config_id.strip():
                raise ValueError(f"{node_id}: invalid config reference for mode {mode}")
            if config_id not in configs:
                raise ValueError(f"missing config {config_id}")
        if mapping:
            if set(mapping) != set(modes) and any(configs[cid]["kind"] in _REQUIRED_KINDS for cid in mapping.values()):
                raise ValueError(f"{node_id}: config references required for every document mode")
            if not node["protocolName"].strip():
                raise ValueError(f"{node_id}: config-bound nodes require a protocolName")

    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            raise ValueError(f"topology.edges[{index}] must be an object")
        if not isinstance(edge.get("source"), str) or not edge["source"].strip():
            raise ValueError(f"topology.edges[{index}].source must be a non-empty string")
        if not isinstance(edge.get("target"), str) or not edge["target"].strip():
            raise ValueError(f"topology.edges[{index}].target must be a non-empty string")
        if edge["source"] not in node_ids or edge["target"] not in node_ids:
            raise ValueError(f"topology.edges[{index}] references an unknown node")

    expected_configs = {
        config_id
        for node in nodes
        for config_id in node["config"].values()
    }
    if set(configs) != expected_configs:
        raise ValueError("configs contain unreferenced entries")

    refs = sum(len(node["config"]) for node in nodes)
    return {"valid": True, "configs": len(configs), "references": refs}


def _writable_ranges_for_spans(raw: bytes, changed: bytes, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Return contiguous changed byte ranges, failing on writes outside ``spans``."""
    merged_spans: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if start < 0 or end > len(raw) or start > end:
            raise ValueError("invalid write span")
        if merged_spans and start <= merged_spans[-1][1]:
            merged_spans[-1] = (merged_spans[-1][0], max(end, merged_spans[-1][1]))
        else:
            merged_spans.append((start, end))

    changed_ranges: list[tuple[int, int]] = []
    diff_start: int | None = None
    for index in range(len(raw)):
        if raw[index] != changed[index]:
            if diff_start is None:
                diff_start = index
        elif diff_start is not None:
            changed_ranges.append((diff_start, index))
            diff_start = None
    if diff_start is not None:
        changed_ranges.append((diff_start, len(raw)))

    for start, end in changed_ranges:
        if not any(s <= start and end <= e for s, e in merged_spans):
            raise ValueError(f"bytes modified outside declared config blocks: [{start:#x}, {end:#x})")
    return changed_ranges


def bind_missing_modules(document: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    """Fill omitted optional slots from the actual destination, never UI defaults."""
    missing = baseline["configs"].keys() - document["configs"].keys()
    if missing:
        additions = {cid: baseline["configs"][cid] for cid in missing
                     if baseline["configs"][cid]["kind"] not in _REQUIRED_KINDS}
        slots = {node["id"]: node["config"] for node in baseline["topology"]["nodes"]}
        nodes = []
        for node in document["topology"]["nodes"]:
            refs = {mode: cid for mode, cid in slots.get(node["id"], {}).items() if cid in additions}
            # Never replace a user-supplied reference. The signature check below
            # still rejects rewired nodes, partial shared aliases and unknown slots.
            nodes.append({**node, "config": {**refs, **node["config"]}} if refs else node)
        document = {**document, "configs": {**document["configs"], **additions},
                    "topology": {**document["topology"], "nodes": nodes}}
    if (document["configs"].keys() != baseline["configs"].keys()
            or topology_signature(document) != topology_signature(baseline)):
        raise ValueError("topology or config references differ from source configuration layout")
    return document


def apply_tuning(raw: bytes, document: dict[str, Any]) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
    """Patch the bound stream in memory and check the encoded values."""
    document = normalize_document(document)
    sf = StreamFile(raw)
    baseline, source_map = build_projection(sf, document["name"], raw)
    document = bind_missing_modules(document, baseline)

    write_spans: list[tuple[int, int]] = []
    changed_count = 0
    for cid, entry in document["configs"].items():
        base_entry = baseline["configs"][cid]
        kind = entry["kind"]
        if kind != base_entry["kind"]:
            raise ValueError(f"{cid}: config kind differs from baseline")
        target_value = entry["value"]
        if kind == "eq" and len(target_value["bands"]) != len(base_entry["value"]["bands"]):
            raise ValueError(f"Incompatible tuning parameters for {cid}")
        if target_value == base_entry["value"]:
            continue
        if kind == "eq" and "is_bypass" not in target_value:
            # Legacy project JSON predating preserved EQ bypass: save the
            # original block unchanged unless an editable field changed.
            comparable = {**target_value, "is_bypass": base_entry["value"].get("is_bypass")}
            if comparable == base_entry["value"]:
                continue
        blocks = source_map["configBlocks"].get(cid) or []
        if not blocks:
            raise ValueError(f"{cid}: no physical block bound to this config")
        for block in blocks:
            off, size = int(block["offset"]), int(block["size"])
            if off < 0 or size <= 0 or off + size > len(raw):
                raise ValueError(f"{cid}: physical block outside stream bounds")
            raw_block = raw[off:off + size]
            patched_block = codecs.patch_block(kind, raw_block, base_entry["value"], target_value)
            if len(patched_block) != size:
                raise ValueError(f"{cid}: patched block size changed")
            sf.data[off:off + size] = patched_block
            write_spans.append((off, off + size))
        changed_count += 1

    result = sf.validate()
    if len(sf.data) != len(raw):
        raise ValueError("stream size changed")
    changed_ranges = _writable_ranges_for_spans(raw, bytes(sf.data), write_spans)
    if not changed_count and changed_ranges:
        raise ValueError("unexpected stream changes with no modified configs")

    # Verify every physical block, including shared aliases and unedited defaults.
    stream = bytes(sf.data)
    decoded, bindings = build_projection(StreamFile(stream), document["name"], stream)
    if (decoded["configs"].keys() != document["configs"].keys()
            or topology_signature(decoded) != topology_signature(baseline)
            or bindings["configBlocks"] != source_map["configBlocks"]):
        raise ValueError("Rebuilt tuning has different configuration bindings")
    spans = []
    for cid, entry in document["configs"].items():
        blocks = bindings["configBlocks"].get(cid)
        if not blocks:
            raise ValueError(f"{cid}: missing configuration block")
        for block in blocks:
            start, size = block["offset"], block["size"]
            spans.append((start, start + size))
            actual = codecs.decode_value(entry["kind"], stream[start:start + size])
            if not codecs.values_match(entry["kind"], actual, entry["value"]):
                raise ValueError(f"{cid}: reloaded config values do not match requested values")
    spans.sort()
    if any(end > next_start for (_, end), (next_start, _) in zip(spans, spans[1:])):
        raise ValueError("Overlapping tuning blocks")

    bound = {**baseline, "configs": document["configs"]}
    return stream, bound, {**result, "changedConfigCount": changed_count, "changedByteRanges": len(changed_ranges)}


def document_bytes(document: dict[str, Any]) -> bytes:
    try:
        text = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    except (TypeError, ValueError) as error:
        raise ValueError(f"document is not serializable: {error}") from None
    return text.encode("utf-8")
