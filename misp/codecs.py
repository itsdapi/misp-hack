"""Configuration-kind value codecs for offline stream persistence.

Codecs are matched by physical descriptor facts (``type``, ``uuid``, ``size``,
``config_index``) from ``misp.profile``, never by node instance name.

Patching rules:
- Unchanged physical blocks are not encoded at all (caller keeps raw bytes).
- Changed blocks are patched field-by-field into a copy of the original block
  bytes, preserving band ``index`` fields, header bytes, reserved ints and any
  unknown bytes.
- Verification compares values after protocol quantization (``f32`` display
  projection used by ``StreamFile.parse_eq``).
"""
from __future__ import annotations

import math
import struct
from typing import Any

from misp import profile
from tools.stream_tool import StreamFile, f32

EQ_BAND_COUNT = 12
EQ_BLOCK_SIZE = 200
VBASS_VALUE_FIELDS = ("is_bypass", "ratio", "boost", "fc", "keep_low_freq")
VBASS_FIELD_OFFSETS = {
    "is_bypass": 0,
    "ratio": 4,
    "boost": 8,
    "fc": 12,
    "keep_low_freq": 16,
}

_PHYSICAL_LOOKUP = {
    (spec["descType"], spec["moduleUuid"], spec["size"]): spec
    for spec in profile.PHYSICAL_CODECS
}


def match_descriptor_codec(descriptor: Any) -> dict[str, Any] | None:
    """Return the persistence codec spec for a runtime form descriptor, or None."""
    if descriptor.mode_index not in profile.MODE_INDEX_TO_ID:
        return None
    spec = _PHYSICAL_LOOKUP.get((descriptor.type, descriptor.uuid, descriptor.size))
    if spec is None or descriptor.config_index != spec["configIndex"]:
        return None
    return spec


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_eq_value(value: Any, where: str = "eq") -> None:
    if not isinstance(value, dict):
        raise ValueError(f"{where}: eq value must be an object")
    gain = value.get("global_gain")
    if not _is_number(gain) or not -60 <= gain <= 24:
        raise ValueError(f"{where}: invalid global_gain")
    bands = value.get("bands")
    if not isinstance(bands, list) or len(bands) != EQ_BAND_COUNT:
        raise ValueError(f"{where}: expected {EQ_BAND_COUNT} bands for a fixed 200-byte EQ block")
    for band in bands:
        if not isinstance(band, dict):
            raise ValueError(f"{where}: invalid band")
        freq, q, gain_db, kind = (band.get(k) for k in ("freq", "q", "gain_db", "iir_type"))
        if not _is_number(freq) or not 10 <= freq <= 24000:
            raise ValueError(f"{where}: invalid frequency")
        if not _is_number(q) or not 0 <= q <= 100:
            raise ValueError(f"{where}: invalid Q")
        if not _is_number(gain_db) or not -60 <= gain_db <= 24:
            raise ValueError(f"{where}: invalid gain")
        if not _is_int(kind) or not 0 <= kind <= 8:
            raise ValueError(f"{where}: invalid iir_type")
        if 2 <= kind <= 6 and q < 0.01:
            raise ValueError(f"{where}: Q must be >= 0.01 for peak/shelf filters")


def validate_vbass_value(value: Any, where: str = "vbass") -> None:
    if not isinstance(value, dict):
        raise ValueError(f"{where}: vbass must be an object")
    normalized = {key: value.get(key) for key in VBASS_VALUE_FIELDS}
    if any(not _is_int(v) for v in normalized.values()):
        raise ValueError("vbass parameters must be integers")
    if (
        normalized["ratio"] not in range(101)
        or not -12 <= normalized["boost"] <= 12
        or not 20 <= normalized["fc"] <= 300
    ):
        raise ValueError("vbass parameter outside supported range")
    if normalized["is_bypass"] not in (0, 1) or normalized["keep_low_freq"] not in (0, 1):
        raise ValueError("vbass switches must be 0 or 1")


VALIDATORS = {
    "eq": validate_eq_value,
    "vbass": validate_vbass_value,
}


def validate_value(kind: str, value: Any, where: str = "config") -> None:
    validator = VALIDATORS.get(kind)
    if validator is None:
        raise ValueError(f"{where}: unsupported config kind {kind!r}")
    validator(value, where)


def decode_value(kind: str, raw_block: bytes) -> dict[str, Any]:
    if kind == "eq":
        eq = StreamFile.parse_eq(raw_block)
        return {
            "global_gain": eq["global_gain_db"],
            "bands": [
                {
                    "freq": band["freq"],
                    "gain_db": band["gain_db"],
                    "q": band["q"],
                    "iir_type": band["iir_type"],
                }
                for band in eq["bands"]
            ],
        }
    if kind == "vbass":
        values = struct.unpack("<12i", raw_block)
        return {key: values[i] for i, key in enumerate(VBASS_VALUE_FIELDS)}
    raise ValueError(f"unsupported codec kind {kind!r}")


def patch_block(
    kind: str,
    raw_block: bytes,
    base_value: dict[str, Any],
    target_value: dict[str, Any],
) -> bytes:
    """Patch only fields that differ from ``base_value`` into ``raw_block``."""
    validate_value(kind, target_value)
    buf = bytearray(raw_block)
    if kind == "eq":
        if target_value["global_gain"] != base_value["global_gain"]:
            struct.pack_into("<f", buf, 0, float(target_value["global_gain"]))
        base_bands = base_value["bands"]
        target_bands = target_value["bands"]
        for index, band in enumerate(target_bands):
            base_band = base_bands[index]
            base_offset = 8 + index * 16
            if band["iir_type"] != base_band["iir_type"]:
                struct.pack_into("<H", buf, base_offset + 2, int(band["iir_type"]))
            freq_int = int(round(band["freq"]))
            if freq_int != struct.unpack_from("<I", buf, base_offset + 4)[0]:
                struct.pack_into("<I", buf, base_offset + 4, freq_int)
            if band["gain_db"] != base_band["gain_db"]:
                struct.pack_into("<f", buf, base_offset + 8, float(band["gain_db"]))
            if band["q"] != base_band["q"]:
                struct.pack_into("<f", buf, base_offset + 12, float(band["q"]))
        return bytes(buf)
    if kind == "vbass":
        for key, offset in VBASS_FIELD_OFFSETS.items():
            if target_value[key] != base_value[key]:
                struct.pack_into("<i", buf, offset, int(target_value[key]))
        return bytes(buf)
    raise ValueError(f"unsupported codec kind {kind!r}")


def values_match(kind: str, decoded: dict[str, Any], target: dict[str, Any]) -> bool:
    """Compare decoded values with requested values using protocol quantization."""
    if kind == "eq":
        if f32(float(decoded["global_gain"])) != f32(float(target["global_gain"])):
            return False
        if len(decoded["bands"]) != len(target["bands"]):
            return False
        for actual, want in zip(decoded["bands"], target["bands"]):
            if int(actual["freq"]) != int(round(want["freq"])):
                return False
            if int(actual["iir_type"]) != int(want["iir_type"]):
                return False
            if f32(float(actual["gain_db"])) != f32(float(want["gain_db"])):
                return False
            if f32(float(actual["q"])) != f32(float(want["q"])):
                return False
        return True
    if kind == "vbass":
        return all(int(decoded[key]) == int(target[key]) for key in VBASS_VALUE_FIELDS)
    raise ValueError(f"unsupported codec kind {kind!r}")
