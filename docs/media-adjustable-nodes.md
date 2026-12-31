# Media adjustable nodes and how to adjust them

Per-node parameter layouts and adjustment recipes for the Media pipeline
(`0x1408`) of the Xiaomi Sound Party (MDZ-39-DB, JL7016C6 / JL701N).

This document is the bridge between the three existing references:

- [media-dsp-chain.md](media-dsp-chain.md) - decoded signal chain and stock
  parameter values.
- [media-nodes.md](media-nodes.md) - machine-readable table of every decoded
  block.
- [live-tuning.md](live-tuning.md) - USB CDC framing and the recorded hardware
  sessions.

Everything below was derived from the stock `stream.bin`
(SHA256 `a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5`),
the JieLi SDK reference subset under `reference/jl701n_soundbox_ref/`, and the hardware
results already recorded in `live-tuning.md`. No new hardware tests were run
for this document; "verified" means verified in that earlier session.

## 1. The central finding: one struct per node UUID

For the generic effect nodes, the parameter block stored in `stream.bin` **is
the struct** the runtime node receives. The SDK path is always the same:

```c
struct xxx_param_tool_set cfg = {0};
jlstream_read_form_data(mode_index, node_name, cfg_index, &cfg); // reads the stream.bin block
jlstream_set_node_param(NODE_UUID_XXX, node_name, &cfg, sizeof(cfg)); // sends the same bytes
```

`jlstream_read_form_data()` reads exactly the block described by the
descriptor, and the live host path (`effects_adj.c`) forwards the bytes after
the 16-byte node name straight to `jlstream_set_node_param()`. So an offline
edit and a live edit use **identical bytes** - only the transport differs.

Evidence from this firmware:

- `VBassMedia`'s block is 48 bytes = 12 `int`s, and the verified live VBass
  frame carries exactly those 12 `int`s.
- `Vol_BtmMusic`'s block is 80 bytes = `sizeof(struct volume_cfg)` (16) +
  16 `float`s, matching `volume_node.h` with `VOL_TAB_CUSTOM_EN`.
- Every instance of the same UUID uses the same struct family:

| UUID | Node instances in this `stream.bin` | Block sizes |
|---|---|---|
| `0x737b` | `Eq0Media`, `EQ74Media`, `EQ75Media`, `EQ76Media`, `EQ77Media`, `EQ80Media`, plus non-Media `EQ6`, `EQ17`, `EQ70`, `EQ73`, `EQ78`, `EQ79`, `EQ81`, `EQ82`, `EscoDlEq`, `EscoUlEq` | always 200 |
| `0xa904` | `Gain2`, `Gain3Media`, `Gain4Media` | always 12 |
| `0xb0d5` | `VBassMedia` | 48 |
| `0x1b2a` | `HarmonicMedia` | 24 |
| `0x88e5` | `StereoWide88E51` | 12 |
| `0xb7c4` | `NoiseGate1`, `NoiseGateMedia` | always 20 |
| `0x4731` | `DynamicEQMedia`, `DynamicMedia`, `DynamicEQP47311` | always 216 |
| `0xa4e1` | `EffectDev1Media`, `EffectDev2Media` | always 64 |
| `0x74cb` | `MDRC1Media`, `MDRC2Media`, `MDRC3`, `MDRC4` | 388 / 396 / 404 (variable band records) |
| `0x74e3` | `Vol_BtmMusic`, `Vol_LE_Audio`, `Vol_BtcCall`, `Vol_PcspkMusic`, `Vol_SysTone`, `Vol_SysRing`, `Vol_SysKTone`, `Vol_WMic0`, `Vol_WMic1` | 16 / 76 / 80 (variable table) |
| `0xa248` | `EnergyDete` | 14 |

Consequence: once a UUID's struct is understood, the same recipe works for
every instance of it, in every pipeline.

Three nodes do not follow the plain "send the block back" rule:

