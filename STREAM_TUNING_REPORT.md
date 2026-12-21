# Xiaomi Sound Party (MDZ-39-DB) — stream.bin tuning / process chain

Date: 2026-12-21  
Device: Xiaomi Sound Party (MDZ-39-DB), JieLi JL7016C6 (JL701N / BR28), 2 MB internal flash  
Status: offline analysis and tooling only — **no firmware write, erase, or driver change has been performed**

## What has changed since the last report

1. The runtime signal chain and the actual parameter blocks are now decoded from `stream.bin` itself, not inferred.
2. `stream.bin` is confirmed to be a JieLi `jlstream` file with a TLV container, descriptor table, and parameter blocks. The runtime path uses section 0 for graph topology, section 5 for node parameters, and section 3 for a stored CRC value.
3. The Media (Bluetooth music) path is now fully decoded, including the two-branch main / bass path and every parameter block on it.
4. A working, safe in-place editor (`tools/stream_tool.py`) has been built and round-trip-tested. It can decode EQ, Dynamic EQ, MDRC, DRC Advance, gain, bypassable effect blocks, and the two `EffectDev` blocks.
5. An interactive Ableton EQ Eight–style HTML playground (`tools/eq_playground.html`) has been built and round-trip-tested. It lets the user tune the EQ bands visually and emits a patch JSON that `stream_tool.py` accepts directly.
6. A one-command offline build path (`tools/build_tuning.py`) has been built and validated. It takes a patch JSON and produces the patched `stream.bin`, the full 2 MB image, the 4 KiB sector patch files, and a validation report — without flashing anything.
7. Earlier notes that were guesses are now corrected, especially:
   - `EQ75Media` mode 1 does **not** use a 4500 Hz +2 dB Q2.0 band in the runtime EQ block. That value exists in the unused type-7 sparse table, not in the runtime EQ block.
   - The runtime form-node lookup ignores `node_cfg_format.type`; descriptor matching is by `mode_index`, `JBHash16(name)`, and `config_index`.
   - The stored `stream.bin` CRC is a plain `u16` in section 3, not a CRC over the file bytes computed at runtime.
8. **Verification is offline only.** The entire chain — patch JSON → `stream.bin` edit → full 2 MB image → decrypt → unpack → sector extraction — has been verified byte-for-byte in software. Nothing has been written to the speaker. The real end-to-end test (actual UBOOT flash write, read-back hash verify, reboot, and audible check) still requires the speaker connected and explicit user approval.

## Stock dump / unpacked files

- Stock 2 MB dump: `dumps/xiaomi_sound_party_stock_dump1.bin`
  - SHA256: `bddb5ec7ee32ad30b94c87469b95e13e55a0280482d4eb66620234eec71f5550`
- Unpacked `stream.bin`: `unpacked/files/stream.bin`
  - SHA256: `a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5`
  - Size: 19,689 bytes
  - Node file version: 4
  - Stored stream CRC: `0x753e` (section type 3 payload)
- Existing silent-tone image: `builds/xiaomi_sound_party_silent_tone.bin`
  - SHA256: `b82f230dbf468006c01a870ba6322b38e1728ef50d3072b7a049af7e5eb9b9cc`
  - Only startup / shutdown tones changed; `stream.bin`, `app.bin`, and VM are untouched.
- Machine-decoded Media block snapshot: `tests/media_blocks.json`
- Human-readable tuning cheat sheet: `MEDIA_NODES.md`
- Full-image `stream.bin` patcher: `tools/build_stream_patch.py`
- Sector-level patch generator: `tools/build_sector_patch.py`
- One-command offline build path: `tools/build_tuning.py`
- Interactive EQ tuning playground: `tools/eq_playground.html`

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

## Media path

The decoded Media graph is:

```text
A2DP_RX7 -> [0x1A85:0x32] -> [0xED7F:0x0A] -> config4235818 -> Vol_BtmMusic -> MIXER7
MIXER7 -> NoiseGateMedia -> HarmonicMedia -> StereoWide88E51 -> Eq0Media
Eq0Media -> SoundSplitter[0xD911:0x12]
  SoundSplitter port 0 -> Gain3Media -> DynamicEQMedia -> EQ74Media
                        -> MDRC1Media(bypass) -> ChannelMerge0x0A -> EffectDev1Media
                        -> EQ75Media -> [0x503D:0x02] -> IIS0_TX1
  SoundSplitter port 6 -> Gain4Media -> VBassMedia(bypass) -> DynamicMedia
                        -> EQ76Media -> EQ80Media -> MDRC2Media(bypass)
                        -> ChannelMerge0x0B -> EffectDev2Media -> EQ77Media
                        -> EnergyDete -> [0x503D:0x02] -> IIS0_TX1
```

