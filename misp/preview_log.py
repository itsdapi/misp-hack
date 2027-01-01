"""Local diagnostics for desktop previews. Never replay captured frames."""
from __future__ import annotations

import json
import secrets
import struct
from datetime import datetime, timezone
from pathlib import Path

from misp.config_capabilities import EFF_ADJ_CMD, EQ_SPECIAL_CMD, NODE_UUID_EQ
from misp.sound_flash import work_root

KEEP = 100


def _values(document, mode):
    configs = document["configs"]
    return {
        node.get("protocolName") or node["id"]: configs[cid]["value"]
        for node in document["topology"]["nodes"]
        if (cid := node.get("config", {}).get(mode)) in configs
    }


def _changes(before, after, path=""):
    if before == after:
        return
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            yield from _changes(before.get(key), after.get(key), f"{path}.{key}" if path else key)
    elif isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        for i, (a, b) in enumerate(zip(before, after)):
            yield from _changes(a, b, f"{path}[{i}]")
    else:
        yield {"field": path, "flash": before, "requested": after}


def _compare(root: Path, document, mode, trace):
    latest = None
    for path in (root / "jobs").glob("job-*/result.json"):
        try:
            result = json.loads(path.read_bytes())
            if (result.get("op") == "sound_flash" and result.get("success") is True
                    and result.get("status") in ("written", "unchanged")
                    and (latest is None or result["finishedAt"] > latest[0])):
                latest = result["finishedAt"], path.parent, result
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    if latest is None:
        return {"status": "noSuccessfulFlash"}
    _, job, result = latest
    flash = json.loads((job / "document.json").read_bytes())
    if flash["device"]["profileId"] != document["device"]["profileId"]:
        return {"status": "differentProfile", "job": job.name}
    before = _values(flash, mode)
    requested = _values(document, mode)
    counts = {}
    for event in trace:
        if not event["sent"]:
            continue
        for record in event["records"]:
            payload = record.get("payload")
            if not isinstance(payload, (bytes, bytearray)) or len(payload) < 40:
                continue
            if (struct.unpack_from("<I", payload, 0)[0] != EFF_ADJ_CMD
                    or struct.unpack_from("<HH", payload, 4) != (NODE_UUID_EQ, 0)
                    or struct.unpack_from("<I", payload, 24)[0] != EQ_SPECIAL_CMD):
                continue
            _bypass, _gain, sent = struct.unpack_from("<ifi", payload, 28)
            name = record["nodeName"]
            counts[name] = {"flash": len(before[name]["bands"]) if name in before else None,
                            "sent": sent}
    return {"status": "compared", "job": job.name, "flashStatus": result["status"],
            "targetSha256": result.get("targetSha256"), "eqSegmentCounts": counts,
            "requestedChanges": list(_changes({k: before.get(k) for k in requested}, requested)),
            "flashOnlyNodes": sorted(before.keys() - requested.keys())}


def save_preview(payload, result, trace, started, write):
    root = work_root()
    folder = root / "previews"
    folder.mkdir(exist_ok=True)
    mode = payload["mode"]
    document = payload["document"]
    project = payload.get("project") or document
    try:
        comparison = _compare(root, document, mode, trace)
    except Exception as error:
        comparison = {"status": "unavailable", "error": str(error)}
    stamp = datetime.fromtimestamp(started, timezone.utc)
    log = {
        "version": 1, "startedAt": stamp.isoformat(), "mode": mode,
        "side": payload.get("side"), "source": payload.get("source"),
        "document": project,
        "excludedConfigIds": sorted(project["configs"].keys() - document["configs"].keys()),
        "result": result, "flashComparison": comparison,
        "binaryEncoding": "hex", "exchanges": trace,
    }
    name = f"preview-{stamp:%Y%m%dT%H%M%S%fZ}-{secrets.token_hex(4)}.json"
    data = json.dumps(log, ensure_ascii=False, allow_nan=False, indent=2,
                      default=lambda value: value.hex())
    write(folder / name, data.encode("utf-8"), restrict=True)
    for old in sorted(folder.glob("preview-????????T????????????Z-????????.json"), reverse=True)[KEEP:]:
        old.unlink(missing_ok=True)
