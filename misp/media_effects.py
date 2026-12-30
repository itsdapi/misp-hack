"""Media controls for the stock JL701N profile. See docs/media-adjustable-nodes.md."""
import math
import struct

# The exciter and widener limits here are editor policy, not SDK limits.
BYPASS = ("is_bypass", "i", 0, 1)
FIELDS = {
    "gain": [BYPASS, ("reverse_phase", "i", 0, 1), ("gain_db", "f", -90, 24)],
    "harmonic": [BYPASS, ("wet_highpass_freq", "I", 20, 20000),
                 ("wet_lowpass_freq", "I", 20, 20000), ("wet_gain", "I", 0, 200),
                 ("dry_gain", "I", 0, 100), ("exciter_type", "I", 0, 0)],
    "stereo": [BYPASS, ("widener", "i", 2, 2), ("intensity", "i", 0, 100)],
    "volume": [(f"level_{n}", "f", -52, 0) for n in range(1, 17)],
}
# No SET_VOL / SET_MUTE flags. With manual adjustment off cur_vol is ignored.
VOLUME_HEADER = struct.pack("<BHiBihH", 0, 16, -52, 2, 0, 1, 64)


def validate(kind, value, where):
    fields = FIELDS[kind]
    if not isinstance(value, dict) or set(value) != {f[0] for f in fields}:
        raise ValueError(f"{where}: invalid {kind} fields")
    previous = -52
    for key, fmt, low, high in fields:
        n = value[key]
        if (type(n) not in (int, float) or not low <= n <= high
                or not math.isfinite(n) or (fmt != "f" and type(n) is not int)):
            raise ValueError(f"{where}: invalid {key}")
        if kind == "volume" and n < previous:
            raise ValueError(f"{where}: volume must be nondecreasing")
        previous = n
    if kind == "harmonic" and value["wet_highpass_freq"] >= value["wet_lowpass_freq"]:
        raise ValueError(f"{where}: invalid exciter frequency range")


def decode(kind, raw):
    offset = 0
    if kind == "volume":
        if raw[:12] != VOLUME_HEADER[:12] or raw[14:16] != VOLUME_HEADER[14:]:
            raise ValueError("Unsupported volume table header")
        offset = 16
    return {key: struct.unpack_from("<" + fmt, raw, offset + i * 4)[0]
            for i, (key, fmt, _, _) in enumerate(FIELDS[kind])}


def patch(kind, raw, base, target):
    buf = bytearray(raw)
    offset = 16 if kind == "volume" else 0
    for i, (key, fmt, _, _) in enumerate(FIELDS[kind]):
        if target[key] != base.get(key):
            struct.pack_into("<" + fmt, buf, offset + 4 * i, target[key])
    return bytes(buf)


def live_block(kind, value):
    validate(kind, value, kind)
    prefix = VOLUME_HEADER if kind == "volume" else b""
    return patch(kind, prefix + bytes(4 * len(FIELDS[kind])), {}, value)
