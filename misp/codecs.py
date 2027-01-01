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

from functools import partial
from misp import profile, media_effects
from tools.stream_tool import MAX_EQ_ORDER, StreamFile, f32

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
    if "is_bypass" in value:
        bypass = value["is_bypass"]
        if not _is_int(bypass) or not 0 <= bypass <= 255:
            raise ValueError(f"{where}: invalid is_bypass")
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
        if not _is_int(kind) or not 0 <= kind <= 8:
            raise ValueError(f"{where}: invalid iir_type")
        if kind in (7, 8):
            if not _is_number(gain_db) or gain_db != int(gain_db) or not 0 <= gain_db <= MAX_EQ_ORDER:
                raise ValueError(f"{where}: EQ order must be an integer from 0 to {MAX_EQ_ORDER}")
        elif not _is_number(gain_db) or not -60 <= gain_db <= 24:
            raise ValueError(f"{where}: invalid gain")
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


# (byte offset, packed type, minimum, maximum). Only expose understood fields.
_SWITCH = (0, "i", 0, 1)
_DYNAMIC_HEADER = {"is_bypass": _SWITCH, "n_section": (4, "i", 1, 4)}
_DYNAMIC_BAND = {
    "bypass": _SWITCH, "fc": (4, "i", 10, 24000), "q": (8, "f", .01, 100),
    "gain_db": (12, "f", -60, 24), "attack_ms": (16, "H", 0, 65535),
    "release_ms": (18, "H", 0, 65535), "threshold": (20, "f", -120, 0),
    "range2": (24, "f", -60, 24), "type": (28, "B", 2, 4),
    "rms_time": (32, "f", 0, 10),
}
_DRC_HEADER = {
    "is_bypass": _SWITCH, "way_num": (4, "i", 2, 3), "order": (8, "i", 2, 4),
    "low_freq": (12, "i", 10, 24000), "high_freq": (16, "i", 10, 24000),
}
_DRC_BAND = {
    "is_bypass": _SWITCH, "attack_ms": (4, "f", 0, 10000),
    "release_ms": (8, "f", 0, 10000), "compress_attack_ms": (12, "f", 0, 10000),
    "compress_release_ms": (16, "f", 0, 10000), "rms_time": (20, "f", 0, 10000),
    "detect_time": (24, "f", 0, 10000), "input_gain_db": (28, "f", -60, 24),
    "output_gain_db": (32, "f", -60, 24), "max_knee_width": (40, "f", 0, 60),
}
_POINT = {"in": (0, "f", -1.6, 158.4), "out": (4, "f", -1.6, 158.4)}
_LAYOUTS = {"dynamic_eq": (_DYNAMIC_HEADER, _DYNAMIC_BAND), "mdrc": (_DRC_HEADER, _DRC_BAND)}


def _decode_dynamics(kind, raw):
    parsed = (StreamFile.parse_mdrc if kind == "mdrc" else StreamFile.parse_dyneq)(raw)
    header, band_fields = _LAYOUTS[kind]
    value = {k: parsed[k] for k in header}
    value["bands"] = [{k: band[k] for k in band_fields} for band in parsed["bands"]]
    if kind == "mdrc":
        for band, original in zip(value["bands"], parsed["bands"]):
            band["thresholds"] = original["thresholds"]
    return value


def _validate_dynamics(kind, value, where):
    def check(obj, fields, *extra):
        if not isinstance(obj, dict) or set(obj) != set(fields).union(extra):
            raise ValueError(f"{where}: invalid {kind} fields")
        for key, (_, fmt, low, high) in fields.items():
            valid = _is_number if fmt == "f" else _is_int
            if not valid(obj[key]) or not low <= obj[key] <= high:
                raise ValueError(f"{where}: invalid {key}")

    header, band_fields = _LAYOUTS[kind]
    check(value, header, "bands")
    if not isinstance(value["bands"], list) or len(value["bands"]) != 4:
        raise ValueError(f"{where}: expected four band records")
    if kind == "mdrc" and (value["order"] == 3 or (value["way_num"] == 3 and value["low_freq"] >= value["high_freq"])):
        raise ValueError(f"{where}: invalid crossover")
    for band in value["bands"]:
        if kind == "dynamic_eq":
            check(band, band_fields)
            continue
        check(band, band_fields, "thresholds")
        points = band["thresholds"]
        if not isinstance(points, list) or not 2 <= len(points) <= 8:
            raise ValueError(f"{where}: invalid curve")
        previous = -math.inf
        for point in points:
            check(point, _POINT)
            x = struct.unpack("<f", struct.pack("<f", point["in"]))[0]
            if x <= previous:
                raise ValueError(f"{where}: curve inputs must increase")
            previous = x