A second Media entry starts from the LE Audio source tag and joins the same chain at `MIXER7` port 3.

Important runtime state in Media:

- `NoiseGateMedia`, `HarmonicMedia`, `StereoWide88E51`, `VBassMedia`, `MDRC1Media`, and `MDRC2Media` are all **bypassed**.
- `Gain3Media` is active at -11.0 dB.
- `Gain4Media` is active at -15.0 dB.
- `DynamicEQMedia` and `DynamicMedia` are active.
- `EffectDev1Media` / `EffectDev2Media` are active and have mode-specific parameters.
- `MDRC1Media` / `MDRC2Media` are configured but bypassed.
- The actual audible tuning comes from the EQ / Dynamic EQ / `EffectDev` chain, not from MDRC, harmonic exciter, stereo widener, or VBass.

## Runtime EQ blocks

All runtime EQ blocks are 200 bytes:

```text
f32 global_gain
u8  0
u8  seg_num = 12
u16 0
12 × eq_seg_info:
    u16 index
    u16 iir_type
    u32 freq
    f32 gain
    f32 q
```

`iir_type` meanings used in this file:

| Type | Meaning |
|---:|---|
| 0 | high-pass |
| 1 | low-pass |
| 2 | band-pass / peak |
| 3 | high shelf |
| 4 | low shelf |
| 5 | high shelf with Q |
| 6 | low shelf with Q |
| 7 | advanced high-pass |
| 8 | advanced low-pass |

### `Eq0Media`

Shared by mode 0 and mode 1. Block offset `0x2446`, global gain 0.0 dB. 12 mostly-flat bands with a 40 Hz high-pass and 18 kHz low-pass.

### `EQ74Media`

Shared by mode 0 and mode 1. Block offset `0x250e`, global gain +2.0 dB.

| Band | Type | Freq | Gain | Q |
|---:|---:|---:|---:|---:|
| 0 | peak | 14000 Hz | +4.6 dB | 2.0 |
| 1 | peak | 16000 Hz | +5.0 dB | 2.0 |
| 2 | peak | 7000 Hz | -2.0 dB | 2.0 |
| 3 | peak | 4502 Hz | -1.0 dB | 4.0 |
| 4 | peak | 10900 Hz | +1.5 dB | 5.5 |
| 5 | peak | 4870 Hz | -1.0 dB | 5.0 |
| 6 | peak | 8560 Hz | -1.0 dB | 4.0 |
| 7 | peak | 13000 Hz | 0.0 dB | 0.7 |
| 8 | peak | 18000 Hz | -4.0 dB | 6.0 |
| 9 | peak | 21599 Hz | 0.0 dB | 0.7 |
| 10 | adv HP | 4000 Hz | +3.0 dB | 0.0 |
| 11 | adv LP | 18000 Hz | 0.0 dB | 0.7 |

### `EQ75Media`

Two separate blocks:

- mode 0: `0x25d6`
- mode 1: `0x269e`

Both have global gain +7.0 dB.

| Band | Mode 0 | Mode 1 |
|---:|---|---|
| 0 | 18000 Hz +6.0 dB Q6.0 | same |
| 1 | 17427 Hz 0.0 dB Q0.7 | same |
| 2 | 112 Hz 0.0 dB Q0.7 | same |
| 3 | 238 Hz 0.0 dB Q0.7 | same |
| 4 | 505 Hz 0.0 dB Q0.7 | same |
| 5 | 1070 Hz 0.0 dB Q0.7 | same |
| 6 | 2268 Hz 0.0 dB Q0.7 | 4500 Hz 0.0 dB Q0.7 |
| 7 | 4807 Hz 0.0 dB Q0.7 | same |
| 8 | 7858 Hz 0.0 dB Q0.7 | same |
| 9 | 19806 Hz 0.0 dB Q0.7 | same |
| 10 | adv HP 4000 Hz +2.0 dB | same |
| 11 | adv LP 18000 Hz | same |

