#!/usr/bin/env python3
"""Structural layout detection for Xiaomi Sound Party 2 MiB firmware images.

No region-specific offsets or stream sizes are hardcoded.  Detection follows
the same JLFS chain the firmware uses:

1. Top-level encrypted entries include ``app_dir_head`` and
   ``isd_config.ini`` (which carries the chip key).
2. Decrypting from ``app_dir_head`` offset with that chip key starts the app
   area.  Its first entry is ``app_area_head``; the resource area begins
   immediately after that entry.
3. Resource entries are contiguous outer JLFS entries terminated by a nonzero
   ``index`` field; the last entry is ``stream.bin``.

The resulting layout gives the exact resource bounds and the exact
``stream.bin`` outer-entry bounds.  The validated write scope is the parsed
resource area itself for every image, so international and China backups
share one code path and never touch unparsed bytes after the resource chain.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct
import sys

_TOOLS_DIR = Path(__file__).resolve().parent
for _path in (
    str(_TOOLS_DIR),
    str(_TOOLS_DIR / "_vendored"),
    str(_TOOLS_DIR.parent / "jl-misctools" / "firmware"),
):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from jltech.chipkeybin import chipkeybin_decode  # noqa: E402
from jltech.cipher import jl_enc_cipher, jl_sfc_cipher  # noqa: E402
from jltech.crc import jl_crc16  # noqa: E402

IMAGE_SIZE = 0x200000
SECTOR_SIZE = 4096
SFC_BLOCK_SIZE = 32
TOP_HEADER_KEY = 0xFFFF
TOP_HEADER_SIZE = 32
ENTRY_HEADER_SIZE = 32
RESOURCE_NAMES = ("tone_en", "cfg_tool.bin", "p11_code.bin", "stream.bin")


@dataclass(frozen=True)
class FirmwareLayout:
    app_base: int
    chipkey: int
    resource_start: int
    resource_end: int
    stream_entry_start: int
    stream_entry_end: int
    stream_size: int

    @property
    def name(self) -> str:
        return "jlfs-resource"

    @property
    def cipher_start(self) -> int:
        return self.resource_start - (self.resource_start - self.app_base) % SFC_BLOCK_SIZE

    @property
    def resource_length(self) -> int:
        return self.resource_end - self.resource_start

    @property
    def change_start(self) -> int:
        return self.resource_start

    @property
    def change_end(self) -> int:
        return self.resource_end

    @property
    def change_scope_description(self) -> str:
        return f"{self.change_start:#x}..{self.change_end:#x} (exclusive)"


@dataclass(frozen=True)
class ImageLayoutInfo:
    layout: FirmwareLayout
    entries: tuple[dict, ...]
    stream: bytes

    @property
    def stream_entry(self) -> dict:
        return self.entries[-1]


def _entry_header(buffer: bytearray, pos: int) -> tuple[int, int, int, int, int, int, str]:
    if pos < 0 or pos + ENTRY_HEADER_SIZE > len(buffer):
        raise ValueError(f"truncated JLFS entry header at {pos:#x}")
    hcrc, hdr = struct.unpack_from("<H30s", buffer, pos)
    if jl_crc16(hdr) != hcrc:
        raise ValueError(f"outer header crc mismatch at {pos:#x}")
    edcrc, eoff, esize, eflags, eresvd, eindex, ename = struct.unpack("<HIIBBH16s", hdr)
    name = ename.split(b"\0", 1)[0].decode("ascii", "replace")
    return edcrc, eoff, esize, eflags, eresvd, eindex, name


def _parse_top_entries(image: bytes) -> list[dict]:
    buffer = bytearray(image)
    entries = []
    pos = TOP_HEADER_SIZE
    while True:
        if pos + TOP_HEADER_SIZE > len(buffer):
            raise ValueError(f"truncated top-level entry at {pos:#x}")
        jl_enc_cipher(buffer, pos, TOP_HEADER_SIZE, TOP_HEADER_KEY)
        edcrc, eoff, esize, eflags, eresvd, eindex, name = _entry_header(buffer, pos)
        data = b""
        if eoff + esize <= len(image) and esize <= 0x1000:
            data = bytes(image[eoff:eoff + esize])
        entries.append({
            "pos": pos,
            "name": name,
            "offset": eoff,
            "size": esize,
            "flags": eflags,
            "resvd": eresvd,
            "index": eindex,
            "data": data,
        })
        pos += TOP_HEADER_SIZE
        if eindex != 0:
            break
    return entries


def _chipkey_from_isd_config(data: bytes) -> int:
    if len(data) < 34:
        raise ValueError("isd_config.ini entry is too short to contain the chip key")
    ckdata, ckcrc = struct.unpack_from("<32sH", data, 0)
    if jl_crc16(ckdata) != ckcrc:
        raise ValueError("isd_config.ini chip key CRC mismatch")
    return chipkeybin_decode(ckdata)


def _parse_outer_resource_entries(buffer: bytearray, start: int) -> tuple[list[dict], int]:
    entries = []
    pos = start
    while True:
        edcrc, eoff, esize, eflags, eresvd, eindex, name = _entry_header(buffer, pos)
        if eoff != ENTRY_HEADER_SIZE:
            raise ValueError(f"unexpected outer offset {eoff:#x} for {name}")
        if not ENTRY_HEADER_SIZE <= esize <= len(buffer) - pos:
            raise ValueError(f"outer entry size out of range for {name}: {esize:#x}")
        data_end = pos + esize
        data = bytes(buffer[pos + ENTRY_HEADER_SIZE:data_end])
        if jl_crc16(data) != edcrc:
            raise ValueError(f"outer data crc mismatch for {name}")
        entries.append({
            "pos": pos,
            "name": name,
            "flags": eflags,
            "resvd": eresvd,
            "index": eindex,
            "data": data,
            "raw": bytes(buffer[pos:data_end]),
            "crc": edcrc,
            "size": esize,
        })
        pos = data_end
        if eindex != 0:
            break
    return entries, pos


def detect_image_layout(image: bytes) -> ImageLayoutInfo:
    if len(image) != IMAGE_SIZE:
        raise ValueError(f"firmware dump size {len(image)} != {IMAGE_SIZE}")
    top_entries = _parse_top_entries(image)
    by_name = {entry["name"]: entry for entry in top_entries}
    if "app_dir_head" not in by_name:
        raise ValueError("top-level app_dir_head entry not found")
    if "isd_config.ini" not in by_name:
        raise ValueError("top-level isd_config.ini entry not found")
    app_base = by_name["app_dir_head"]["offset"]
    chipkey = _chipkey_from_isd_config(by_name["isd_config.ini"]["data"])

    scratch = bytearray(image)
    jl_sfc_cipher(scratch, app_base, len(scratch) - app_base, app_base, chipkey)

    edcrc, eoff, esize, eflags, eresvd, eindex, name = _entry_header(scratch, app_base)
    if name != "app_area_head":
        raise ValueError(f"unexpected first app-area entry {name!r}")
    if eflags != 0x83 or eindex != 0:
        raise ValueError("invalid app_area_head entry fields")
    resource_start = app_base + esize

    entries, resource_end = _parse_outer_resource_entries(scratch, resource_start)
    names = tuple(entry["name"] for entry in entries)
    if names != RESOURCE_NAMES:
        raise ValueError(f"unexpected stock resource entries: {list(names)}")
    stream_entry = entries[-1]
    if not stream_entry["index"]:
        raise ValueError("resource entry chain did not terminate at stream.bin")
    stream = bytes(stream_entry["data"])
    layout = FirmwareLayout(
        app_base=app_base,
        chipkey=chipkey,
        resource_start=resource_start,
        resource_end=resource_end,
        stream_entry_start=stream_entry["pos"],
        stream_entry_end=resource_end,
        stream_size=len(stream),
    )
    return ImageLayoutInfo(layout=layout, entries=tuple(entries), stream=stream)


def crypt_resource_area(buffer: bytearray, layout: FirmwareLayout) -> None:
    """Apply the JieLi SFC XOR cipher to a layout's resource area in place."""
    start = layout.cipher_start
    jl_sfc_cipher(
        buffer,
        start,
        layout.resource_end - start,
        layout.app_base,
        layout.chipkey,
    )


