"""Studio live Preview: send the Document's full per-mode configuration to RAM.

All node/config-specific knowledge lives in ``misp.config_capabilities`` and
is keyed by configuration kind. This module only validates the Document,
plans batches from the expanded records and wraps the existing protocol
helpers in ``tools/cfg_tool_probe.py`` without changing them.
"""
from __future__ import annotations

import time
from typing import Any, Callable

from misp.config_capabilities import (
    EFF_ADJ_CMD,
    EQ_GLOBAL_GAIN_CMD,
    EQ_SEG_CMD,
    EQ_SPECIAL_CMD,
    EQ_SPECIAL_SEG_CMD,
    NODE_UUID_EQ,
    build_merge_payload,
    iter_document_configs,
    make_eq_band_payload,
    make_eq_global_gain_payload,
    make_eq_seg_num_payload,
    make_eq_special_payload,
    make_eq_special_seg_payload,
    make_vbass_payload,
)
from misp.tuning import normalize_document, validate
from tools import cfg_tool_probe as cfg

EFF_NODE_MERGE_UPDATE = 1
MAX_MERGE_RECORDS = 60
REPLY_TIMEOUT = 0.8
PROBE_TIMEOUT = 1.2
MAX_REPLY_BYTES = 64 * 1024

OP_QUERY_BASIC_INFO = cfg.OP_QUERY_BASIC_INFO

__all__ = [
    "build_merge_payload",
    "build_preview_records",
    "build_preview_batches",
    "make_eq_band_payload",
    "make_eq_global_gain_payload",
    "make_eq_seg_num_payload",
    "make_eq_special_payload",
    "make_eq_special_seg_payload",
    "make_vbass_payload",
    "run_preview",
]


def build_preview_records(document: dict[str, Any], mode: str) -> dict[str, Any]:
    """Validate a Document and expand every config for ``mode`` into records."""
    doc = normalize_document(document)
    validate(doc)
    if mode not in doc["modes"]:
        raise ValueError(f"unsupported mode: {mode}")
    expanded = iter_document_configs(doc, mode)
    return {"mode": mode, **expanded}