### `EQ76Media`

Two separate blocks:

- mode 0: `0x2766`
- mode 1: `0x282e`

Both have global gain 0.0 dB.

| Band | Mode 0 | Mode 1 |
|---:|---|---|
| 0 | 800 Hz -1.5 dB Q3.5 | same |
| 1 | 3000 Hz -1.5 dB Q4.5 | same |
| 2 | 65 Hz +2.5 dB Q3.0 | same |
| 3 | 580 Hz -3.0 dB Q3.0 | same |
| 4 | 75 Hz +4.0 dB Q2.0 | 75 Hz +4.0 dB Q1.7 |
| 5 | 2000 Hz -2.0 dB Q2.0 | same |
| 6 | 120 Hz +2.0 dB Q3.0 | same |
| 7 | 180 Hz +2.0 dB Q3.0 | same |
| 8 | 700 Hz +0.7 dB Q2.0 | same |
| 9 | 60 Hz +4.0 dB Q4.0 | same |
| 10 | adv HP 40 Hz +2.0 dB | same |
| 11 | adv LP 4000 Hz +6.0 dB | same |

### `EQ77Media`

Shared by mode 0 and mode 1. Block offset `0x28f6`, global gain +17.7 dB.

| Band | Type | Freq | Gain | Q |
|---:|---:|---:|---:|---:|
| 0 | peak | 150 Hz | -2.5 dB | 1.5 |
| 1 | peak | 200 Hz | -1.2 dB | 2.0 |
| 2 | peak | 100 Hz | -1.5 dB | 2.5 |
| 3 | peak | 234 Hz | -0.5 dB | 4.0 |
| 4 | peak | 260 Hz | -0.3 dB | 4.0 |
| 5 | peak | 85 Hz | -1.0 dB | 3.5 |
| 6 | peak | 320 Hz | -0.6 dB | 2.5 |
| 7 | peak | 2700 Hz | -1.5 dB | 4.0 |
| 8 | peak | 10190 Hz | 0.0 dB | 0.7 |
| 9 | peak | 21599 Hz | 0.0 dB | 0.7 |
| 10 | adv HP | 45 Hz | +3.0 dB | 0.0 |
| 11 | adv LP | 4000 Hz | +2.0 dB | 0.0 |

### `EQ80Media`

Two separate blocks:

- mode 0: `0x29be`
- mode 1: `0x2a86`

Both have global gain 0.0 dB.

| Band | Mode 0 | Mode 1 |
|---:|---|---|
| 0 | 92 Hz +5.5 dB Q3.0 | same |
| 1 | 1200 Hz -2.0 dB Q1.5 | same |
| 2 | 360 Hz -1.5 dB Q1.5 | same |
| 3 | 80 Hz 0.0 dB Q0.7 | 400 Hz low shelf +5.0 dB Q0.707 |
| 4 | 50 Hz +5.0 dB Q3.0 | same |
| 5 | 150 Hz +1.5 dB Q5.0 | same |
| 6 | 200 Hz +1.5 dB Q3.0 | same |
| 7 | 3000 Hz +1.5 dB Q1.0 | same |
| 8 | 10190 Hz 0.0 dB Q0.7 | same |
| 9 | 21599 Hz 0.0 dB Q0.7 | same |
| 10 | adv HP 40 Hz 0.0 dB Q0.7 | same |
| 11 | adv LP 18000 Hz | same |

## Runtime Dynamic EQ blocks

These are 216 bytes:

```text
i32 is_bypass
i32 n_section
4 × 52-byte band records
```

Band record layout:

```text
i32 bypass
i32 fc
f32 q
f32 gain
u16 attack_ms
u16 release_ms
f32 threshold
f32 range2
u32 packed type:8 / old_rms_time:8 / algorithm:8 / effect_mode:8
f32 rms_time
16 bytes reserved / zero
```

### `DynamicEQMedia`

Shared by mode 0 and mode 1. Block offset `0x3157`, `is_bypass = 0`, `n_section = 2`.

| Band | Freq | Q | Gain | Attack | Release | Threshold | Range2 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 7000 Hz | 0.7 | +2.0 dB | 10 ms | 300 ms | -50.0 | -10.0 |
| 1 | 4700 Hz | 2.8 | +3.5 dB | 10 ms | 300 ms | -50.0 | -10.0 |

