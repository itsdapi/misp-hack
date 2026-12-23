"""Document v2 projection from stream.bin and topology/binding signatures.

Graph structure comes from section 0 (links with ports and original order) and
section 2 (protocol names); descriptors are never used as the source of graph
nodes, so nodes without tunable parameter blocks are preserved too.

Config sharing is derived strictly from physical block aliasing (file offset +
size) among descriptors, never from node names or equal parameter values.
"""
from __future__ import annotations

import hashlib
import json
import struct
from collections import defaultdict
from typing import Any

from misp import codecs, profile
from tools.stream_tool import StreamFile

DOCUMENT_FORMAT = "misp-studio"
DOCUMENT_VERSION = 2


def node_instance_id(uuid: int, subid: int) -> str:
    """Stable instance ID for a (module uuid, subid) pair; never used on the wire."""
    return f"n-{uuid:04x}-{subid}"


def _node_name(sf: StreamFile, uuid: int, subid: int) -> str:
    return sf.name_by_id.get(struct.pack("<HB", uuid, subid), "")


def _pipeline_meta(sf: StreamFile) -> list[dict[str, Any]]:
    pipelines: list[dict[str, Any]] = []
    for uuid in sorted(sf.pipelines):
        meta = sf.strings.get(uuid, "")
        groups = [
            {"modeIndex": index, "label": label}
            for index, (_group_uuid, label) in enumerate(sf.pipeline_groups.get(uuid, []))
        ]
        pipelines.append({
            "id": f"p-{uuid:04x}",
            "uuid": uuid,
            "label": meta or f"{uuid:#06x}",
            "parameterGroups": groups,
        })
    return pipelines


