#!/usr/bin/env python3
"""Xiaomi Sound Party stream.bin inspector and safe in-place editor.

The tuning file is a JieLi jlstream container.  Editing never changes block
sizes, descriptor offsets or file length; all writes are bounded to existing
parameter blocks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


MAX_EQ_ORDER = 6


def jbhash16(s: str) -> int:
    h = 5381
    for c in s.encode("utf-8"):
        h = (h * 33 + c) & 0xFFFFFFFF
    return h & 0xFFFF


def f32(x: float) -> float:
    return float(f"{x:.6g}")


def be_len(h: bytes) -> int:
    # Header: b0=type, b1=flags|len[17:16], b2=len[7:0], b3=len[15:8]
    return ((h[1] & 3) << 16) | (h[3] << 8) | h[2]


@dataclass
class Section:
    type: int
    start: int
    payload: int
    length: int
    flags: int

    @property
    def end(self) -> int:
        return self.payload + self.length


@dataclass
class Descriptor:
    index: int
    file_offset: int
    type: int
    uuid: int
    subid: int
    mode_index: int
    node_name_uuid: int
    config_name_uuid: int
    config_index: int
    offset: int        # relative to section-5 payload start
    size: int
    reserved: bytes

    @property
    def node_id(self) -> bytes:
        return struct.pack("<HB", self.uuid, self.subid)


@dataclass
class Link:
    out_uuid: int
    out_number: int
    out_port: int
    in_uuid: int
    in_number: int
    in_port: int


class StreamFile:
    def __init__(self, raw: bytes):
        self.data = bytearray(raw)
        self.sections: list[Section] = []
        self.descriptors: list[Descriptor] = []
        self.sentinel_off = 0
        self.data_start = 0
        self.name_by_id: dict[bytes, str] = {}
        self.id_by_name: dict[str, bytes] = {}
        self.pipelines: dict[int, list[Link]] = {}
        self.pipeline_groups: dict[int, list[tuple[int, str]]] = {}
        self.strings: dict[int, str] = {}
        self.redirects: list[dict[str, int]] = []
        self._parse()

    # ---------- container parsing ----------
    def _parse(self) -> None:
        d = self.data
        p = 0
        while p + 4 <= len(d):
            typ, flags = d[p], d[p + 1] & ~3
            ln = be_len(d[p:p + 4])
            if p + 4 + ln > len(d):
                raise ValueError(f"section {typ} at {p:#x} overruns file ({ln:#x})")
            self.sections.append(Section(typ, p, p + 4, ln, flags))
            p += 4 + ln
        if p != len(d):
            raise ValueError(f"trailing bytes after last section: {p:#x} != {len(d):#x}")

        sec = {s.type: s for s in self.sections}
        for req in (0, 2, 3, 4, 5, 6, 7, 8, 10):
            if req not in sec:
                raise ValueError(f"missing section type {req}")
        self.sec = sec
        self._parse_pipelines()
        self._parse_names()
        self._parse_sec5()
        self._parse_strings()
        self._parse_groups()
        self._parse_redirects()

    def _parse_pipelines(self) -> None:
        s = self.sec[0]
        p, end = s.payload, s.end
        while p < end:
            if p + 4 > end:
                raise ValueError("truncated pipeline record header")
            uuid, ln = struct.unpack_from("<HH", self.data, p)
            p += 4
            if p + ln > end or ln % 8:
                raise ValueError(f"bad pipeline {uuid:#x} length {ln}")
            links = []
            for i in range(0, ln, 8):
                vals = struct.unpack_from("<HBBHBB", self.data, p + i)
                links.append(Link(*vals))
            self.pipelines[uuid] = links
            p += ln
        if p != end:
            raise ValueError("pipeline section size mismatch")

    def _parse_names(self) -> None:
        s = self.sec[2]
        p, end = s.payload, s.end
        while p < end:
            if p + 2 > end:
                raise ValueError("truncated name record")
            ln = struct.unpack_from("<H", self.data, p)[0]
            p += 2
            if ln < 3 or p + ln > end:
                raise ValueError(f"bad name record length {ln}")
            rec = bytes(self.data[p:p + ln])
            nid = rec[:3]
            name = rec[3:].split(b"\0", 1)[0].decode("utf-8", "replace")
            self.name_by_id[nid] = name
            self.id_by_name[name] = nid
            p += ln
        if p != end:
            raise ValueError("name section size mismatch")

    def _parse_sec5(self) -> None:
        s = self.sec[5]
        base = s.payload
        if base + 16 > s.end:
            raise ValueError("short section 5")
        version = struct.unpack_from("<H", self.data, base)[0]
        if version != 4:
            raise ValueError(f"unexpected node file version {version}")
        self.node_file_version = version
        p = base + 16
        while True:
            if p + 32 > s.end:
                raise ValueError("descriptor table overruns section 5")
            typ = self.data[p]
            if typ == 0xFF:
                self.sentinel_off = p
                break
            fields = struct.unpack_from("<BHBBHHBIH16s", self.data, p)
            desc = Descriptor(
                index=len(self.descriptors),
                file_offset=p,
                type=fields[0], uuid=fields[1], subid=fields[2],
                mode_index=fields[3], node_name_uuid=fields[4],
                config_name_uuid=fields[5], config_index=fields[6],
                offset=fields[7], size=fields[8], reserved=fields[9],
            )
            self.descriptors.append(desc)
            p += 32
        self.data_start = self.sentinel_off + 4
        if self.data_start != base + 0xF94:
            # The original layout reserves 4 sentinel bytes only.
            print(f"warning: data_start {self.data_start:#x}, expected {base + 0xF94:#x}",
                  file=sys.stderr)
        for desc in self.descriptors:
            if desc.size == 0:
                continue
            if desc.offset < self.data_start - base:
                raise ValueError(f"descriptor {desc.index} offset before data start")
            if base + desc.offset + desc.size > s.end:
                raise ValueError(f"descriptor {desc.index} block overruns section 5")

    def _parse_strings(self) -> None:
        units = [x for x in self.descriptors if x.type == 5]
        if len(units) != 1:
            raise ValueError(f"expected one type-5 string table, got {len(units)}")
        d = units[0]
        p = self.block_off(d)
        end = p + d.size
        while p + 3 <= end:
            uid = struct.unpack_from("<H", self.data, p)[0]
            ln = self.data[p + 2]
            p += 3
            if p + ln > end:
                raise ValueError("string table entry overruns")
            self.strings[uid] = bytes(self.data[p:p + ln]).decode("utf-8", "replace")
            p += ln
        if p != end:
            raise ValueError("string table has trailing bytes")

    def _parse_groups(self) -> None:
        for d in self.descriptors:
            if d.type != 4:
                continue
            p = self.block_off(d)
            uid, num, reserve = struct.unpack_from("<HBB", self.data, p)
            if 4 + 2 * num != d.size:
                raise ValueError(f"bad group_param size for {uid:#x}")
            names = struct.unpack_from(f"<{num}H", self.data, p + 4)
            self.pipeline_groups[d.uuid] = [
                (nu, self.strings.get(nu, f"<{nu:#06x}>")) for nu in names
            ]

    def _parse_redirects(self) -> None:
        s = self.sec[7]
        p, end = s.payload, s.end
        while p < end:
            if p + 2 > end:
                raise ValueError("truncated redirect record")
            ln = struct.unpack_from("<H", self.data, p)[0]
            p += 2
            if ln < 6 or p + ln > end:
                raise ValueError(f"bad redirect length {ln}")
            rec = bytes(self.data[p:p + ln])
            uid, subid = struct.unpack_from("<HB", rec, 0)
            pipe, source_subid = struct.unpack_from("<HB", rec, 3)
            self.redirects.append({
                "sink_uuid": uid, "sink_subid": subid,
                "pipeline": pipe, "source_subid": source_subid,
            })
            p += ln

    # ---------- lookup ----------
    def block_off(self, d: Descriptor) -> int:
        return self.sec[5].payload + d.offset

    def block(self, d: Descriptor) -> bytes:
        p = self.block_off(d)
        return bytes(self.data[p:p + d.size])

    def node_id(self, uuid: int, subid: int) -> bytes:
        return struct.pack("<HB", uuid, subid)

    def display_id(self, uuid: int, subid: int) -> str:
        nid = self.node_id(uuid, subid)
        return self.name_by_id.get(nid, f"<{uuid:#06x}:{subid:#04x}>")

    def find_form(self, name: str, mode_index: int, config_index: int = 0) -> Descriptor:
        """Mirror jlstream_read_form_node_info_base(): first matching descriptor.

        The runtime ignores descriptor.type when matching; it matches only
        mode_index, JBHash16(name), and config_index.
        """
        target = jbhash16(name)
        for d in self.descriptors:
            if d.mode_index == mode_index and d.node_name_uuid == target and d.config_index == config_index:
                return d
        raise KeyError(f"no descriptor for {name!r} mode={mode_index} cfg={config_index}")

    def find_all_form(self, name: str, config_index: int = 0) -> list[Descriptor]:
        target = jbhash16(name)
        return [d for d in self.descriptors
                if d.node_name_uuid == target and d.config_index == config_index]

    def descriptors_for_node(self, name: str) -> list[Descriptor]:
        nid = self.id_by_name.get(name)
        if nid is not None:
            uid, sub = struct.unpack("<HB", nid)
            return [d for d in self.descriptors if d.uuid == uid and d.subid == sub]
        return self.find_all_form(name)

    # ---------- structured block decoders ----------
    @staticmethod
    def parse_eq(raw: bytes) -> dict[str, Any]:
        if len(raw) != 200:
            raise ValueError(f"EQ block size {len(raw)} != 200")
        global_gain = struct.unpack_from("<f", raw, 0)[0]
        is_bypass = raw[4]
        seg_num = raw[5]
        if seg_num != 12:
            raise ValueError(f"unexpected EQ seg_num {seg_num}")
        segs = []
        for i in range(12):
            idx, typ, freq, gain, q = struct.unpack_from("<HHIff", raw, 8 + i * 16)
            segs.append({
                "index": idx, "iir_type": typ, "freq": freq,
                "gain_db": f32(gain), "q": f32(q),
            })
        return {
            "global_gain_db": f32(global_gain),
            "is_bypass": is_bypass,
            "seg_num": seg_num,
            "bands": segs,
        }

    @staticmethod
    def parse_dyneq(raw: bytes) -> dict[str, Any]:
        if len(raw) != 216:
            raise ValueError(f"DynamicEQ block size {len(raw)} != 216")
        is_bypass, nsection = struct.unpack_from("<ii", raw, 0)
        bands = []
        for i in range(4):
            r = raw[8 + i * 52: 8 + (i + 1) * 52]
            bypass, fc = struct.unpack_from("<ii", r, 0)
            q, gain = struct.unpack_from("<ff", r, 8)
            attack, release = struct.unpack_from("<HH", r, 16)
            threshold, range2 = struct.unpack_from("<ff", r, 20)
            bits = struct.unpack_from("<I", r, 28)[0]
            rms = struct.unpack_from("<f", r, 32)[0]
            bands.append({
                "bypass": bypass, "fc": fc, "q": f32(q), "gain_db": f32(gain),
                "attack_ms": attack, "release_ms": release,
                "threshold": f32(threshold), "range2": f32(range2),
                "type": bits & 0xFF, "old_rms_time": (bits >> 8) & 0xFF,
                "algorithm": (bits >> 16) & 0xFF, "effect_mode": (bits >> 24) & 0xFF,
                "rms_time": f32(rms),
                "reserved_zero": not any(r[36:52]),
            })
        return {"is_bypass": is_bypass, "n_section": nsection, "bands": bands}

    @staticmethod
    def parse_drc_tool(raw: bytes) -> dict[str, Any]:
        if len(raw) < 64:
            raise ValueError(f"DRC tool block too short: {len(raw)}")
        bypass = struct.unpack_from("<i", raw, 0)[0]
        fl = struct.unpack_from("<8f", raw, 4)
        tnum = struct.unpack_from("<i", raw, 36)[0]
        knee = struct.unpack_from("<f", raw, 40)[0]
        alg, mode, flag, resv = struct.unpack_from("<4B", raw, 44)
        expected = 64 + 8 * tnum
        if len(raw) != expected:
            raise ValueError(f"DRC tool length {len(raw)} != {expected} for {tnum} thresholds")
        ths = []
        for i in range(tnum):
            it, ot = struct.unpack_from("<ff", raw, 64 + 8 * i)
            ths.append({"in": f32(it), "out": f32(ot)})
        return {
            "is_bypass": bypass,
            "attack_ms": f32(fl[0]), "release_ms": f32(fl[1]),
            "compress_attack_ms": f32(fl[2]), "compress_release_ms": f32(fl[3]),
            "rms_time": f32(fl[4]), "detect_time": f32(fl[5]),
            "input_gain_db": f32(fl[6]), "output_gain_db": f32(fl[7]),
            "threshold_num": tnum, "max_knee_width": f32(knee),
            "algorithm": alg, "mode": mode, "flag": flag, "reserved": resv,
            "thresholds": ths,
        }

    @classmethod
    def parse_mdrc(cls, raw: bytes) -> dict[str, Any]:
        if len(raw) < 20:
            raise ValueError("short MDRC block")
        bypass, ways, order, low, high = struct.unpack_from("<5i", raw, 0)
        p = 20
        bands = []
        for i in range(4):
            if p + 4 > len(raw):
                raise ValueError("truncated MDRC band length")
            ln = struct.unpack_from("<I", raw, p)[0]
            p += 4
            if p + ln > len(raw):
                raise ValueError("MDRC band overruns block")
            bands.append({"length": ln, **cls.parse_drc_tool(raw[p:p + ln])})
            p += ln
        if p != len(raw):
            raise ValueError(f"MDRC trailing bytes: {len(raw) - p}")
        return {"is_bypass": bypass, "way_num": ways, "order": order,
                "low_freq": low, "high_freq": high, "bands": bands}

    def summarize(self, d: Descriptor) -> dict[str, Any]:
        raw = self.block(d)
        base = {
            "descriptor_index": d.index, "type": d.type,
            "uuid": f"{d.uuid:#06x}", "subid": d.subid, "mode_index": d.mode_index,
            "node_name_uuid": f"{d.node_name_uuid:#06x}",
            "config_index": d.config_index, "offset": d.offset,
            "file_offset": self.block_off(d), "size": d.size,
        }
        try:
            if d.type == 1:
                base["kind"] = "eq"
                base["value"] = self.parse_eq(raw)
            elif d.type == 6:
                base["kind"] = "drc_advance"
                base["value"] = self.parse_drc_tool(raw)
            elif d.type == 9:
                base["kind"] = "mdrc"
                base["value"] = self.parse_mdrc(raw)
            elif d.type == 3 and d.uuid == 0x4731 and d.size == 216:
                base["kind"] = "dynamic_eq"
                base["value"] = self.parse_dyneq(raw)
            elif d.type == 3 and d.uuid == 0xb0d5:
                v = struct.unpack_from("<12i", raw, 0)
                base["kind"] = "virtual_bass"
                base["value"] = {
                    "is_bypass": v[0], "ratio": v[1], "boost": v[2], "fc": v[3],
                    "keep_low_freq": v[4], "reserved": list(v[5:12]),
                }
            elif d.type == 3 and d.uuid == 0x1b2a:
                v = struct.unpack_from("<i", raw, 0)[0]
                w = struct.unpack_from("<5I", raw, 4)
                base["kind"] = "harmonic_exciter"
                base["value"] = {
                    "is_bypass": v, "wet_highpass_freq": w[0], "wet_lowpass_freq": w[1],
                    "wet_gain": w[2], "dry_gain": w[3], "exciter_type": w[4],
                }
            elif d.type == 3 and d.uuid == 0x88e5:
                v = struct.unpack_from("<3i", raw, 0)
                base["kind"] = "stereo_widener"
                base["value"] = {"is_bypass": v[0], "widener": v[1], "intensity": v[2]}
            elif d.type == 3 and d.uuid == 0xa904:
                v = struct.unpack_from("<iif", raw, 0)
                base["kind"] = "gain"
                base["value"] = {"is_bypass": v[0], "reverse_phase": v[1], "gain_db": f32(v[2])}
            elif d.type == 3 and d.uuid == 0xb7c4:
                v = struct.unpack_from("<iiiff", raw, 0)
                base["kind"] = "noise_gate"
                base["value"] = {
                    "is_bypass": v[0], "attack_ms": v[1], "release_ms": v[2],
                    "threshold_db": f32(v[3]), "low_threshold_gain_db": f32(v[4]),
                }
            elif d.type == 3 and d.uuid == 0xa4e1:
                ints = struct.unpack_from("<8i", raw, 0)
                flts = struct.unpack_from("<8f", raw, 32)
                base["kind"] = "effect_dev0"
                base["value"] = {"int_param": list(ints), "float_param": [f32(x) for x in flts]}
            elif d.type == 3 and d.uuid == 0x74e3 and d.size in (16, 76, 80):
                ints = struct.unpack_from("<4i", raw, 0)
                rest = raw[16:]
                flts = []
                if d.size >= 80:
                    flts = [f32(x) for x in struct.unpack_from("<16f", raw, 16)]
                base["kind"] = "volume_table"
                base["value"] = {"header_i32": list(ints), "table_head": list(rest), "table_db": flts}
            elif d.type == 3 and d.uuid == 0xbf8e:
                base["kind"] = "channel_merge"
                base["value"] = {"raw_i32": struct.unpack_from("<i", raw, 0)[0]}
            elif d.type == 3 and d.uuid == 0xe62a:
                base["kind"] = "mixer"
                base["value"] = {"raw_bytes": raw.hex(" ")}
            elif d.type == 3:
                base["kind"] = "form_raw"
                base["value"] = {"hex": raw.hex(" ")}
            else:
                base["kind"] = f"type_{d.type}"
                base["value"] = {"hex": raw[:128].hex(" ")}
        except Exception as e:
            base["kind"] = "parse_error"
            base["error"] = str(e)
        return base

    # ---------- in-place edit helpers ----------
    def _require_block(self, name: str, mode_index: int, config_index: int = 0) -> tuple[Descriptor, int]:
        d = self.find_form(name, mode_index, config_index)
        return d, self.block_off(d)

    def set_eq_global(self, name: str, mode_index: int, gain_db: float, config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        self._check_kind(d, "eq", 200)
        if not (-120.0 <= gain_db <= 40.0):
            raise ValueError(f"unreasonable EQ global gain {gain_db}")
        struct.pack_into("<f", self.data, p, float(gain_db))

    def set_eq_band(self, name: str, mode_index: int, band: int, *,
                    freq: int | None = None, gain_db: float | None = None,
                    q: float | None = None, iir_type: int | None = None,
                    config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        self._check_kind(d, "eq", 200)
        if not (0 <= band < 12):
            raise ValueError(f"EQ band {band} out of range 0..11")
        o = p + 8 + band * 16
        idx, typ, fr, gn, qq = struct.unpack_from("<HHIff", self.data, o)
        if iir_type is not None:
            if not (0 <= iir_type <= 8):
                raise ValueError(f"bad IIR type {iir_type}")
            typ = iir_type
        if freq is not None:
            if not (10 <= freq <= 24000):
                raise ValueError(f"bad EQ freq {freq}")
            fr = int(freq)
        if gain_db is not None:
            if not (-60.0 <= gain_db <= 24.0):
                raise ValueError(f"unreasonable EQ gain {gain_db}")
            gn = float(gain_db)
        if typ in (7, 8) and not (gn.is_integer() and 0 <= gn <= MAX_EQ_ORDER):
            raise ValueError(f"EQ order must be an integer from 0 to {MAX_EQ_ORDER}")
        if q is not None:
            if not (0.01 <= q <= 100.0):
                raise ValueError(f"unreasonable EQ Q {q}")
            qq = float(q)
        struct.pack_into("<HHIff", self.data, o, idx, typ, fr, gn, qq)

    def set_gain(self, name: str, mode_index: int, gain_db: float,
                 is_bypass: int | None = None, reverse_phase: int | None = None,
                 config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 3 or d.uuid != 0xa904 or d.size != 12:
            raise ValueError(f"{name} is not a 12-byte gain block")
        if is_bypass is not None:
            struct.pack_into("<i", self.data, p, int(is_bypass))
        if reverse_phase is not None:
            struct.pack_into("<i", self.data, p + 4, int(reverse_phase))
        if not (-90.0 <= gain_db <= 24.0):
            raise ValueError(f"unreasonable gain {gain_db}")
        struct.pack_into("<f", self.data, p + 8, float(gain_db))

    def set_int_bypass(self, name: str, mode_index: int, is_bypass: int,
                       config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 3 or d.size < 4:
            raise ValueError(f"{name} is not a form block with bypass word")
        struct.pack_into("<i", self.data, p, int(bool(is_bypass)))

    def set_dyneq_header(self, name: str, mode_index: int, *,
                         is_bypass: int | None = None, n_section: int | None = None,
                         config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 3 or d.uuid != 0x4731 or d.size != 216:
            raise ValueError(f"{name} is not a DynamicEQ block")
        if is_bypass is not None:
            struct.pack_into("<i", self.data, p, int(is_bypass))
        if n_section is not None:
            if not (1 <= n_section <= 4):
                raise ValueError("n_section must be 1..4")
            struct.pack_into("<i", self.data, p + 4, int(n_section))

    def set_dyneq_band(self, name: str, mode_index: int, band: int, *,
                       bypass: int | None = None, fc: int | None = None,
                       q: float | None = None, gain_db: float | None = None,
                       attack_ms: int | None = None, release_ms: int | None = None,
                       threshold: float | None = None, range2: float | None = None,
                       iir_type: int | None = None, algorithm: int | None = None,
                       effect_mode: int | None = None, rms_time: float | None = None,
                       config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 3 or d.uuid != 0x4731 or d.size != 216:
            raise ValueError(f"{name} is not a DynamicEQ block")
        if not (0 <= band < 4):
            raise ValueError("DynamicEQ band must be 0..3")
        o = p + 8 + band * 52
        byp, fcv = struct.unpack_from("<ii", self.data, o)
        qv, gv = struct.unpack_from("<ff", self.data, o + 8)
        att, rel = struct.unpack_from("<HH", self.data, o + 16)
        th, r2 = struct.unpack_from("<ff", self.data, o + 20)
        bits = struct.unpack_from("<I", self.data, o + 28)[0]
        rms = struct.unpack_from("<f", self.data, o + 32)[0]
        if bypass is not None: byp = int(bypass)
        if fc is not None:
            if not (10 <= fc <= 24000): raise ValueError("bad DynamicEQ fc")
            fcv = int(fc)
        if q is not None:
            if not (0.01 <= q <= 100.0): raise ValueError("bad DynamicEQ Q")
            qv = float(q)
        if gain_db is not None:
            if not (-60.0 <= gain_db <= 24.0): raise ValueError("bad DynamicEQ gain")
            gv = float(gain_db)
        if attack_ms is not None: att = int(attack_ms)
        if release_ms is not None: rel = int(release_ms)
        if threshold is not None: th = float(threshold)
        if range2 is not None: r2 = float(range2)
        if iir_type is not None: bits = (bits & ~0xFF) | (iir_type & 0xFF)
        if algorithm is not None: bits = (bits & ~0xFF0000) | ((algorithm & 0xFF) << 16)
        if effect_mode is not None: bits = (bits & 0x00FFFFFF) | ((effect_mode & 0xFF) << 24)
        if rms_time is not None: rms = float(rms_time)
        struct.pack_into("<ii", self.data, o, byp, fcv)
        struct.pack_into("<ff", self.data, o + 8, qv, gv)
        struct.pack_into("<HH", self.data, o + 16, att, rel)
        struct.pack_into("<ff", self.data, o + 20, th, r2)
        struct.pack_into("<I", self.data, o + 28, bits)
        struct.pack_into("<f", self.data, o + 32, rms)

    def set_effect_dev(self, name: str, mode_index: int, *,
                       int_params: dict[int, int] | None = None,
                       float_params: dict[int, float] | None = None,
                       config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 3 or d.uuid != 0xa4e1 or d.size != 64:
            raise ValueError(f"{name} is not a 64-byte effect_dev block")
        for idx, val in (int_params or {}).items():
            if not (0 <= idx < 8):
                raise ValueError("effect_dev int index must be 0..7")
            struct.pack_into("<i", self.data, p + idx * 4, int(val))
        for idx, val in (float_params or {}).items():
            if not (0 <= idx < 8):
                raise ValueError("effect_dev float index must be 0..7")
            struct.pack_into("<f", self.data, p + 32 + idx * 4, float(val))

    def set_vbass(self, name: str, mode_index: int, *,
                  is_bypass: int | None = None, ratio: int | None = None,
                  boost: int | None = None, fc: int | None = None,
                  keep_low_freq: int | None = None, config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 3 or d.uuid != 0xb0d5 or d.size != 48:
            raise ValueError(f"{name} is not a 48-byte virtual bass block")
        for off, val in ((0, is_bypass), (4, ratio), (8, boost), (12, fc), (16, keep_low_freq)):
            if val is not None:
                struct.pack_into("<i", self.data, p + off, int(val))

    def set_harmonic(self, name: str, mode_index: int, *,
                     is_bypass: int | None = None, wet_highpass_freq: int | None = None,
                     wet_lowpass_freq: int | None = None, wet_gain: int | None = None,
                     dry_gain: int | None = None, exciter_type: int | None = None,
                     config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 3 or d.uuid != 0x1b2a or d.size != 24:
            raise ValueError(f"{name} is not a 24-byte harmonic exciter block")
        for i, val in enumerate((is_bypass, wet_highpass_freq, wet_lowpass_freq,
                                 wet_gain, dry_gain, exciter_type)):
            if val is not None:
                struct.pack_into("<I", self.data, p + i * 4, int(val) & 0xFFFFFFFF)

    def set_stereo_widener(self, name: str, mode_index: int, *,
                           is_bypass: int | None = None, widener: int | None = None,
                           intensity: int | None = None, config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 3 or d.uuid != 0x88e5 or d.size != 12:
            raise ValueError(f"{name} is not a 12-byte stereo widener block")
        for i, val in enumerate((is_bypass, widener, intensity)):
            if val is not None:
                struct.pack_into("<i", self.data, p + i * 4, int(val))

    def set_mdrc_bypass(self, name: str, mode_index: int, is_bypass: int,
                        config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 9 or d.uuid != 0x74cb:
            raise ValueError(f"{name} is not an MDRC block")
        struct.pack_into("<i", self.data, p, int(bool(is_bypass)))

    def set_drc_bypass(self, name: str, mode_index: int, is_bypass: int,
                       config_index: int = 0) -> None:
        d, p = self._require_block(name, mode_index, config_index)
        if d.type != 6 or d.uuid != 0x4250:
            raise ValueError(f"{name} is not a DRC advance block")
        struct.pack_into("<i", self.data, p, int(bool(is_bypass)))

    @staticmethod
    def _check_kind(d: Descriptor, kind: str, size: int) -> None:
        if d.type != 1 or d.size != size:
            raise ValueError(f"descriptor {d.index} is not an EQ block ({kind})")

    def validate(self) -> dict[str, Any]:
        # Full structural re-parse + descriptor-table consistency.
        other = StreamFile(bytes(self.data))
        changed_meta = []
        if len(other.data) != len(self.data):
            raise ValueError("length changed")
        if len(other.descriptors) != len(self.descriptors):
            raise ValueError("descriptor count changed")
        for a, b in zip(self.descriptors, other.descriptors):
            if (a.type, a.uuid, a.subid, a.mode_index, a.node_name_uuid,
                    a.config_name_uuid, a.config_index, a.offset, a.size) != \
               (b.type, b.uuid, b.subid, b.mode_index, b.node_name_uuid,
                    b.config_name_uuid, b.config_index, b.offset, b.size):
                changed_meta.append(a.index)
        if changed_meta:
            raise ValueError(f"descriptor metadata changed: {changed_meta}")
        # Re-parse all decodable blocks to catch malformed edits.
        errors = []
        for d in other.descriptors:
            if d.type in (1, 3, 6, 9) and d.size:
                s = other.summarize(d)
                if s.get("kind") == "parse_error":
                    errors.append((d.index, s.get("error")))
        if errors:
            raise ValueError(f"block parse errors after edit: {errors[:5]}")
        return {
            "size": len(self.data),
            "sha256": hashlib.sha256(self.data).hexdigest(),
            "descriptors": len(self.descriptors),
            "sections": len(self.sections),
            "stored_crc16": f"{struct.unpack_from('<H', self.data, self.sec[3].payload)[0]:#06x}",
        }

    def diff_bytes(self, other: bytes) -> list[tuple[int, int]]:
        if len(other) != len(self.data):
            raise ValueError("size mismatch")
        spans = []
        i = 0
        n = len(self.data)
        while i < n:
            if self.data[i] != other[i]:
                j = i + 1
                while j < n and self.data[j] != other[j]:
                    j += 1
                spans.append((i, j))
                i = j
            else:
                i += 1
        return spans


# ---------- presentation helpers ----------
def section_table(sf: StreamFile) -> list[dict[str, Any]]:
    out = []
    for s in sf.sections:
        out.append({
            "type": s.type, "offset": f"{s.start:#06x}",
            "payload": f"{s.payload:#06x}", "length": s.length,
            "flags": s.flags,
        })
    return out


def media_summary(sf: StreamFile) -> dict[str, Any]:
    groups = sf.pipeline_groups.get(0x1408, [])
    media_nodes = []
    seen = set()
    descs = sf.descriptors
    # Descriptors whose uuid appears in the Media pipeline.
    media_q = 0x1408
    links = sf.pipelines.get(media_q, [])
    ids = []
    for l in links:
        for uid, sub in ((l.out_uuid, l.out_number), (l.in_uuid, l.in_number)):
            if uid not in (0x603A, 0xEB56, 0x0000) and (uid, sub) not in ids:
                ids.append((uid, sub))
    for uid, sub in ids:
        ds = [d for d in descs if d.uuid == uid and d.subid == sub and d.type not in (4, 5, 7)]
        if not ds:
            continue
        d = ds[0]
        nm = sf.display_id(uid, sub)
        entry = {"node": nm, "uuid": f"{uid:#06x}", "subid": sub, "blocks": []}
        for dd in ds:
            if dd.mode_index > 1:
                continue
            s = sf.summarize(dd)
            v = s.get("value", {})
            short = {"mode": dd.mode_index, "kind": s["kind"], "offset": f"{s['file_offset']:#06x}", "size": dd.size}
            if s["kind"] == "eq":
                short["global_gain_db"] = v["global_gain_db"]
                short["nonflat"] = [
                    {"band": b["index"], "type": b["iir_type"], "freq": b["freq"],
                     "gain": b["gain_db"], "q": b["q"]}
                    for b in v["bands"]
                    if abs(b["gain_db"]) > 1e-6 or b["iir_type"] not in (2, 7, 8)
                ]
            elif s["kind"] == "gain":
                short.update(v)
            elif s["kind"] in ("dynamic_eq", "virtual_bass", "harmonic_exciter",
                               "stereo_widener", "noise_gate", "effect_dev0"):
                if "is_bypass" in v:
                    short["is_bypass"] = v["is_bypass"]
                if s["kind"] == "dynamic_eq":
                    short["n_section"] = v["n_section"]
                    short["bands_used"] = v["bands"][:v["n_section"]]
                if s["kind"] in ("virtual_bass", "harmonic_exciter", "stereo_widener"):
                    short["value"] = v
            elif s["kind"] == "mdrc":
                short.update({"is_bypass": v["is_bypass"], "way_num": v["way_num"],
                              "order": v["order"], "low_freq": v["low_freq"],
                              "high_freq": v["high_freq"]})
            entry["blocks"].append(short)
        media_nodes.append(entry)
    return {"groups": [
                {"mode_index": i, "name": nm, "uuid": f"{uid:#06x}"}
                for i, (uid, nm) in enumerate(groups)
            ],
            "nodes": media_nodes}


def print_media(sf: StreamFile) -> None:
    groups = sf.pipeline_groups.get(0x1408, [])
    print("MEDIA PIPELINE 0x1408")
    print("  parameter groups:", ", ".join(f"{i}={nm} ({uid:#06x})" for i, (uid, nm) in enumerate(groups)))
    print("  groups select mode_index at runtime; 0=standard, 1=BASS")
    # show the two source chains: A2DP_RX7 branch and source-tag branch until output
    print("\n  links:")
    for i, l in enumerate(sf.pipelines[0x1408]):
        on = sf.display_id(l.out_uuid, l.out_number)
        inn = sf.display_id(l.in_uuid, l.in_number)
        print(f"  {i:3d}: {on:22s}[p{l.out_port}] -> {inn:22s}[p{l.in_port}]")
    print("\n  fields with mode-specific blocks (via name lookup):")
    for name in ["Eq0Media", "EQ74Media", "EQ75Media", "EQ76Media", "EQ77Media", "EQ80Media",
                 "DynamicMedia", "DynamicEQMedia", "EffectDev1Media", "EffectDev2Media",
                 "Gain3Media", "Gain4Media", "VBassMedia", "HarmonicMedia",
                 "StereoWide88E51", "NoiseGateMedia", "MDRC1Media", "MDRC2Media"]:
        ds = sf.find_all_form(name)
        if not ds:
            continue
        parts = []
        for d in ds:
            s = sf.summarize(d)
            v = s.get("value", {})
            if s["kind"] == "eq":
                parts.append(f"m{d.mode_index}@{s['file_offset']:#x} g={v['global_gain_db']:+g}dB")
            elif s["kind"] == "gain":
                parts.append(f"m{d.mode_index}@{s['file_offset']:#x} {v['gain_db']:+g}dB byp={v['is_bypass']}")
            elif s["kind"] == "dynamic_eq":
                b0 = v["bands"][0] if v["bands"] else {}
                parts.append(f"m{d.mode_index}@{s['file_offset']:#x} n={v['n_section']} b0={b0.get('fc')}Hz {b0.get('gain_db'):+g}dB Q{b0.get('q')} byp={v['is_bypass']}")
            elif s["kind"] == "mdrc":
                parts.append(f"m{d.mode_index}@{s['file_offset']:#x} byp={v['is_bypass']} ways={v['way_num']} {v['low_freq']}/{v['high_freq']}Hz")
            elif "is_bypass" in v:
                parts.append(f"m{d.mode_index}@{s['file_offset']:#x} byp={v['is_bypass']}")
            else:
                parts.append(f"m{d.mode_index}@{s['file_offset']:#x} {s['kind']}")
        print(f"  {name:22s}: " + "; ".join(parts))


def print_info(sf: StreamFile) -> None:
    print(f"stream.bin: {len(sf.data)} bytes  sha256={hashlib.sha256(sf.data).hexdigest()}")
    print(f"node_file_version={sf.node_file_version} descriptors={len(sf.descriptors)} "
          f"data_start={sf.data_start:#x}")
    print("\nsections:")
    for s in sf.sections:
        print(f"  type {s.type:2d} @{s.start:#06x} payload {s.payload:#06x} len {s.length}")
    print("\npipelines:")
    for uid, links in sf.pipelines.items():
        gs = sf.pipeline_groups.get(uid, [])
        gn = ",".join(nm for _, nm in gs) if gs else "-"
        print(f"  {uid:#06x}: {len(links):3d} links  groups={gn}")
    print("\nredirect map (sink -> pipeline/source):")
    for r in sf.redirects:
        print(f"  sink {r['sink_uuid']:#06x}:{r['sink_subid']} -> pipeline {r['pipeline']:#06x} source subid {r['source_subid']}")

    print("\nMedia summary:")
    ms = media_summary(sf)
    print("  groups:", ms["groups"])
    for n in ms["nodes"]:
        for b in n["blocks"]:
            if b["kind"] == "eq":
                print(f"  {n['node']:22s} mode {b['mode']} EQ @{b['offset']} global {b['global_gain_db']:+g} dB")
            elif b["kind"] == "gain":
                print(f"  {n['node']:22s} mode {b['mode']} gain {b['gain_db']:+g} dB (bypass={b['is_bypass']})")
            elif b["kind"] == "dynamic_eq":
                print(f"  {n['node']:22s} mode {b['mode']} DynamicEQ n={b['n_section']}")
            elif b["kind"] == "mdrc":
                print(f"  {n['node']:22s} mode {b['mode']} MDRC bypass={b['is_bypass']}")
            elif b["kind"] in ("virtual_bass", "harmonic_exciter", "stereo_widener", "noise_gate"):
                print(f"  {n['node']:22s} mode {b['mode']} {b['kind']} bypass={b.get('is_bypass')}")
            else:
                print(f"  {n['node']:22s} mode {b['mode']} {b['kind']} @{b['offset']} ({b['size']} B)")


def apply_patch(sf: StreamFile, patch: dict[str, Any]) -> list[str]:
    log = []
    for i, e in enumerate(patch.get("edits", [])):
        op = e["op"]
        name = e["node"]
        mode = e.get("mode", 0)
        cfg = e.get("config_index", 0)
        if op == "set_eq_global":
            sf.set_eq_global(name, mode, e["value"], cfg)
        elif op == "set_eq_band":
            sf.set_eq_band(name, mode, e["band"],
                           freq=e.get("freq"), gain_db=e.get("gain_db"),
                           q=e.get("q"), iir_type=e.get("iir_type"),
                           config_index=cfg)
        elif op == "set_gain":
            sf.set_gain(name, mode, e["gain_db"], e.get("is_bypass"),
                        e.get("reverse_phase"), cfg)
        elif op == "set_bypass":
            sf.set_int_bypass(name, mode, e["value"], cfg)
        elif op == "set_dyneq_header":
            sf.set_dyneq_header(name, mode, is_bypass=e.get("is_bypass"),
                                n_section=e.get("n_section"), config_index=cfg)
        elif op == "set_dyneq_band":
            sf.set_dyneq_band(name, mode, e["band"],
                              bypass=e.get("bypass"), fc=e.get("fc"), q=e.get("q"),
                              gain_db=e.get("gain_db"), attack_ms=e.get("attack_ms"),
                              release_ms=e.get("release_ms"),
                              threshold=e.get("threshold"), range2=e.get("range2"),
                              iir_type=e.get("iir_type"), algorithm=e.get("algorithm"),
                              effect_mode=e.get("effect_mode"), rms_time=e.get("rms_time"),
                              config_index=cfg)
        elif op == "set_effect_dev":
            sf.set_effect_dev(name, mode,
                              int_params={int(k): v for k, v in e.get("int_params", {}).items()},
                              float_params={int(k): v for k, v in e.get("float_params", {}).items()},
                              config_index=cfg)
        elif op == "set_vbass":
            sf.set_vbass(name, mode, is_bypass=e.get("is_bypass"), ratio=e.get("ratio"),
                         boost=e.get("boost"), fc=e.get("fc"),
                         keep_low_freq=e.get("keep_low_freq"), config_index=cfg)
        elif op == "set_harmonic":
            sf.set_harmonic(name, mode, is_bypass=e.get("is_bypass"),
                            wet_highpass_freq=e.get("wet_highpass_freq"),
                            wet_lowpass_freq=e.get("wet_lowpass_freq"),
                            wet_gain=e.get("wet_gain"), dry_gain=e.get("dry_gain"),
                            exciter_type=e.get("exciter_type"), config_index=cfg)
        elif op == "set_stereo_widener":
            sf.set_stereo_widener(name, mode, is_bypass=e.get("is_bypass"),
                                  widener=e.get("widener"), intensity=e.get("intensity"),
                                  config_index=cfg)
        elif op == "set_mdrc_bypass":
            sf.set_mdrc_bypass(name, mode, e["value"], cfg)
        elif op == "set_drc_bypass":
            sf.set_drc_bypass(name, mode, e["value"], cfg)
        else:
            raise ValueError(f"unknown op {op!r}")
        log.append(f"{i}: {op} {name} mode={mode}")
    return log


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("info")
    p.add_argument("file")

    p = sub.add_parser("media")
    p.add_argument("file")

    p = sub.add_parser("show")
    p.add_argument("file")
    p.add_argument("node")
    p.add_argument("--mode", type=int, default=0)
    p.add_argument("--all-modes", action="store_true")

    p = sub.add_parser("patch")
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("patch_json")

    p = sub.add_parser("verify")
    p.add_argument("file")

    p = sub.add_parser("diff")
    p.add_argument("a")
    p.add_argument("b")

    args = ap.parse_args(argv)
    if args.cmd == "patch":
        raw = Path(args.src).read_bytes()
        sf = StreamFile(raw)
        patch = json.loads(Path(args.patch_json).read_text())
        log = apply_patch(sf, patch)
        res = sf.validate()
        spans = sf.diff_bytes(raw)
        Path(args.dst).write_bytes(sf.data)
        print("\n".join(log))
        print(f"wrote {args.dst}  sha256={res['sha256']}")
        print(f"changed spans: {len(spans)}, bytes: {sum(b-a for a,b in spans)}")
        for a, b in spans[:20]:
            print(f"  {a:#06x}..{b-1:#06x} ({b-a} B)")
        return 0

    raw = Path(args.file if hasattr(args, "file") else args.a).read_bytes()
    sf = StreamFile(raw)
    if args.cmd == "info":
        print_info(sf)
    elif args.cmd == "media":
        print_media(sf)
    elif args.cmd == "show":
        ds = [sf.find_form(args.node, m) for m in ([0, 1] if args.all_modes else [args.mode])]
        for d in ds:
            print(json.dumps(sf.summarize(d), indent=2, ensure_ascii=False))
    elif args.cmd == "verify":
        print(json.dumps(sf.validate(), indent=2))
    elif args.cmd == "diff":
        other = Path(args.b).read_bytes()
        spans = sf.diff_bytes(other)
        print(f"{len(spans)} changed spans, {sum(b-a for a,b in spans)} bytes")
        for a, b in spans[:100]:
            print(f"  {a:#06x}..{b-1:#06x} ({b-a} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