def parse_image_layout(image: bytes, layout: FirmwareLayout | None = None) -> ImageLayoutInfo:
    info = detect_image_layout(image)
    if layout is not None and info.layout != layout:
        raise ValueError("firmware layout differs from expected layout")
    return info


def validate_change_scope(
    baseline: bytes,
    target: bytes,
    baseline_info: ImageLayoutInfo | None = None,
) -> tuple[ImageLayoutInfo, ImageLayoutInfo]:
    """Validate both images and ensure target changes stay inside stream.bin."""
    if len(baseline) != IMAGE_SIZE or len(target) != IMAGE_SIZE:
        raise ValueError("baseline and target images must each be exactly 2 MiB")
    baseline_info = baseline_info or detect_image_layout(baseline)
    target_info = detect_image_layout(target)
    if target_info.layout != baseline_info.layout:
        raise ValueError("baseline and target image structural layouts differ")
    layout = baseline_info.layout
    if (
        baseline[:layout.change_start] != target[:layout.change_start]
        or baseline[layout.change_end:] != target[layout.change_end:]
    ):
        outside = [
            i
            for i, (left, right) in enumerate(zip(baseline, target))
            if left != right and not (layout.change_start <= i < layout.change_end)
        ]
        raise ValueError(
            f"changes outside the supported resource range "
            f"{layout.change_scope_description}: "
            f"{len(outside)} byte(s), first at {min(outside):#x}, last at {max(outside):#x}"
        )
    return baseline_info, target_info