| Node | Why |
|---|---|
| EQ (`0x737b`) | Live path takes a command envelope (`eq_adj`), not the 200-byte `eq_tool` block |
| MDRC (`0x74cb`) | Payload starts with an extra `u32 private_type` selector |
| Volume (`0x74e3`) | "Form" node with a read command and a manual-adjust flag; `cur_vol` is special |

## 2. Media node inventory

From pipeline `0x1408` (mode 0 = Standard, mode 1 = BASS). "Shared" means both
modes point at the same physical block. "Online" means the node UUID is
advertised by `EFF_ONLINE_CMD 0x507` on this firmware.

| Node | UUID | Desc type | Size | Shared | Online | Kind |
|---|---|---:|---:|---|---|---|
| `Vol_BtmMusic` | `0x74e3` | 3 | 80 | yes | yes | volume table |
| `MIXER7` | `0xe62a` | 3 | 16 | yes | no | mixer |
| `NoiseGateMedia` | `0xb7c4` | 3 | 20 | yes | yes | noise gate |
| `HarmonicMedia` | `0x1b2a` | 3 | 24 | yes | yes | harmonic exciter |
| `StereoWide88E51` | `0x88e5` | 3 | 12 | yes | yes | stereo widener |
| `Eq0Media`, `EQ74Media`, `EQ75Media`, `EQ76Media`, `EQ77Media`, `EQ80Media` | `0x737b` | 1 | 200 | mixed | yes | EQ |
| `Gain3Media`, `Gain4Media` | `0xa904` | 3 | 12 | yes | yes | gain |
| `DynamicEQMedia`, `DynamicMedia` | `0x4731` | 3 | 216 | dynEQ yes, Dynamic no | yes | dynamic EQ |
| `MDRC1Media`, `MDRC2Media` | `0x74cb` | 9 | 388 | yes | yes | multi-band DRC |
| `ChannelMeBF8E10`, `ChannelMeBF8E11` | `0xbf8e` | 3 | 4 | yes (one block) | no | channel merge |
| `EffectDev1Media`, `EffectDev2Media` | `0xa4e1` | 3 | 64 | no (per mode) | yes | vendor effect |
| `VBassMedia` | `0xb0d5` | 3 | 48 | yes | yes | virtual bass |
| `EnergyDete` | `0xa248` | 3 | 14 | yes | yes | energy detector |
| `IIS0_TX1` | `0x69a5` | 3 | 9 | yes | no | IIS TX config |
| `A2DP_RX7` | `0xf975` | 3 | 1 | yes | no | A2DP RX config |
| `config4235818` | `0xa576` | 3 | 2 | yes | no | mixer config |

`EQ75Media`, `EQ76Media`, `EQ80Media`, `DynamicMedia`, `EffectDev1Media` and
`EffectDev2Media` have separate blocks per mode; all others in this list are
shared.

## 3. Adjustment paths

### 3.1 Offline: edit `stream.bin`

The parameter blocks live in section 5. Descriptors are matched at runtime by
`mode_index`, `JBHash16(node_name)` and `config_index`; the descriptor `type`
is ignored for the lookup. Several descriptors may point at the same physical
block (shared configs), so one byte edit can affect multiple modes or nodes.

Physical aliasing is wider than the mode sharing in section 2. Blocks owned by
Media nodes are also referenced by nodes in other pipelines:

| Block | Referenced by |
|---|---|
| `Eq0Media` 200 B @`0x2446` | `EQ6`, `EQ17` |
| `NoiseGateMedia` 20 B @`0x33e1` | `NoiseGate1` |
| `ChannelMeBF8E10/11` 4 B @`0x33f5` | `config580591` |
| `A2DP_RX7` 1 B @`0x33f9` | `ChannelExpand21`, `ChannelExpand42` |
| `MIXER7` 16 B @`0x2f7f` | `MIXER1`, `MIXER8`, `MIXER16`, `MIXER20` |
| `IIS0_TX1` 9 B @`0x2f46` | `IIS0_TX2`, `IIS0_TX3`, `IIS0_TX6` |
| `config4235818` 2 B @`0x2f71` | `config4235819`, `config423586` |
| `Vol_WMic0` / `Vol_WMic1` 16 B @`0x34ce` | each other |
| `Vol_SysTone` / `Vol_SysRing` 16 B @`0x2f4f` | each other |