def _patch_dynamics(kind, raw, base, target):
    buf = bytearray(raw)

    def patch(offset, fields, old, new):
        for key, (delta, fmt, _, _) in fields.items():
            if old.get(key) != new[key]:
                struct.pack_into("<" + fmt, buf, offset + delta, new[key])

    header, band_fields = _LAYOUTS[kind]
    patch(0, header, base, target)
    offset = 20
    for i, band in enumerate(target["bands"]):
        old = base["bands"][i]
        if kind == "dynamic_eq":
            patch(8 + 52 * i, band_fields, old, band)
            continue
        length = struct.unpack_from("<I", raw, offset)[0]
        offset += 4
        if length != 64 + 8 * len(band["thresholds"]):
            raise ValueError("MDRC curve point count must match source")
        patch(offset, band_fields, old, band)
        for j, point in enumerate(band["thresholds"]):
            patch(offset + 64 + 8 * j, _POINT, old["thresholds"][j], point)
        offset += length
    return bytes(buf)


def dynamic_live_block(value):
    validate_value("dynamic_eq", value)
    # Stock profile uses old_rms_time=1 and zero algorithm, mode and reserved bytes.
    template = bytearray(216)
    for i in range(4):
        template[8 + 52 * i + 29] = 1
    return _patch_dynamics("dynamic_eq", template, {"bands": [{}] * 4}, value)


def mdrc_live_parts(value):
    """Yield (selector, data) from the JL701N online update layout."""
    validate_value("mdrc", value)
    yield 1, struct.pack("<5i", *(value[key] for key in _DRC_HEADER))
    for index, band in enumerate(value["bands"]):
        if index == 1 and value["way_num"] == 2:
            continue
        points = band["thresholds"]
        # Stock mode=1, flag=1, algorithm and reserved fields zero.
        data = struct.pack("<i8fif4B16x", band["is_bypass"],
                           band["attack_ms"], band["release_ms"],
                           band["compress_attack_ms"], band["compress_release_ms"],
                           band["rms_time"], band["detect_time"],
                           band["input_gain_db"], band["output_gain_db"],
                           len(points), band["max_knee_width"], 0, 1, 1, 0)
        data += b"".join(struct.pack("<ff", p["in"], p["out"]) for p in points)
        yield index + 2, struct.pack("<I", len(data)) + data


VALIDATORS = {
    **{k: partial(media_effects.validate, k) for k in media_effects.FIELDS},
    "dynamic_eq": lambda value, where: _validate_dynamics("dynamic_eq", value, where),
    "mdrc": lambda value, where: _validate_dynamics("mdrc", value, where),
    "eq": validate_eq_value,
    "vbass": validate_vbass_value,
}


def validate_value(kind: str, value: Any, where: str = "config") -> None:
    validator = VALIDATORS.get(kind)
    if validator is None:
        raise ValueError(f"{where}: unsupported config kind {kind!r}")
    validator(value, where)


def decode_value(kind: str, raw_block: bytes) -> dict[str, Any]:
    if kind in media_effects.FIELDS:
        return media_effects.decode(kind, raw_block)
    if kind in _LAYOUTS:
        return _decode_dynamics(kind, raw_block)
    if kind == "eq":
        eq = StreamFile.parse_eq(raw_block)
        return {
            "global_gain": eq["global_gain_db"],
            "is_bypass": eq["is_bypass"],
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
    if kind in media_effects.FIELDS:
        return media_effects.patch(kind, raw_block, base_value, target_value)
    if kind in _LAYOUTS:
        return _patch_dynamics(kind, raw_block, base_value, target_value)
    buf = bytearray(raw_block)
    if kind == "eq":
        if target_value["global_gain"] != base_value["global_gain"]:
            struct.pack_into("<f", buf, 0, float(target_value["global_gain"]))
        if "is_bypass" in target_value and target_value["is_bypass"] != base_value.get("is_bypass"):
            struct.pack_into("<B", buf, 4, int(target_value["is_bypass"]))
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
    if kind in media_effects.FIELDS:
        return media_effects.live_block(kind, decoded) == media_effects.live_block(kind, target)
    if kind in _LAYOUTS:
        def quantized(obj):
            if isinstance(obj, dict):
                return {k: quantized(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [quantized(v) for v in obj]
            return f32(struct.unpack("<f", struct.pack("<f", obj))[0])
        return decoded == quantized(target)
    if kind == "eq":
        if f32(float(decoded["global_gain"])) != f32(float(target["global_gain"])):
            return False
        if "is_bypass" in target and int(decoded["is_bypass"]) != int(target["is_bypass"]):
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
