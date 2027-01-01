# stream.bin Format and Stock Artifacts

## Stock Files

- Stock 2 MB dump: `reference/dumps/xiaomi_sound_party_stock_dump1.bin` — SHA-256 `bddb5ec7ee32ad30b94c87469b95e13e55a0280482d4eb66620234eec71f5550`
- Unpacked `stream.bin`: `reference/unpacked/files/stream.bin` — SHA-256 `a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5`, 19,689 bytes, node file version 4, stored stream CRC `0x753e`
- Related: [custom tones](custom-tones.md), [Media block offsets](media-dsp-chain.md#block-offsets), [MISP Studio](../studio/README.md)
- Tools: `tools/build_stream_patch.py` (full-image patch), `tools/build_sector_patch.py` (sector patch), `tools/build_tuning.py` (one-command build)

## Container

Sections are 4-byte headers followed by a payload:

```text
b0 = section type
b1 = flags | length bits 16-17
b2 = length bits 0-7
b3 = length bits 8-15
```

| Type | Offset | Payload start | Length | Meaning |
|---:|---:|---:|---:|---|
| 0 | `0x0000` | `0x0004` | 2260 | pipeline link data |
| 2 | `0x08d8` | `0x08dc` | 1932 | 92 node-name records |
| 3 | `0x1068` | `0x106c` | 2 | stored stream CRC (`u16` = `0x753e`) |
| 4 | `0x106e` | `0x1072` | 84 | node-level online/config metadata |
| 5 | `0x10c6` | `0x10ca` | 14311 | descriptor table + parameter blocks |
| 6 | `0x48b1` | `0x48b5` | 54 | metadata strings |
| 7 | `0x48eb` | `0x48ef` | 8 | pipeline redirect map |
| 8 | `0x48f7` | `0x48fb` | 35 | pipeline-level metadata |
| 10 | `0x491e` | `0x4922` | 967 | additional metadata / visual-tool data |

Runtime use: section 0 is an array of `pipeline_uuid` + `length` + `node_link[]`; section 2 returns the 16-byte node name (`jlstream_read_node_data()`); section 3 is the stored CRC returned by `jlstream_read_stream_crc()`; section 5 is scanned by `jlstream_read_form_node_info_base()` for parameter blocks; section 7 is the sink-to-source redirect map (`skip_source_tag()`).

Section 5 starts with a 16-byte node file header, 124 32-byte `node_cfg_format` descriptors, a 4-byte `ff ff ff ff` sentinel, then parameter data. Descriptor offsets are relative to section-5 payload start (`0x10ca`):

```c
u8  type;
u16 uuid;
u8  subid;
u8  mode_index;
u16 node_name_uuid;
u16 config_name_uuid;
u8  config_index;
u32 offset;
u16 size;
char reserved[16];
```

Runtime lookup ignores `type`; it matches `mode_index`, `JBHash16(name)` and `config_index`. `type` only tells the editor which struct to decode.

## Pipelines

| Pipeline UUID | Name | Parameter groups |
|---:|---|---|
| `0x7674` | tone-normal | 0 = Standard |
| `0x1408` | Media (Bluetooth music) | 0 = Standard, 1 = BASS |
| `0xba11` | CVP (Bluetooth call) | 0 = Standard |
| `0x9c2d` | mic_effect | 0 = Parameter group 1 |
| `0xdc8d` | PCAudio | 0 = Parameter group 1 |
| `0x49ec` | recorder | 0 = Parameter group 1 |
| `0x99aa` | LE_Audio | 0 = Standard |

`mode_index` is selected per node at runtime, not a global mode. For Media, group 0 is Standard and group 1 is BASS.

Each section-0 pipeline has a 16-bit UUID, 16-bit byte length and 8-byte links (source then destination, each 16-bit node UUID + 8-bit instance + 8-bit port). Media has 68 links across 32 nodes.

Live commands and the offline builder edit existing parameters only. Rewiring would require compatible ports and endpoints; adding instances would require matching names, descriptors and blocks plus a rebuilt resource wrapper. Neither is tested. New DSP algorithms require firmware code. See [flash layout and recovery](flash-and-validation.md#recovery-limits).

## CRC

The stored CRC is the `u16` in section 3 (`0x753e`); `jlstream_read_stream_crc()` returns it directly and does not recompute it from file content. Online tuning tools compare it with the PC tool's graph CRC. In-place edits can leave it unchanged.

## Type-7 Sparse EQ Table

A `type = 7` descriptor points to a 2706-byte table of 123 records of 22 bytes:

```text
3-byte node id
1 byte mode_index
1 byte config_index
1 byte unused
16-byte eq_seg_info
```

It holds sparse EQ values for many Media EQ nodes (for example `EQ75Media` mode 1 / band 6 = 4500 Hz +2.0 dB Q2.0), but it is **not** used by the runtime EQ block. Lookup cannot select it (`mode_index` 255 and `node_name_uuid` `0xffff`); treat it as inert metadata unless another mechanism is proven.

## Offline Editing

Use Python 3 from the repository root to inspect or edit a local copy. The CLI takes a patch with an `edits` array; Studio project JSON uses a different format. See [available setters](media-adjustable-nodes.md#31-offline-edit-streambin).

```sh
python3 tools/stream_tool.py media reference/unpacked/files/stream.bin
python3 tools/stream_tool.py show reference/unpacked/files/stream.bin EQ77Media --all-modes
python3 tools/stream_tool.py patch reference/unpacked/files/stream.bin edited.bin patch.json
python3 tools/stream_tool.py verify edited.bin
python3 tools/stream_tool.py diff reference/unpacked/files/stream.bin edited.bin
```

In-place edits preserve file size, descriptor offsets and the stored graph CRC. For a hardware build, [use your own verified backup](flash-and-validation.md#build-a-tuning-patch).