Rules used by `tools/stream_tool.py` and the MISP worker:

- Edit in place only: never change block size, descriptor offsets or file
  length.
- Keep reserved bytes identical to stock unless their meaning is known.
- After editing, re-parse the whole file and check that every decodable block
  still parses (`stream_tool.py verify`).

Existing offline setters in `tools/stream_tool.py`: `set_eq_global`,
`set_eq_band`, `set_gain`, `set_int_bypass`, `set_dyneq_header`,
`set_dyneq_band`, `set_effect_dev`, `set_vbass`, `set_harmonic`,
`set_stereo_widener`, `set_mdrc_bypass`, `set_drc_bypass`.

### 3.2 Live: `EFF_ADJ_CMD` over USB CDC

Outer framing (details in [live-tuning.md](live-tuning.md)):

```text
5A AA A5 | CRC16 LE | L u16 LE | T | SQ | payload
CRC16 = CCITT (poly 0x1021, init 0), over L..payload end
L     = 2 + len(payload)
T     = 0x21, SQ = sequence byte
```

The `EFF_ADJ_CMD` payload is:

```text
cmd     u32 = 0x500
uuid    u16            node UUID (from the stream.bin descriptor)
reserve u16            bit0 = EFF_NODE_MERGE_UPDATE, bit1 = EFF_MANUAL_ADJ_NODE
name    char[16]       protocol name from section 2, NUL padded (max 15 chars)
data    ...            parameter struct (block bytes), or a node-specific envelope
```

Minimal builder:

```python
import struct

def eff_adj(uuid, name, data, reserve=0):
    return struct.pack("<IHH16s", 0x500, uuid, reserve, name.encode().ljust(16, b"\0")) + data

def eff_merge(records):  # records: list of uuid+reserve+name+data
    body = b"".join(struct.pack("<H", len(r)) + r for r in records)
    return struct.pack("<IHH", 0x500, 0, 1) + body

def frame(effects_payload, sq=1):
    body = struct.pack("<H", 2 + len(effects_payload)) + bytes([0x21, sq]) + effects_payload
    crc = crc16_ccitt(body)  # poly 0x1021, init 0
    return b"\x5a\xaa\xa5" + struct.pack("<H", crc) + body
```

Other effects commands used in this project:

| Command | Value | Purpose |
|---|---:|---|
| `EFF_ADJ_CMD` | `0x500` | set node parameters |
| `EFF_FORM_CMD` | `0x506` | read current value of a form node (volume verified) |
| `EFF_ONLINE_CMD` | `0x507` | query the supported UUID list (reply: `u16` array) |
| `EFF_MODE_CMD` | `0x502` | notify the device of the selected UI mode. [USB test](live-tuning.md#usb-mode-notification) |
| `EFF_CRC_CMD` | - | compare the tool's stream CRC with the running firmware |

`EFF_CRC_CMD` payload is `{cmd u32, id u16, crc u16}`; the `crc` is the stored
`u16` from `stream.bin` section 3. The reply is `OK` or `ER_FLOW_CRC`.

#### UUID discovery

`EFF_ONLINE_CMD 0x507` returns the UUIDs with an online-adjust registration.
On the stock speaker:

```text
0xdbf5, 0xa4e1, 0x74e3, 0xd06d, 0x88e5, 0xb0d5, 0xa248, 0xda15,
0x737b, 0x4250, 0x4731, 0x1b2a, 0x74cb, 0xa904, 0x2a10, 0xfb00,
0xb7c4, 0xe955
```

Joining that list with the descriptor table of this `stream.bin`:

| UUID | Node / effect | In Media? |
|---|---|---|
| `0x737b` | EQ | yes (6 nodes) |
| `0xa904` | Gain | yes (2) |
| `0xb0d5` | Virtual bass | yes (1) |
| `0x1b2a` | Harmonic exciter | yes (1) |
| `0x88e5` | Stereo widener | yes (1) |
| `0xb7c4` | Noise gate | yes (1) |
| `0x4731` | Dynamic EQ | yes (2) |
| `0x74cb` | MDRC | yes (2) |
| `0xa4e1` | EffectDev (vendor effect) | yes (2) |
| `0x74e3` | Volume | yes (1) |
| `0xa248` | Energy detector | yes (1) |
| `0x4250` | DRC advance | no (`CVP`) |
| `0xdbf5` | Mic DNS | no |
| `0xd06d` | ADC | no |
| `0xda15` | Channel expander | no |
| `0x2a10` | registered, no node in this stream | - |
| `0xfb00` | registered, no node in this stream | - |
| `0xe955` | registered, no node in this stream | - |

The list is a UUID list, not a node list: every node instance with a matching
UUID is addressed by `uuid + name` in the `EFF_ADJ_CMD` frame.

#### Merge batching

With `reserve = 1`, one frame carries many records (layout in
[live-tuning.md](live-tuning.md#merge-update-eff_node_merge_update)). Each inner
record is `u16 len` + `uuid u16` + `reserve u16` + `name[16]` + `data`.
Hardware-tested with up to 96 EQ records (4049 bytes). Practical chunk: 60
records per frame. The merge path always replies `OK` even when one record is
invalid, so records must be validated on the host.

#### Lifetime and limits

- Live updates are RAM-only: a mode switch (Standard <-> BASS) or reboot
  reloads the blocks from flash.
- There is no generic readback. Only form nodes with an explicit get handler
  answer `EFF_FORM_CMD` (volume verified; EQ returned `ER`). Keep a shadow copy
  of what was sent.
- Reported `max_buffer_size` is 4118 bytes.
- One node per `EFF_ADJ_CMD` frame, unless using merge.

## 4. Node reference

### 4.1 Gain - `Gain3Media`, `Gain4Media` (`0xa904`)

12-byte struct, mode-shared, fully understood and hardware-verified.

| Off | Type | Field | Stock `Gain3` / `Gain4` | Range |
|---:|---|---|---:|---|
| 0 | `i32` | `is_bypass` | 0 / 0 | 0..1 [tool: switch] |
| 4 | `i32` | `reverse_phase` | 0 / 0 | 0..1 [tool: switch] |
| 8 | `f32` | `gain_db` | -11.0 / -15.0 | -90..24 dB [tool] |

How to adjust live: one `EFF_ADJ_CMD` with `uuid = 0xa904`,
`name = "Gain3Media"` (or `Gain4Media`) and the 12 struct bytes.
No subcommands. The whole struct is replaced on every send, so read the
current block and change only the target field.

Verified: `Gain4Media` -15 dB -> -30 dB was clearly audible (bass branch
quieter). Prefer `is_bypass` or moderate gain changes; large positive gain can
clip.

### 4.2 Virtual bass - `VBassMedia` (`0xb0d5`)

48 bytes = 12 `i32`. First five are the tool parameters, the rest are reserved
internal values.

| Off | Type | Field | Stock | Range |
|---:|---|---|---:|---|
| 0 | `i32` | `is_bypass` | 1 | 0..1 |
| 4 | `i32` | `ratio` | 35 | 0..100 [tool] |
| 8 | `i32` | `boost` | 0 | -12..12 dB [tool] |
| 12 | `i32` | `fc` | 50 | 20..300 Hz [tool] |
| 16 | `i32` | `keep_low_freq` | 1 | 0..1 |
| 20..47 | | reserved (7 `i32`) | all 30 | keep stock |

How to adjust live: `EFF_ADJ_CMD`, `uuid = 0xb0d5`, `name = "VBassMedia"`,
48 bytes. The verified frame sends the five fields followed by the seven stock
reserved ints (all `30`). Do not invent reserved values; changing them is
untested.

Verified: bypass 1 -> 0 with stock numbers was audible ("more bass").

### 4.3 Harmonic exciter - `HarmonicMedia` (`0x1b2a`)

24 bytes = 6 `u32`.

| Off | Type | Field | Stock | Notes |
|---:|---|---|---:|---|
| 0 | `i32` | `is_bypass` | 1 | 0..1 |
| 4 | `u32` | `wet_highpass_freq` | 100 | Hz, keep < wet lowpass |
| 8 | `u32` | `wet_lowpass_freq` | 20000 | Hz |
| 12 | `u32` | `wet_gain` | 50 | exciter path gain |
| 16 | `u32` | `dry_gain` | 100 | dry path gain |
| 20 | `u32` | `exciter_type` | 0 | algorithm selector |

How to adjust live: `EFF_ADJ_CMD`, `uuid = 0x1b2a`,
`name = "HarmonicMedia"`, 24 bytes. No subcommands. No documented ranges;
change one field at a time starting from stock.

Verified: bypass 0 with `wet_gain = 200` was much louder and audibly
harmonic. Stock is bypassed, so enabling it changes the sound a lot.

### 4.4 Stereo widener - `StereoWide88E51` (`0x88e5`)

12 bytes = 3 `i32`.

| Off | Type | Field | Stock | Notes |
|---:|---|---|---:|---|
| 0 | `i32` | `is_bypass` | 1 | 0..1 |
| 4 | `i32` | `widener` | 2 | algorithm/type selector |
| 8 | `i32` | `intensity` | 50 | effect amount |

How to adjust live: `EFF_ADJ_CMD`, `uuid = 0x88e5`,
`name = "StereoWide88E51"`, 12 bytes.

Verified: bypass 0 -> with stock params produced a phase-like effect on a
single speaker.

### 4.5 Noise gate - `NoiseGateMedia` (`0xb7c4`)

20 bytes.

| Off | Type | Field | Stock | Notes |
|---:|---|---|---:|---|
| 0 | `i32` | `is_bypass` | 1 | 0..1 |
| 4 | `i32` | `attack_ms` | 300 | ms |
| 8 | `i32` | `release_ms` | 5 | ms |
| 12 | `f32` | `threshold_db` | -90.3 | dB |
| 16 | `f32` | `low_threshold_gain_db` | 0.0 | dB |

How to adjust live: `EFF_ADJ_CMD`, `uuid = 0xb7c4`,
`name = "NoiseGateMedia"`, 20 bytes. Advertised online, but not yet tested on
hardware. A gate with a high threshold cuts quiet music, so raise it slowly
and keep a shadow copy to restore.

The same struct is used by `NoiseGate1` in another pipeline.

### 4.6 Dynamic EQ - `DynamicEQMedia`, `DynamicMedia` (`0x4731`)

216 bytes = 8-byte header + 4 band records of 52 bytes.

Header:

| Off | Type | Field |
|---:|---|---|
| 0 | `i32` | `is_bypass` |
| 4 | `i32` | `n_section` (active band count, 1..4) |

Band record `i` at `8 + i * 52`:

| Off | Type | Field | Notes |
|---:|---|---|---|
| 0 | `i32` | `bypass` | per-band switch |
| 4 | `i32` | `fc` | center Hz (10..24000) |
| 8 | `f32` | `q` | 0.01..100 |
| 12 | `f32` | `gain` | dB |
| 16 | `u16` | `attack_ms` | ms |
| 18 | `u16` | `release_ms` | ms |
| 20 | `f32` | `threshold` | dB |
| 24 | `f32` | `range2` | dB |
| 28 | `u32` | packed: `type:8 / old_rms_time:8 / algorithm:8 / effect_mode:8` |
| 32 | `f32` | `rms_time` | seconds (stock 0.05 = 50 ms) |
| 36..51 | | reserved (16 bytes, stock zero) |

Stock:

| Node | Header | Band 0 | Band 1 |
|---|---|---|---|
| `DynamicEQMedia` | bypass 0, n=2 | 7000 Hz, Q 0.7, +2 dB, A10/R300, thr -50, rng -10, type 3 | 4700 Hz, Q 2.8, +3.5 dB, A10/R300, thr -50, rng -10, type 2 |
| `DynamicMedia` m0 | bypass 0, n=1 | 80 Hz, Q 3.0, +4 dB, A30/R300, thr -50, rng -10, type 2 | unused |
| `DynamicMedia` m1 | bypass 0, n=1 | 80 Hz, Q 2.0, +5 dB, A30/R300, thr -50, rng -10, type 2 | unused |

Bands at index >= `n_section` still contain a default flat record
(1000 Hz, gain 0, threshold -10, rms 0.02). They are inactive while
`n_section` is smaller, but keep them intact when sending a full block.

How to adjust live: `EFF_ADJ_CMD`, `uuid = 0x4731`, node name, full 216-byte
block. No subcommands - edit a copy of the current block and send it back.
Increase `n_section` only after filling the new band.

Verified: `DynamicMedia` band 0 gain +5 -> -20 dB was audible (less bass).

### 4.7 EQ - six Media EQ nodes (`0x737b`)

200-byte `eq_tool` block:

```text
f32 global_gain
u8  is_bypass (1 on stock Eq0Media, 0 on the other five Media EQs)
u8  seg_num = 12
u16 reserved = 0
12 x eq_seg_info:
    u16 index
    u16 iir_type
    u32 freq
    f32 gain
    f32 q
```

`iir_type` meanings are in [media-dsp-chain.md](media-dsp-chain.md#runtime-eq-blocks).

How to adjust live: **do not send the 200-byte block**. The EQ live protocol
wraps subcommands in `struct eq_adj`:

```text
type      u32
param     union (4 bytes for scalar commands, 16 bytes for one band, N*16 for the segment-array command)
fade_parm optional { u32 fade_time_ms, f32 fade_step }
```

| Command | `type` | Payload after `type` |
|---|---:|---|
| `EQ_IS_BYPASS_CMD` | `0x2` | `i32 is_bypass` |
| `EQ_SEG_NUM_CMD` | `0x3` | `i32 seg_num` |
| `EQ_SEG_CMD` | `0x7` | one `eq_seg_info` (16 B) |
| `EQ_GLOBAL_GAIN_CMD` | `0x8` | `f32 global_gain` |
| `EQ_SPECIAL_CMD` | `0x9` | `i32 is_bypass, f32 global_gain, i32 seg_num` |
| `EQ_SPECIAL_SEG_CMD` | `0xA` | N x `eq_seg_info` (16 B each, `index` selects the slot) |
| `EQ_TAB_CMD` | `0xB` | full coefficient table (not tested) |

`fade_parm` is optional smoothing used by the firmware on gain / segment
changes; the verified single-band frames omitted it.

Notes:

- `index` inside `eq_seg_info` must be the target band slot (0..11).
- The initial online cache holds ten records. The [tail audit](eq-tail-analysis.md)
  covers the high-order filters at zero-based indices 10 and 11. Their live
  update and readback on the stock speaker remain unverified.
- Each band record is mergeable: one record = `len(2) + uuid/reserve(4) +
  name(16) + type(4) + band(16) = 42` bytes.
- Verified: band gain/freq/Q edits, global gain, bypass and the
  `EQ_SPECIAL_SEG_CMD` multi-band form were all audible on hardware.

### 4.8 MDRC - `MDRC1Media`, `MDRC2Media` (`0x74cb`)

388 bytes for these two nodes (other instances are 396/404 because the band
records are variable-length):

```text
i32 is_bypass
i32 way_num
i32 order
i32 low_freq
i32 high_freq
4 x { u32 length; <drc_tool block of `length` bytes> }   // length-prefixed
```

`drc_tool` block (length = 64 + 8 * threshold_num):

| Off | Type | Field |
|---:|---|---|
| 0 | `i32` | `is_bypass` |
| 4 | `f32` | `attack_ms` |
| 8 | `f32` | `release_ms` |
| 12 | `f32` | `compress_attack_ms` |
| 16 | `f32` | `compress_release_ms` |
| 20 | `f32` | `rms_time` |
| 24 | `f32` | `detect_time` |
| 28 | `f32` | `input_gain_db` |
| 32 | `f32` | `output_gain_db` |
| 36 | `i32` | `threshold_num` |
| 40 | `f32` | `max_knee_width` |
| 44 | `u8` | `algorithm` |
| 45 | `u8` | `mode` |
| 46 | `u8` | `flag` |
| 47 | `u8` | `reserved` |
| 48..63 | | reserved |
| 64 + 8*i | `f32 in`, `f32 out` | threshold point pair |

Stock (`MDRC1Media` / `MDRC2Media`): bypass 1, `way_num` 2, order 2,
crossover 100 Hz / 1000 Hz. Each of the four band records has
`threshold_num = 3`, attack 5 ms, release 300 ms, RMS 25, mode 1, flag 1.
`MDRC1Media` band 0 has an extra compression curve; the others are flat or
near-flat. The node header is bypassed, but each band record's own
`is_bypass` field is 0.

How to adjust live: `EFF_ADJ_CMD`, `uuid = 0x74cb`, name, then

```text
u32 private_type      // submodule selector, read first by the firmware
...                   // MDRC parameter data for that submodule
```

The [JL701N reference SDK media.a](https://gitlab.zh-jieli.com/JL-Studio/SoundBox/701N/JL701N_SoundBox_1.0.0/-/raw/a72c3562262c3893b48a8fd136a215a31d9d842f/SDK/cpu/br28/liba/media.a)
defines selectors in `multiband_drc_node.c.o`. The layout follows
`multiband_drc_online_update_param_set` in `audio_multiband_drc.c.o`.

| Selector | Data following the little-endian selector |
|---|---|
| 1 | First 20 bytes of the offline header |
| 2, 3, 4, 5 | Low, mid, high, whole respectively. Each includes its u32 length and drc_tool data. |

Send common first. Stock two-way processing uses low_freq and selectors
1, 2, 4, 5. The middle record and high_freq remain in the offline block.
Studio skips three-way nodes in live preview because the two-way path opens
no middle DRC handle and changing crossover parameters does not allocate it.
This layout is SDK-derived and tested against sample bytes and simulated
serial traffic. Band-level behavior on the speaker remains unverified.

### 4.9 Vendor effect - `EffectDev1Media`, `EffectDev2Media` (`0xa4e1`)

64 bytes:

```c
struct user_effect_tool_param {
    int   int_param[8];
    float float_param[8];
};
```

| Off | Type | Field |
|---:|---|---|
| 0..31 | `i32[8]` | `int_param` |
| 32..63 | `f32[8]` | `float_param` |

Per-mode blocks (`EffectDev1Media`: m0 `0x3299`, m1 `0x32d9`;
`EffectDev2Media`: m0 `0x3319`, m1 `0x3359`). The algorithm is a closed
Xiaomi/vendor effect; field meanings are unknown. Advertised online
(`0xa4e1`) but **not live-tested**: sending arbitrary values can produce
loud or broken audio. Treat as opaque, edit only with a bypass/restore plan.

### 4.10 Volume - `Vol_BtmMusic` (`0x74e3`)

80 bytes = `struct volume_cfg` (16 B) + 16 floats, from
`SDK/audio/framework/include/volume_node.h`:

| Off | Type | Field | Stock |
|---:|---|---|---:|
| 0 | `u8` | `bypass` (upper bits may carry `VOLUME_NODE_CMD_SET_VOL` / `SET_MUTE`) | 0 |
| 1 | `u16` | `cfg_level_max` | 16 |
| 3 | `s32` | `cfg_vol_min` | -52 dB |
| 7 | `u8` | `vol_table_custom` | 2 (= `VOLUME_TABLE_CUSTOM_EN`) |
| 8 | `s32` | `cfg_vol_max` | 0 dB |
| 12 | `s16` | `cur_vol` | 1 |
| 14 | `u16` | `tab_len` | 64 bytes (16 floats) |
| 16 | `f32[16]` | `vol_table` | -50, -40, -36, -30, -26.5, -24, -20, -16.5, -13.5, -11.5, -10, -9, -7, -5, -2.5, 0 dB |

Smaller blocks are legal: nodes with 16 bytes have no custom table, and
`Vol_BtcCall` has 76 bytes (15 floats). The node converts the dB table to
`s16` gain at start (`16384 * 10^(dB/20)`).

Read current volume live:

```text
EFF_FORM_CMD 0x506
payload: cmd u32 | uuid u16 = 0x74e3 | name[16] | mark[16] = "volume"
reply  : u8 len | u8 type (0=u32, 1=float) | value
```

Stock reply for `Vol_BtmMusic`: `05 00 03 00 00 00` (len 5, u32, value 3).

Write: `EFF_ADJ_CMD`, `uuid = 0x74e3`, name, and a `volume_cfg`. With
`reserve` bit 1 clear (`EFF_MANUAL_ADJ_NODE` not set), the firmware overwrites
the incoming `cur_vol` with the node's current value, so the packet updates the
configuration but does not jump the volume. Set bit 1 to apply the `cur_vol`
from the packet. The high bits of the `bypass` byte can carry
`VOLUME_NODE_CMD_SET_VOL` (`0x10`) / `SET_MUTE` (`0x20`).

### 4.11 Energy detector - `EnergyDete` (`0xa248`)

14 bytes = 7 `u16`: `[1, 5, 10, 100, 50, 100, 1]` in stock. The UUID is
advertised online, but the field meanings are not documented in the reference
subset and no update function for it exists there. Treat as opaque; keep stock
bytes.

### 4.12 Offline-only blocks in Media

These have no online UUID registration. They can only be changed in
`stream.bin`:

| Node | UUID | Size | Stock | Notes |
|---|---|---:|---|---|
| `ChannelMeBF8E10/11` | `0xbf8e` | 4 | `i32 = 1` | both nodes share one block |
| `MIXER7` | `0xe62a` | 16 | `12 x u8 = 1`, then 4 zero | mixer routing/gain, semantics unresolved |
| `IIS0_TX1` | `0x69a5` | 9 | `00 00 32 00 08 00 00 00 00` | IIS TX format |
| `A2DP_RX7` | `0xf975` | 1 | `00` | A2DP RX config |
| `config4235818` | `0xa576` | 2 | `01 00` | mixer config |

## 5. Practical workflow

1. Parse the matching mode's descriptor for the node
   (`stream_tool.py show <stream> <Node> --all-modes`).
2. Copy the block; change only the intended fields; keep reserved bytes.
3. For live tests, build one `EFF_ADJ_CMD` frame per node and send it with a
   known-good shadow copy ready to restore.
4. Prefer bypass toggles or small, negative gain changes first; the stock
   speaker has a loud output stage.
5. Live changes vanish on a mode switch or reboot - the stock tuning comes
   back automatically.
6. Record the frame and the audible result; there is no readback for generic
   nodes.

## 6. Open questions

- MDRC band-level live behavior on the target speaker.
- `EnergyDete` field semantics.
- `EffectDev` vendor parameter meanings.
- `MIXER7` and channel-merge semantics.
- Whether the `u8` at offset 4 of the EQ block is `is_bypass` or reserved.
- Live testing of the noise gate, EffectDev and non-EQ merge records.