### `DynamicMedia`

Two separate blocks:

- mode 0: `0x2fa7`
- mode 1: `0x307f`

Both have `is_bypass = 0`, `n_section = 1`.

| Field | Mode 0 | Mode 1 |
|---|---:|---:|
| Freq | 80 Hz | 80 Hz |
| Q | 3.0 | 2.0 |
| Gain | +4.0 dB | +5.0 dB |
| Attack | 30 ms | 30 ms |
| Release | 300 ms | 300 ms |
| Threshold | -50.0 | -50.0 |
| Range2 | -10.0 | -10.0 |
| Type | 2 | 2 |
| Algorithm | 0 | 0 |
| Effect mode | 0 | 0 |
| RMS time | 0.05 | 0.05 |

## Gain blocks

These are 12 bytes: `i32 is_bypass`, `i32 reverse_phase`, `f32 gain_db`.

- `Gain3Media`: mode 0 and mode 1 share `0x3399`, `is_bypass = 0`, `gain = -11.0 dB`.
- `Gain4Media`: mode 0 and mode 1 share `0x33a5`, `is_bypass = 0`, `gain = -15.0 dB`.

## EffectDev blocks

`EffectDev1Media` / `EffectDev2Media` use `effect_dev0`, a 64-byte third-party parameter block:

```c
struct user_effect_tool_param {
    int   int_param[8];
    float float_param[8];
};
```

They are active and are the only real mode-dependent "custom" nodes in Media. Their exact Xiaomi algorithm is not present as source, but the stock values are:

### `EffectDev1Media`

- mode 0 block: `0x3299`
- mode 1 block: `0x32d9`

Mode 0:

```text
int_param   = [500, 500, -10000, -9, 200, 160, 300, 650]
float_param = [500.0, 700.0, -1500.0, -80.0, -20.0, 15.0, 60.0, -200.0]
```

Mode 1:

```text
int_param   = [700, 90, -8000, -500, 230, 100, -500, 650]
float_param = [0.0, 20.0, -1500.0, -80.0, -100.0, -50.0, 88800.0, 1200.0]
```

### `EffectDev2Media`

- mode 0 block: `0x3319`
- mode 1 block: `0x3359`

Mode 0:

```text
int_param   = [600, 100, -10000, -84, 800, -100, 150000, 950]
float_param = [100.0, 280.0, -6000.0, -300.0, -500.0, 9.0, 200.0, 200.0]
```

Mode 1:

```text
int_param   = [800, -100, -5000, -84, 230, 300, 150000, 8000]
float_param = [30.0, 70.0, -2000.0, -100.0, -10.0, -80.0, 60.0, 100.0]
```

## Bypassed / non-audible nodes in Media

These are decoded and can be edited, but in stock they are bypassed:

- `NoiseGateMedia`: `is_bypass = 1`, attack 300 ms, release 5 ms, threshold -90.3 dB.
- `HarmonicMedia`: `is_bypass = 1`, wet highpass 100 Hz, wet lowpass 20000 Hz, wet gain 50, dry gain 100, exciter type 0.
- `StereoWide88E51`: `is_bypass = 1`, widener 2, intensity 50.
- `VBassMedia`: `is_bypass = 1`, ratio 35, boost 0, fc 50 Hz, keep low freq 1.
- `MDRC1Media` / `MDRC2Media`: `is_bypass = 1`, 2-way crossover 100 Hz / 1000 Hz, order 2.

## Tone path

The tone-normal pipeline also has MDRC3 and MDRC4 active, with real threshold curves. The startup / shutdown tone work remains separate and is already built as the silent-tone image.

## Other paths

- `CVP` uses `DRCAdvance42501` / `DRCAdvance42502`.
- `PCAudio` and `recorder` use simpler gain / mixer chains.
- `LE_Audio` ends with a redirect into the Media chain through the sink/source map.

## CRC

The stored CRC in `stream.bin` is just the `u16` value in section 3: `0x753e`. `jlstream_read_stream_crc()` returns it directly. It is not recomputed from the file content at runtime.

For online tuning tools, this stored CRC is compared against the PC tool's graph CRC. For our in-place edits, it can remain unchanged; the runtime path does not verify it against the actual file bytes.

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

## Editor tool