def _merge_chunks(
    records: list[dict[str, Any]],
    *,
    max_buffer_size: int | None,
    merge_limit: int,
) -> list[dict[str, Any]]:
    payload_cap = None
    if isinstance(max_buffer_size, int) and 0 < max_buffer_size:
        payload_cap = max_buffer_size - 9  # frame overhead
    batches: list[dict[str, Any]] = []
    chunk = min(max(1, merge_limit), MAX_MERGE_RECORDS)
    index = 0
    while index < len(records):
        take = min(chunk, len(records) - index)
        while True:
            part = records[index:index + take]
            payload = build_merge_payload([r["payload"] for r in part], take)[0]
            if payload_cap is None or len(payload) <= payload_cap:
                batches.append({"kind": "merge", "payload": payload, "records": part})
                index += take
                break
            if take == 1:
                batches.append({"kind": "single", "payload": part[0]["payload"], "records": part})
                index += 1
                break
            take = max(1, take // 2)
    return batches


def build_preview_batches(
    records: list[dict[str, Any]],
    *,
    merge_supported: bool,
    max_buffer_size: int | None = None,
    merge_limit: int = MAX_MERGE_RECORDS,
) -> list[dict[str, Any]]:
    """Return wire payloads in original record order with contiguous merges only.

    Non-mergeable records (all EQ 0x9/0xA sync frames, VBass, dynamics, media
    controls) are always sent as single-node frames at their original position.
    Only adjacent runs of records marked mergeable may be grouped, so batching
    never reorders per-node header-then-records frames.
    """
    if not merge_supported:
        return [
            {"kind": "single", "payload": record["payload"], "records": [record]}
            for record in records
        ]
    batches: list[dict[str, Any]] = []
    index = 0
    while index < len(records):
        record = records[index]
        if not record.get("mergeable"):
            batches.append({"kind": "single", "payload": record["payload"], "records": [record]})
            index += 1
            continue
        end = index
        while end < len(records) and records[end].get("mergeable"):
            end += 1
        run = records[index:end]
        if len(run) == 1:
            batches.append({"kind": "single", "payload": run[0]["payload"], "records": [run[0]]})
        else:
            batches.extend(_merge_chunks(
                run, max_buffer_size=max_buffer_size, merge_limit=merge_limit
            ))
        index = end
    return batches


class _SerialSession:
    def __init__(self, port: str):
        self.port = port
        self.trace: list[dict[str, Any]] | None = None
        self.rx = None
        self.tx = None
        self.close = None

    def open(self) -> None:
        rx, tx, close = cfg.open_port(self.port, read_available=True)
        self.rx, self.tx, self.close = rx, tx, close

    def close_quietly(self) -> None:
        if self.close is not None:
            try:
                self.close()
            except Exception:
                pass

    def drain(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        chunks: list[bytes] = []
        while time.monotonic() < deadline:
            chunk = self.rx(4096)
            if chunk:
                chunks.append(chunk)
                if sum(len(c) for c in chunks) > MAX_REPLY_BYTES:
                    break
            else:
                break

    def exchange(self, payload: bytes, sq: int, timeout: float, batch=None) -> list[tuple[int, int, bytes]]:
        frame = cfg.frame(payload, sq=sq)
        buf = bytearray()
        event = None
        if self.trace is not None:
            event = {"sq": sq, "kind": batch["kind"] if batch else "probe",
                     "records": batch["records"] if batch else [], "tx": frame,
                     "rx": buf, "sent": False, "replies": []}
            self.trace.append(event)
        self.tx(frame)
        if event is not None:
            event["sent"] = True
        deadline = time.monotonic() + timeout
        replies = []
        while time.monotonic() < deadline:
            chunk = self.rx(4096)
            if chunk:
                buf.extend(chunk)
                if len(buf) > MAX_REPLY_BYTES:
                    break
                replies = [reply for reply in cfg.parse_reply(bytes(buf)) if reply[1] == (sq & 0xFF)]
                if replies:
                    break
            elif time.monotonic() >= deadline:
                break
        if not replies:
            replies = [reply for reply in cfg.parse_reply(bytes(buf)) if reply[1] == (sq & 0xFF)]
        if event is not None:
            event["replies"] = [{"channel": ch, "payload": data,
                                 "tag": _reply_tag(data) if batch else None} for ch, _, data in replies]
        return replies


def _reply_tag(payload: bytes) -> str:
    return payload[:40].decode("ascii", errors="replace").strip("\0 ")


def _classify_open_error(error: BaseException) -> str:
    text = str(error).strip() or error.__class__.__name__
    lower = text.lower()
    if isinstance(error, PermissionError) or any(
        token in lower for token in ("access is denied", "permission", "busy", "in use")
    ):
        return f"Serial port is busy or access is denied: {text}"
    return f"Failed to open serial port: {text}"


def _device_summary(info: dict[str, Any] | None) -> dict[str, Any] | None:
    if not info:
        return None
    keys = ("protocolVer", "sdkName", "max_buffer_size", "support_node_merge", "comm_type")
    return {key: info.get(key) for key in keys}


def run_preview(
    document: Any,
    mode: Any,
    *,
    port_finder: Callable[[], list[str]] | None = None,
    reply_timeout: float = REPLY_TIMEOUT,
    probe_timeout: float = PROBE_TIMEOUT,
    merge_limit: int = MAX_MERGE_RECORDS,
    trace: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Submit the full supported configuration for ``mode`` and return a result."""
    if not isinstance(mode, str):
        raise ValueError("mode must be a string")
    snapshot = build_preview_records(document, mode)
    records = snapshot["records"]
    base_result: dict[str, Any] = {
        "status": "failed",
        "mode": mode,
        "recordCount": len(records),
        "nodes": snapshot["nodes"],
        "skipped": snapshot["skipped"],
        "readonlyNodeCount": snapshot["readonlyNodeCount"],
        "batches": {"total": 0, "attempted": 0, "applied": 0},
        "error": None,
        "warnings": list(snapshot["warnings"]),
        "device": None,
    }
    if not records:
        base_result["status"] = "noop"
        base_result["error"] = "The current Document has no configurations that can be written live."
        return base_result

    finder = port_finder or cfg.find_speaker_ports
    try:
        ports = list(finder())
    except SystemExit as error:
        base_result["error"] = str(error.code) if error.code else "USB serial port discovery is unavailable (pyserial is required)."
        return base_result
    except Exception as error:
        base_result["error"] = f"USB serial port discovery failed: {error}"
        return base_result
    if not ports:
        base_result["error"] = "No normal-mode speaker serial port found (3654:4655); power on the speaker and connect it with a USB data cable."
        return base_result
    if len(ports) > 1:
        base_result["error"] = f"Multiple speaker serial ports found ({', '.join(ports)}); keep only one connection and retry."
        return base_result

    session = _SerialSession(ports[0])
    session.trace = trace
    try:
        session.open()
    except (Exception, SystemExit) as error:
        base_result["error"] = _classify_open_error(error)
        return base_result

    try:
        session.drain(0.3)
        replies = session.exchange(cfg.cmd_payload(OP_QUERY_BASIC_INFO), 0x01, probe_timeout)
        info = None
        for _ch, _sq, payload in replies:
            info = cfg.decode_basic_info(payload)
            if info:
                break
        if not info:
            base_result["error"] = "Serial port opened but no basic device information was received; make sure the speaker is in normal mode and retry."
            return base_result
        base_result["device"] = _device_summary(info)
        merge_supported = bool(int(info.get("support_node_merge") or 0) & EFF_NODE_MERGE_UPDATE)
        max_buffer = info.get("max_buffer_size")
        batches = build_preview_batches(
            records,
            merge_supported=merge_supported,
            max_buffer_size=max_buffer if isinstance(max_buffer, int) else None,
            merge_limit=merge_limit,
        )
        base_result["batches"] = {"total": len(batches), "attempted": 0, "applied": 0}
        sq = 0x02
        for batch_index, batch in enumerate(batches):
            base_result["batches"]["attempted"] += 1
            replies = session.exchange(batch["payload"], sq, reply_timeout, batch)
            if not replies:
                base_result["status"] = "partial" if base_result["batches"]["applied"] > 0 else "failed"
                base_result["error"] = (
                    f"Batch {batch_index + 1}/{len(batches)} ({len(batch['records'])} records) received no device reply; "
                    "some parameters may already be applied. Submit the full Preview again."
                )
                return base_result
            tags = [_reply_tag(payload) for _ch, _sq, payload in replies]
            if any(tag.startswith("ER") for tag in tags):
                rejected = next(tag for tag in tags if tag.startswith("ER"))
                base_result["status"] = "partial" if base_result["batches"]["applied"] > 0 else "failed"
                base_result["error"] = (
                    f"Batch {batch_index + 1}/{len(batches)} was rejected by the device ({rejected}); "
                    "some parameters may already be applied. Submit the full Preview again."
                )
                return base_result
            if not any(tag.startswith("OK") for tag in tags):
                base_result["status"] = "partial" if base_result["batches"]["applied"] > 0 else "failed"
                base_result["error"] = (
                    f"Batch {batch_index + 1}/{len(batches)} received an unrecognized reply; "
                    "some parameters may already be applied. Submit the full Preview again."
                )
                return base_result
            base_result["batches"]["applied"] += 1
            sq += 1
            if sq > 0xFF:
                sq = 0x02
        base_result["status"] = (
            "applied" if base_result["batches"]["applied"] == len(batches) else "partial"
        )
        if base_result["status"] == "partial":
            base_result["error"] = "Some batches were not acknowledged; submit the full Preview again."
        return base_result
    except Exception as error:
        applied = base_result["batches"]["applied"]
        attempted = base_result["batches"]["attempted"]
        base_result["status"] = "partial" if applied > 0 else "failed"
        message = f"Preview serial communication failed: {error}"
        if attempted > applied:
            message += " Some parameters may already be applied; submit the full Preview again."
        base_result["error"] = message
        return base_result
    finally:
        session.close_quietly()
