# Media Adjustable Nodes

Parameter layouts and adjustment recipes for the Media pipeline (`0x1408`) of the Xiaomi Sound Party (MDZ-39-DB, JL7016C6 / JL701N). See [signal chain and stock values](media-dsp-chain.md), [block offsets](media-dsp-chain.md#block-offsets) and [live protocol](live-tuning.md).

Derived from the stock `stream.bin` (SHA-256 `a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5`), the JieLi SDK reference subset under `reference/jl701n_soundbox_ref/`.

## 1. One Struct per Node UUID

For generic effect nodes, the parameter block stored in `stream.bin` **is the struct** the runtime node receives:

```c
struct xxx_param_tool_set cfg = {0};
jlstream_read_form_data(mode_index, node_name, cfg_index, &cfg);
jlstream_set_node_param(NODE_UUID_XXX, node_name, &cfg, sizeof(cfg));
```

Offline and live edits use identical bytes; only the transport differs. Every instance of the same UUID shares the same struct family:

| UUID | Instances | Block size |
|---|---|---:|
| `0x737b` | Media EQs `Eq0`, `EQ74`–`EQ77`, `EQ80`, plus non-Media EQs | always 200 |
| `0xa904` | `Gain2`, `Gain3Media`, `Gain4Media` | always 12 |
| `0xb0d5` | `VBassMedia` | 48 |
| `0x1b2a` | `HarmonicMedia` | 24 |
| `0x88e5` | `StereoWide88E51` | 12 |
| `0xb7c4` | `NoiseGate1`, `NoiseGateMedia` | always 20 |
| `0x4731` | `DynamicEQMedia`, `DynamicMedia`, `DynamicEQP47311` | always 216 |
| `0xa4e1` | `EffectDev1Media`, `EffectDev2Media` | always 64 |
| `0x74cb` | `MDRC1Media`, `MDRC2Media`, `MDRC3`, `MDRC4` | 388 / 396 / 404 |
| `0x74e3` | volume nodes | 16 / 76 / 80 |
| `0xa248` | `EnergyDete` | 14 |

Three nodes do not follow the plain "send the block back" rule: EQ (`0x737b`) uses a command envelope, MDRC (`0x74cb`) starts with a private selector, and volume (`0x74e3`) is a form node with a read command and manual-adjust flag.

## 2. Media Node Inventory

Mode 0 = Standard, mode 1 = BASS. "Shared" means both modes point at the same physical block.

| Node | UUID | Size | Shared | Online | Kind |
|---|---|---:|---|---|---|
| `Vol_BtmMusic` | `0x74e3` | 80 | yes | yes | volume table |
| `MIXER7` | `0xe62a` | 16 | yes | no | mixer |
| `NoiseGateMedia` | `0xb7c4` | 20 | yes | yes | noise gate |
| `HarmonicMedia` | `0x1b2a` | 24 | yes | yes | harmonic exciter |
| `StereoWide88E51` | `0x88e5` | 12 | yes | yes | stereo widener |
| `Eq0Media`, `EQ74`–`EQ77Media`, `EQ80Media` | `0x737b` | 200 | mixed | yes | EQ |
| `Gain3Media`, `Gain4Media` | `0xa904` | 12 | yes | yes | gain |
| `DynamicEQMedia`, `DynamicMedia` | `0x4731` | 216 | dynEQ yes, Dynamic no | yes | dynamic EQ |
| `MDRC1Media`, `MDRC2Media` | `0x74cb` | 388 | yes | yes | multi-band DRC |
| `ChannelMeBF8E10/11` | `0xbf8e` | 4 | yes | no | channel merge |
| `EffectDev1Media`, `EffectDev2Media` | `0xa4e1` | 64 | no | yes | vendor effect |
| `VBassMedia` | `0xb0d5` | 48 | yes | yes | virtual bass |
| `EnergyDete` | `0xa248` | 14 | yes | yes | energy detector |
| `IIS0_TX1` | `0x69a5` | 9 | yes | no | IIS TX config |
| `A2DP_RX7` | `0xf975` | 1 | yes | no | A2DP RX config |
| `config4235818` | `0xa576` | 2 | yes | no | mixer config |

`EQ75Media`, `EQ76Media`, `EQ80Media`, `DynamicMedia`, `EffectDev1Media` and `EffectDev2Media` have separate blocks per mode; all other nodes are shared.

### Physical Aliasing

Blocks owned by Media nodes are also referenced by other pipelines:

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

## 3. Adjustment Paths

### 3.1 Offline: Edit `stream.bin`

Descriptors are matched at runtime by `mode_index`, `JBHash16(node_name)` and `config_index`; descriptor `type` is ignored for lookup. Shared descriptors point at one physical block, so one byte edit can affect multiple modes or nodes.

Rules used by `tools/stream_tool.py`:

- Edit in place only: never change block size, descriptor offsets or file length.
- Keep reserved bytes identical to stock unless their meaning is known.
- Re-parse the whole file after editing (`stream_tool.py verify`).

Existing setters: `set_eq_global`, `set_eq_band`, `set_gain`, `set_int_bypass`, `set_dyneq_header`, `set_dyneq_band`, `set_effect_dev`, `set_vbass`, `set_harmonic`, `set_stereo_widener`, `set_mdrc_bypass`, `set_drc_bypass`.

### Live: `EFF_ADJ_CMD` over USB CDC

See [USB framing](live-tuning.md#framing) and the implementations in [cfg_tool_probe.py](../tools/cfg_tool_probe.py) and [config_capabilities.py](../misp/config_capabilities.py).

```text
cmd     u32 = 0x500
uuid    u16            node UUID
reserve u16            bit0 = EFF_NODE_MERGE_UPDATE, bit1 = EFF_MANUAL_ADJ_NODE
name    char[16]       protocol name, NUL padded (max 15 chars)
data    ...            parameter struct, or a node-specific envelope
```

| Command | Value | Purpose |
|---|---:|---|
| `EFF_ADJ_CMD` | `0x500` | set node parameters |
| `EFF_FORM_CMD` | `0x506` | read a form node value (volume verified) |
| `EFF_ONLINE_CMD` | `0x507` | query supported UUID list |
| `EFF_MODE_CMD` | `0x502` | notify selected UI mode |
| `EFF_CRC_CMD` | - | compare tool stream CRC with firmware |

`EFF_CRC_CMD` payload is `{cmd u32, id u16, crc u16}`; `crc` is the stored `u16` from `stream.bin` section 3. Reply is `OK` or `ER_FLOW_CRC`.

`EFF_ONLINE_CMD 0x507` returns the UUID list; in Media these map to EQ, Gain, VBass, Harmonic, StereoWide, NoiseGate, DynamicEQ, MDRC, EffectDev, Volume and EnergyDete. `0x4250` is DRC advance in `CVP`; `0xdbf5` mic DNS, `0xd06d` ADC and `0xda15` channel expander outside Media; `0x2a10`, `0xfb00`, `0xe955` have no node in this stream. Addressing is by `uuid + name`, so every instance of a UUID is individually addressable.

## 4. Node Reference

### Gain (`0xa904`)

12 bytes, mode-shared.

| Off | Type | Field | Stock | Range |
|---:|---|---|---:|---|
| 0 | `i32` | `is_bypass` | 0 / 0 | 0..1 |
| 4 | `i32` | `reverse_phase` | 0 / 0 | 0..1 |
| 8 | `f32` | `gain_db` | -11.0 / -15.0 | -90..24 dB |

Live: `EFF_ADJ_CMD` with the 12 struct bytes; the whole struct is replaced on every send. Audible: `Gain4Media` -15 → -30 dB lowers the bass branch. Large positive gain can clip.

### Virtual Bass (`0xb0d5`)

48 bytes = 12 `i32`.

| Off | Type | Field | Stock | Range |
|---:|---|---|---:|---|
| 0 | `i32` | `is_bypass` | 1 | 0..1 |
| 4 | `i32` | `ratio` | 35 | 0..100 |
| 8 | `i32` | `boost` | 0 | -12..12 dB |
| 12 | `i32` | `fc` | 50 | 20..300 Hz |
| 16 | `i32` | `keep_low_freq` | 1 | 0..1 |
| 20..47 | | reserved (7 `i32`) | all 30 | keep stock |

Live: send all 48 bytes including the reserved ints. Audible: bypass 1 → 0 with stock numbers adds bass.

### Harmonic Exciter (`0x1b2a`)

24 bytes = 6 `u32`.

| Off | Type | Field | Stock |
|---:|---|---|---:|
| 0 | `i32` | `is_bypass` | 1 |
| 4 | `u32` | `wet_highpass_freq` | 100 Hz |
| 8 | `u32` | `wet_lowpass_freq` | 20000 Hz |
| 12 | `u32` | `wet_gain` | 50 |
| 16 | `u32` | `dry_gain` | 100 |
| 20 | `u32` | `exciter_type` | 0 |

No documented ranges; change one field at a time from stock. Audible: bypass 0 with `wet_gain = 200` is much louder and harmonic.

### Stereo Widener (`0x88e5`)

12 bytes = 3 `i32`: `is_bypass` (stock 1), `widener` (2), `intensity` (50). Audible when enabled with stock parameters (phase-like effect on a single speaker).

### Noise Gate (`0xb7c4`)

20 bytes: `is_bypass` (stock 1), `attack_ms` (300), `release_ms` (5), `threshold_db` (-90.3), `low_threshold_gain_db` (0.0). Online but not live-tested on hardware. A high threshold cuts quiet music; raise slowly and keep a shadow copy.

### Dynamic EQ (`0x4731`)

216 bytes = 8-byte header + 4 band records of 52 bytes.

Header: `is_bypass` (`i32`), `n_section` (`i32`, 1..4).

Band record at `8 + i * 52`:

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
| 28 | `u32` | packed `type:8 / old_rms_time:8 / algorithm:8 / effect_mode:8` | |
| 32 | `f32` | `rms_time` | seconds (stock 0.05) |
| 36..51 | | reserved (16 bytes, stock zero) | |

Stock: `DynamicEQMedia` bypass 0, n=2 (bands 7000 Hz Q0.7 +2 dB type 3; 4700 Hz Q2.8 +3.5 dB type 2); `DynamicMedia` bypass 0, n=1, 80 Hz, mode 0 Q3.0 +4 dB / mode 1 Q2.0 +5 dB, attack 30 ms, release 300 ms, threshold -50, range -10, type 2. Bands at index >= `n_section` hold a default flat record (1000 Hz, gain 0, threshold -10, rms 0.02); keep them intact when sending the full block.

Live: send the full 216-byte block. Increase `n_section` only after filling the new band. Audible: `DynamicMedia` band 0 gain +5 → -20 dB reduces bass.

### EQ (`0x737b`)

200-byte block layout and stock values are in [media-dsp-chain.md](media-dsp-chain.md#runtime-eq-blocks).

Do not send the 200-byte block live. EQ uses `struct eq_adj` subcommands:

```text
type      u32
param     union (4 bytes scalar, 16 bytes one band, N*16 segment array)
fade_parm optional { u32 fade_time_ms, f32 fade_step }
```

| Command | `type` | Payload after `type` |
|---|---:|---|
| `EQ_IS_BYPASS_CMD` | `0x2` | `i32 is_bypass` |
| `EQ_SEG_NUM_CMD` | `0x3` | `i32 seg_num` |
| `EQ_SEG_CMD` | `0x7` | one `eq_seg_info` (16 B) |
| `EQ_GLOBAL_GAIN_CMD` | `0x8` | `f32 global_gain` |
| `EQ_SPECIAL_CMD` | `0x9` | `i32 is_bypass, f32 global_gain, i32 seg_num` |
| `EQ_SPECIAL_SEG_CMD` | `0xA` | N × `eq_seg_info` |
| `EQ_TAB_CMD` | `0xB` | full coefficient table (untested) |

Notes:

- `index` inside `eq_seg_info` is the target slot 0..11.
- The initial online cache holds 10 records. Slots 10 and 11 require full 12-record synchronization; see [EQ measurements](eq-tail-analysis.md). The stock protocol has no live EQ readback.
- Studio Preview sends each EQ as a `0x9` header and a full `0xA` table. Legacy configs missing `is_bypass` are skipped with a warning.
- A single-band `EQ_SEG_CMD` record is mergeable (42 bytes on the wire).
- A single-band update can lose midrange after a playback stop/restart; full 12-record sync avoids this.

### MDRC (`0x74cb`)

388 bytes for these two nodes (other instances 396/404 for variable band records):

```text
i32 is_bypass
i32 way_num
i32 order
i32 low_freq
i32 high_freq
4 x { u32 length; <drc_tool block> }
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

Stock: bypass 1, `way_num` 2, order 2, crossover 100 Hz / 1000 Hz. Each band has `threshold_num = 3`, attack 5 ms, release 300 ms, RMS 25, mode 1, flag 1; `MDRC1Media` band 0 has an extra compression curve. The node is bypassed while each band record's own `is_bypass` is 0.

Live: `EFF_ADJ_CMD`, then `u32 private_type` selector followed by submodule data (defined in `multiband_drc_node.c.o`; layout follows `multiband_drc_online_update_param_set` in `audio_multiband_drc.c.o` of the JL701N `media.a`):

| Selector | Data |
|---|---|
| 1 | first 20 bytes of the offline header |
| 2, 3, 4, 5 | low, mid, high, whole; each includes its u32 length and `drc_tool` data |

Send common first; stock two-way processing uses selectors 1, 2, 4, 5. Studio skips three-way nodes in live preview because the two-way path opens no middle DRC handle. Layout is SDK-derived and tested against sample bytes and simulated traffic; band-level behavior on the device is unverified.

### Vendor Effect (`0xa4e1`)

64 bytes: `int int_param[8]` + `float float_param[8]`. Per-mode blocks (`EffectDev1Media` m0 `0x3299`, m1 `0x32d9`; `EffectDev2Media` m0 `0x3319`, m1 `0x3359`). Stock values are in [media-dsp-chain.md](media-dsp-chain.md#effectdev-blocks). Field meanings are unknown; online but not live-tested. Treat as opaque and edit only with a bypass/restore plan.

### Volume (`0x74e3`)

80 bytes = `struct volume_cfg` (16 B) + 16 floats.

| Off | Type | Field | Stock |
|---:|---|---|---:|
| 0 | `u8` | `bypass` (upper bits carry `VOLUME_NODE_CMD_SET_VOL` / `SET_MUTE`) | 0 |
| 1 | `u16` | `cfg_level_max` | 16 |
| 3 | `s32` | `cfg_vol_min` | -52 dB |
| 7 | `u8` | `vol_table_custom` | 2 |
| 8 | `s32` | `cfg_vol_max` | 0 dB |
| 12 | `s16` | `cur_vol` | 1 |
| 14 | `u16` | `tab_len` | 64 bytes |
| 16 | `f32[16]` | `vol_table` | -50, -40, -36, -30, -26.5, -24, -20, -16.5, -13.5, -11.5, -10, -9, -7, -5, -2.5, 0 dB |

Smaller blocks are legal (16 bytes without custom table; `Vol_BtcCall` 76 bytes). The node converts the dB table to `s16` gain at start.

Read live: `EFF_FORM_CMD 0x506` with `uuid = 0x74e3`, `name[16]` and `mark[16] = "volume"`; reply `u8 len | u8 type (0=u32, 1=float) | value`. Stock reply: `05 00 03 00 00 00`.

Write: `EFF_ADJ_CMD` with a `volume_cfg`. With reserve bit 1 clear, the firmware overwrites incoming `cur_vol` with the current value; set bit 1 to apply `cur_vol` from the packet.

### Energy Detector (`0xa248`)

14 bytes = 7 `u16`: `[1, 5, 10, 100, 50, 100, 1]` in stock. Online, but field meanings are undocumented; treat as opaque and keep stock bytes.

### Offline-only Blocks

These have no online registration and can only be changed in `stream.bin`:

| Node | UUID | Size | Stock | Notes |
|---|---|---:|---|---|
| `ChannelMeBF8E10/11` | `0xbf8e` | 4 | `i32 = 1` | both share one block |
| `MIXER7` | `0xe62a` | 16 | `12 × u8 = 1`, 4 zero | mixer routing/gain, semantics unresolved |
| `IIS0_TX1` | `0x69a5` | 9 | `00 00 32 00 08 00 00 00 00` | IIS TX format |
| `A2DP_RX7` | `0xf975` | 1 | `00` | A2DP RX config |
| `config4235818` | `0xa576` | 2 | `01 00` | mixer config |

## 5. Workflow

1. Parse the matching mode's descriptor: `stream_tool.py show <stream> <Node> --all-modes`.
2. Copy the block; change only intended fields; keep reserved bytes.
3. Use the node's live sequence above and keep a known-good copy for restore.
4. Prefer bypass toggles or small negative gain changes; the speaker output stage is loud.
5. Verify the baseline after a mode switch or reboot.
6. Record the frame and audible result; there is no readback for generic nodes.

## 6. Open Questions

- MDRC band-level live behavior on the device.
- `EnergyDete` field semantics.
- `EffectDev` vendor parameter meanings.
- `MIXER7` and channel-merge semantics.
- Live testing of the noise gate, EffectDev and non-EQ merge records.