`tools/stream_tool.py` is a Python parser/editor built specifically for this file. It does not depend on external JieLi tools and can round-trip the stock `stream.bin` unchanged.

Capabilities:

- Parse all top-level sections, descriptor table, pipelines, names, groups, and redirect map.
- Decode EQ, Dynamic EQ, MDRC, DRC Advance, gain, noise gate, harmonic exciter, stereo widener, VBass, `EffectDev`, and volume blocks.
- Locate a descriptor exactly the way the firmware does: by node name, `mode_index`, and `config_index`.
- Edit parameter values in place without changing block sizes or descriptor offsets.
- Validate after editing by full re-parse and descriptor-table comparison.
- Produce a JSON machine-readable dump for all Media blocks.

Basic usage:

```bash
python3 tools/stream_tool.py info unpacked/files/stream.bin
python3 tools/stream_tool.py media unpacked/files/stream.bin
python3 tools/stream_tool.py show unpacked/files/stream.bin EQ74Media --all-modes
python3 tools/stream_tool.py patch stock_stream.bin patched_stream.bin patch.json
python3 tools/stream_tool.py verify patched_stream.bin
python3 tools/stream_tool.py diff stock_stream.bin patched_stream.bin
```

A patch JSON looks like:

```json
{
  "edits": [
    {
      "op": "set_eq_band",
      "node": "EQ74Media",
      "mode": 0,
      "band": 0,
      "gain_db": 5.1
    },
    {
      "op": "set_dyneq_band",
      "node": "DynamicMedia",
      "mode": 1,
      "band": 0,
      "gain_db": 4.5
    },
    {
      "op": "set_gain",
      "node": "Gain3Media",
      "mode": 0,
      "gain_db": -10.0
    }
  ]
}
```

The tool was round-trip-tested with both EQ and effect edits. The edited file keeps the same size, descriptor table, section boundaries, and stored CRC.

## Offline build path (one command)

`tools/build_tuning.py` turns a patch JSON into everything needed for a flash, without touching hardware:

```bash
python3 tools/build_tuning.py <patch.json> [--name tuning]
```

It produces:

| Output | Path |
|---|---|
| Patched `stream.bin` | `builds/tuning/<name>_stream.bin` |
| Full 2 MB image | `builds/tuning/<name>_full.bin` |
| 4 KiB sector files + `jluboottool` command list | `builds/tuning/<name>_sectors/` |

It also prints a validation report: file sizes, SHA256s, changed-byte count, changed sectors, and a round-trip check that the `stream.bin` inside the full image matches the edited `stream.bin`.

Validated against the bass POC patch — outputs came out byte-for-byte identical to the manually built artifacts (same SHA256s), round-trip passed, stock dump untouched.

## Interactive EQ playground

`tools/eq_playground.html` is a self-contained, Ableton EQ Eight–style tuning UI. No server, no build step — open it in any browser and it works offline.

Features:

- Node selector covering the six Media EQ nodes (`Eq0Media`, `EQ74Media`, `EQ75Media`, `EQ76Media`, `EQ77Media`, `EQ80Media`).
- Mode selector `0 · 标准` / `1 · BASS`, with shared vs split block badges and a per-node block-map note.
- Draggable band handles directly on the SVG response curve — horizontal drag changes frequency, vertical drag changes gain, scroll over a handle changes Q.
- Ableton-style filter type icon strip (HP / LP / Bell / Hi shelf / Lo shelf / Notch), mapped to the firmware `iir_type` values.
- Stock reference curve overlay (muted dashed line) so the user can see what they are deviating from.
- Collapsed 12-band detail table below the graph for precise numeric entry.
- Global gain slider.
- Patch JSON output in the exact format `stream_tool.py` expects, with a copy button and a reset-to-stock button.
- No remote resources, no binary data, no `100vh` / `height: 100%`.

Validated round-trip: a page-emitted patch for `EQ74Media` mode 0 band 0 (gain 4.6 → 5.1) applied to a copy of stock `stream.bin` changed exactly 1 byte at `0x2520`; `stream_tool.py verify` passed and the original stock `stream.bin` was untouched. Real Chromium and jsdom interaction tests passed with no console errors.

Sample patch emitted by the page: `tests/eq_playground_sample_patch.json`.

The response curve is approximate — the firmware's actual biquad implementation differs slightly, especially for the advanced high-pass / low-pass types. It is accurate enough for tuning decisions, but the real speaker is the final judge.