def build_projection(sf: StreamFile, name: str, raw_bytes: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build ``(document, source_map)`` from a parsed stream.

    ``source_map`` maps each Document ``configId`` to the physical blocks and
    descriptors it is bound to. Offsets live only in memory, never in the
    user-facing JSON Document.
    """
    graph_keys: set[tuple[int, int]] = set()
    for nid in sf.name_by_id:
        graph_keys.add(struct.unpack("<HB", nid))
    for links in sf.pipelines.values():
        for link in links:
            if link.out_uuid:
                graph_keys.add((link.out_uuid, link.out_number))
            if link.in_uuid:
                graph_keys.add((link.in_uuid, link.in_number))
    for desc in sf.descriptors:
        if desc.mode_index != 255 and desc.subid != 0xFF:
            graph_keys.add((desc.uuid, desc.subid))

    sorted_keys = sorted(graph_keys)
    node_id_by_key = {key: node_instance_id(*key) for key in sorted_keys}

    media_links = sf.pipelines.get(profile.MEDIA_PIPELINE_UUID, [])
    media_node_keys: set[tuple[int, int]] = set()
    for link in media_links:
        if link.out_uuid:
            media_node_keys.add((link.out_uuid, link.out_number))
        if link.in_uuid:
            media_node_keys.add((link.in_uuid, link.in_number))

    # Group descriptors by their physical parameter block (offset + size + codec).
    physical_groups: dict[tuple[int, int, str], list[Any]] = defaultdict(list)
    for desc in sf.descriptors:
        spec = codecs.match_descriptor_codec(desc)
        if spec is None or desc.size == 0:
            continue
        file_off = sf.block_off(desc)
        key = (file_off, desc.size, spec["kind"])
        physical_groups[key].append(desc)

    configs: dict[str, dict[str, Any]] = {}
    node_configs: dict[tuple[int, int], dict[str, str]] = {}
    config_blocks: dict[str, list[dict[str, Any]]] = {}
    config_aliases: dict[str, list[dict[str, Any]]] = {}

    ordered_groups = sorted(
        physical_groups.items(),
        key=lambda item: (
            item[0][2],
            min((d.uuid, d.subid, d.mode_index) for d in item[1]),
            item[0][0],
        ),
    )
    for (file_off, size, kind), descriptors in ordered_groups:
        if kind not in profile.ENABLED_EDIT_KINDS:
            continue
        # Media mode bindings contributed by descriptors whose node participates
        # in the Media pipeline graph.
        media_bindings = sorted({
            (d.uuid, d.subid, d.mode_index)
            for d in descriptors
            if (d.uuid, d.subid) in media_node_keys
        })
        if not media_bindings:
            continue
        canonical_u, canonical_s, canonical_mi = media_bindings[0]
        base_cid = f"{kind}-{canonical_u:04x}-{canonical_s}-{canonical_mi}"
        cid = base_cid
        suffix = 2
        while cid in configs:
            cid = f"{base_cid}-{suffix}"
            suffix += 1

        raw_block = bytes(sf.data[file_off:file_off + size])
        configs[cid] = {"kind": kind, "value": codecs.decode_value(kind, raw_block)}
        for uuid, subid, mode_index in media_bindings:
            mode_id = profile.MODE_INDEX_TO_ID[mode_index]
            node_configs.setdefault((uuid, subid), {})[mode_id] = cid

        # One config materializes into every distinct physical block backing it.
        blocks = sorted({(sf.block_off(d), d.size) for d in descriptors})
        config_blocks[cid] = [{"offset": off, "size": bsize} for off, bsize in blocks]
        config_aliases[cid] = [
            {
                "descriptorIndex": d.index,
                "uuid": d.uuid,
                "subid": d.subid,
                "modeIndex": d.mode_index,
                "configIndex": d.config_index,
                "offset": sf.block_off(d),
                "size": d.size,
            }
            for d in sorted(descriptors, key=lambda item: item.index)
        ]

    nodes: list[dict[str, Any]] = []
    for key in sorted_keys:
        uuid, subid = key
        protocol = _node_name(sf, uuid, subid)
        mapping = dict(node_configs.get(key, {}))
        # Deterministic mode ordering matching Document modes.
        ordered_mapping = {
            mode: mapping[mode] for mode in profile.MODE_IDS if mode in mapping
        }
        nodes.append({
            "id": node_id_by_key[key],
            "type": protocol or f"{uuid:#06x}",
            "protocolName": protocol,
            "uuid": uuid,
            "subid": subid,
            "config": ordered_mapping,
        })

    edges: list[dict[str, Any]] = []
    for pu in sorted(sf.pipelines):
        for link_index, link in enumerate(sf.pipelines[pu]):
            if link.out_uuid == 0 or link.in_uuid == 0:
                continue
            src_key = (link.out_uuid, link.out_number)
            dst_key = (link.in_uuid, link.in_number)
            edges.append({
                "id": f"e-{pu:04x}-{link_index}",
                "pipeline": pu,
                "source": node_id_by_key[src_key],
                "target": node_id_by_key[dst_key],
                "sourcePort": link.out_port,
                "targetPort": link.in_port,
                "order": link_index,
            })

    document = {
        "format": DOCUMENT_FORMAT,
        "version": DOCUMENT_VERSION,
        "name": name,
        "device": {
            "model": profile.MODEL_NAME,
            "profileId": profile.PROFILE_ID,
            "sourceSha256": hashlib.sha256(raw_bytes).hexdigest(),
        },
        "modes": list(profile.MODE_IDS),
        "topology": {
            "nodes": nodes,
            "edges": edges,
            "pipelines": _pipeline_meta(sf),
        },
        "configs": configs,
    }
    source_map = {
        "configBlocks": config_blocks,
        "configAliases": config_aliases,
    }
    return document, source_map


def topology_signature(document: dict[str, Any]) -> dict[str, Any]:
    """Canonical topology + config-reference signature for immutability checks.

    v2 schema preserves full topology, but the current persistence compiler only
    supports parameter value edits on top of the source binding. Any change to
    nodes, links, ports, pipelines, mode list or config-slot references fails
    explicitly instead of being silently dropped.
    """
    topology = document["topology"]
    nodes_sig = sorted(
        (
            node["id"],
            node.get("uuid"),
            node.get("subid"),
            node["protocolName"],
            tuple(sorted(node["config"].items())),
        )
        for node in topology["nodes"]
    )
    edges_sig = sorted(
        (
            edge["source"],
            edge["target"],
            edge.get("pipeline"),
            edge.get("sourcePort"),
            edge.get("targetPort"),
            edge.get("order"),
        )
        for edge in topology["edges"]
    )
    pipelines_sig = sorted(
        json.dumps(item, sort_keys=True, ensure_ascii=False)
        for item in topology.get("pipelines", [])
    )
    return {
        "modes": tuple(document["modes"]),
        "nodes": nodes_sig,
        "edges": edges_sig,
        "pipelines": pipelines_sig,
    }
