# stream.bin format and stock artifacts

## Stock dump / unpacked files

- Stock 2 MB dump: `reference/dumps/xiaomi_sound_party_stock_dump1.bin`
  - SHA256: `bddb5ec7ee32ad30b94c87469b95e13e55a0280482d4eb66620234eec71f5550`
- Unpacked `stream.bin`: `reference/unpacked/files/stream.bin`
  - SHA256: `a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5`
  - Size: 19,689 bytes
  - Node file version: 4
  - Stored stream CRC: `0x753e` (section type 3 payload)
- Tone layout and customization: [custom-tones.md](custom-tones.md)
- [Media block offsets](media-dsp-chain.md#block-offsets)
- Full-image `stream.bin` patcher: `tools/build_stream_patch.py`
- Sector-level patch generator: `tools/build_sector_patch.py`
- One-command offline build path: `tools/build_tuning.py`
- Interactive tuning with [MISP Studio](../studio/README.md)

## stream.bin container

Top-level sections are 4-byte headers followed by a payload. Header format is:

```text
b0 = section type
b1 = flags | length bits 16-17
b2 = length bits 0-7
b3 = length bits 8-15
```

The current file has:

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

Runtime use confirmed from the JieLi library:

- Section 0 is parsed as an array of `pipeline_uuid` + `length` + `node_link[]` records.
- Section 2 is parsed by `jlstream_read_node_data()` to return the 16-byte node name.
- Section 3 is what `jlstream_read_stream_crc()` returns; it is not recomputed at runtime.
- Section 5 is what `jlstream_read_form_node_info_base()` scans to find a parameter block.
- Section 7 is the sink-to-source redirect map used by `skip_source_tag()`.

The node file header in section 5 is 16 bytes, followed by 124 32-byte `node_cfg_format` descriptors, then a 4-byte `ff ff ff ff` sentinel, then the parameter data. Descriptor offsets are relative to section-5 payload start (`0x10ca`).

`node_cfg_format` is:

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

Runtime block lookup ignores `type`; it matches `mode_index`, `JBHash16(name)`, and `config_index`. `type` is therefore only useful for the editor to know what struct to decode.

## Pipelines

Seven pipelines are present:

| Pipeline UUID | Name in metadata | Parameter groups |
|---:|---|---|
| `0x7674` | tone-normal | 0 = `标准` |
| `0x1408` | Media (Bluetooth music) | 0 = `标准`, 1 = `BASS` |
| `0xba11` | CVP (Bluetooth call) | 0 = `标准` |
| `0x9c2d` | mic_effect | 0 = `参数组1` |
| `0xdc8d` | PCAudio | 0 = `参数组1` |
| `0x49ec` | recorder | 0 = `参数组1` |
| `0x99aa` | LE_Audio | 0 = `标准` |

`mode_index` is not a global active mode; the app selects it per node at runtime. For Media, group 0 is `标准` and group 1 is `BASS`.

### Topology

Each section 0 pipeline has a 16-bit UUID, a 16-bit byte length and 8-byte links.
Each link stores source then destination, each encoded as a 16-bit node UUID,
8-bit instance number and 8-bit port. Media has 68 links across 32 nodes.

Live commands and the offline builder edit existing parameters only.
Rewiring would require compatible ports and application endpoints. Adding
instances would also require matching names, descriptors and blocks, plus
a rebuilt resource wrapper. Neither change has been tested. New DSP algorithms
require firmware code. See [flash layout and recovery](flash-and-validation.md#recovery-limits).

## CRC

The stored CRC in `stream.bin` is just the `u16` value in section 3: `0x753e`. `jlstream_read_stream_crc()` returns it directly. It is not recomputed from the file content at runtime.

For online tuning tools, this stored CRC is compared against the PC tool's graph CRC. For in-place edits, it can remain unchanged; the runtime path does not verify it against the actual file bytes.

## type-7 sparse EQ table

There is a descriptor of `type = 7` pointing to a 2706-byte table of 123 records of 22 bytes:

```text
3-byte node id
1 byte mode_index
1 byte config_index
1 byte unused
16-byte eq_seg_info
```

It contains sparse EQ values for many Media EQ nodes, including values such as `EQ75Media` mode 1 / band 6 = 4500 Hz +2.0 dB Q2.0. This is **not** the value used by the runtime EQ block.

Runtime form lookup cannot select it because the descriptor's `mode_index` is 255 and `node_name_uuid` is `0xffff`. Treat it as inert metadata unless a different mechanism is proven.

## Offline editing

From the repository root, use Python 3 to inspect or edit a local copy.
The CLI takes a patch with an `edits` array. Studio project JSON uses a different format.
See [example patches](../examples/) and [available setters](media-adjustable-nodes.md#31-offline-edit-streambin).

```sh
python3 tools/stream_tool.py media reference/unpacked/files/stream.bin
python3 tools/stream_tool.py show reference/unpacked/files/stream.bin EQ77Media --all-modes
python3 tools/stream_tool.py patch reference/unpacked/files/stream.bin edited.bin examples/eq77_low_cut.json
python3 tools/stream_tool.py verify edited.bin
python3 tools/stream_tool.py diff reference/unpacked/files/stream.bin edited.bin
```

In-place edits preserve file size, descriptor offsets and the stored graph CRC.
In a BASS-only test, changing EQ76 band 4 from +4.0 to +4.5 dB changed one byte
at `0x2880` in the stream. The rebuilt international image changed one byte
in sector `0x11b000` and nine resource header bytes in sector `0x119000`.
For a hardware build, [use your own verified backup](flash-and-validation.md#build-a-tuning-patch).