## Flash environment

Flashing requires **Linux** (or WSL2 with USB passthrough). Plain Windows cannot do it:

- Windows binds the speaker to `usbser.sys` → shows up as COM3 (CDC-ACM), and `usbser.sys` will not pass the raw vendor control transfer needed to trigger UBOOT.
- Even after UBOOT triggers, the device enumerates as SCSI (`4c4a:3442`, `UBOOT1.00`) — Windows sees it as a fake disk, but `jluboottool.py` needs `/dev/sgN`, which is Linux-only.

Proven setup (used for the original 2 MB dump):

- Windows 11 host
- WSL2 with Arch
- `usbipd-win` 5.3.0 to share the USB device into WSL
- `vhci-hcd` kernel module loaded as root inside WSL
- Then `/dev/sgN` appears and `jluboottool.py --device /dev/sgN ...` works

Bare Linux also works directly (usbfs + `/dev/sgN`), with no passthrough needed.

Machines available:

- `misaki` — the Windows VM used for the original dump (was offline at last check)
- `morfonica` — alternative Windows VM, available

## What has been verified and what has not

**Verified offline (byte-for-byte, in software):**

1. Patch JSON → `stream.bin` edit → byte-level diff matches exactly what was intended.
2. Edited `stream.bin` → full 2 MB image → decrypt → unpack → the `stream.bin` inside comes back byte-identical.
3. Full image → 4 KiB sector extraction → the sector hashes match the intended values.
4. `stream_tool.py verify` re-parses the edited file and confirms descriptor table, section boundaries, and stored CRC are unchanged.

**Not verified yet (requires the speaker connected and explicit user approval):**

1. The UBOOT flash write actually succeeding on the real chip.
2. The speaker rebooting and still booting normally after the write.
3. The changed EQ actually being audible / audible in the way expected.
4. The speaker's buttons, Bluetooth, charge path, etc. all still working after a partial sector write.

**Proposed real end-to-end test (once the speaker is connected and approved):**

1. Connect the speaker, trigger UBOOT, read back the two target sectors as a baseline.
2. Write only those two 4 KiB sectors from the POC image.
3. Read them back and SHA256-compare against the POC image.
4. Reboot into normal mode and check it boots.
5. Listen and confirm the EQ change did what was intended.

## Next steps

1. The user tunes the speaker themselves using `tools/eq_playground.html`, copies the patch JSON, and sends it back.
2. Run `tools/build_tuning.py` on that JSON to produce the artifacts.
3. Connect the speaker, get explicit approval, and run the real end-to-end flash test described above.
4. Prepare / verify the hardware `0x16EF` USB_KEY recovery path before any flash.

## Proof-of-concept artifacts

A minimal BASS-only proof-of-concept patch was created to prove the whole offline workflow. It changes one EQ band in BASS mode only:

- Patch JSON: `tests/bass_poc_patch.json`
- Edited `stream.bin`: `tests/bass_poc_stream.bin`
- Full-image output: `builds/xiaomi_sound_party_bass_poc.bin`
- Changed sectors and `jluboottool` command list: `tests/bass_poc_sectors/`

The patch changes `EQ76Media` mode 1 / band 4 from +4.0 dB to +4.5 dB. It is intentionally small and reversible; it is not a final tuning choice.

Diff summary:

- edited `stream.bin`: 1 changed byte at `0x2880`
- full image: 10 changed bytes in total
- changed 4 KiB sectors: 2 (`0x119000` and `0x11b000`)
- sector `0x119000`: 9 changed bytes (the `stream.bin` resource header CRCs)
- sector `0x11b000`: 1 changed byte (the actual tuning value)

The full image round-trips through the JieLi unpacker and yields the same edited `stream.bin`.

Reproducible with the one-command build path:

```bash
python3 tools/build_tuning.py tests/bass_poc_patch.json --name bass_poc
```

## Safety status

- No firmware write has been performed.
- No driver replacement, erase, or UBOOT trigger has been performed beyond the earlier read-only dump session.
- The stock 2 MB dump is preserved and hash-verified (`bddb5ec7…71f5550`).
- All verification so far is offline / in software; nothing has been written to the speaker.
- The speaker is currently disconnected; offline work only.
- Any future flash or destructive operation requires explicit user approval and a verified hardware recovery path.
