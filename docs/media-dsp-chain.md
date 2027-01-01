# Media DSP Chain and Parameter Blocks

## Media Path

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

A second Media entry starts from the LE Audio source tag and joins the chain at `MIXER7` port 3.

Runtime state:

- `NoiseGateMedia`, `HarmonicMedia`, `StereoWide88E51`, `VBassMedia`, `MDRC1Media` and `MDRC2Media` are bypassed.
- `Gain3Media` is active at -11.0 dB; `Gain4Media` at -15.0 dB.
- `DynamicEQMedia`, `DynamicMedia`, `EffectDev1Media` and `EffectDev2Media` are active; the EffectDev nodes have per-mode parameters.

## Block Offsets

Offsets are byte positions in the reference `stream.bin`. Shared blocks affect both modes. For exact field values use the [offline inspector](stream-format.md#offline-editing).

| Node | Standard | BASS | Bytes |
|---|---|---|---:|
| Eq0Media | 0x2446 | shared | 200 |
| EQ74Media | 0x250e | shared | 200 |
| EQ75Media | 0x25d6 | 0x269e | 200 |
| EQ76Media | 0x2766 | 0x282e | 200 |
| EQ77Media | 0x28f6 | shared | 200 |
| EQ80Media | 0x29be | 0x2a86 | 200 |
| DynamicMedia | 0x2fa7 | 0x307f | 216 |
| DynamicEQMedia | 0x3157 | shared | 216 |
| EffectDev1Media | 0x3299 | 0x32d9 | 64 |
| EffectDev2Media | 0x3319 | 0x3359 | 64 |
| Gain3Media | 0x3399 | shared | 12 |
| Gain4Media | 0x33a5 | shared | 12 |
| VBassMedia | 0x33b1 | shared | 48 |
| HarmonicMedia | 0x2f8f | shared | 24 |
| StereoWide88E51 | 0x327f | shared | 12 |
| NoiseGateMedia | 0x33e1 | shared | 20 |
| MDRC1Media | 0x3960 | shared | 388 |
| MDRC2Media | 0x3ae4 | shared | 388 |
| Vol_BtmMusic | 0x322f | shared | 80 |
| ChannelMeBF8E10 | 0x33f5 | shared | 4 |
| ChannelMeBF8E11 | 0x33f5 | shared | 4 |
| EnergyDete | 0x328b | shared | 14 |

## Runtime EQ Blocks

All runtime EQ blocks are 200 bytes:

```text
f32 global_gain
u8  is_bypass (1 on stock Eq0Media, 0 on the other five Media EQs)
u8  seg_num = 12
u16 0
12 × eq_seg_info:
    u16 index
    u16 iir_type
    u32 freq
    f32 gain
    f32 q
```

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

For types 7 and 8 the gain field holds the [filter order](eq-tail-analysis.md); order 0 disables the filter.

### `Eq0Media`

Shared, `0x2446`, global gain 0.0 dB, bypassed. Ordinary bands are flat and both advanced filters have order 0.

### `EQ74Media`

Shared, `0x250e`, global gain +2.0 dB.

| Band | Type | Freq | Gain or order | Q |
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
| 10 | adv HP | 4000 Hz | order 3 | 0.0 |
| 11 | adv LP | 18000 Hz | off | 0.7 |

### `EQ75Media`

Mode 0 `0x25d6`, mode 1 `0x269e`; both global gain +7.0 dB.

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
| 10 | adv HP 4000 Hz order 2 | same |
| 11 | adv LP 18000 Hz, off | same |

### `EQ76Media`

Mode 0 `0x2766`, mode 1 `0x282e`; both global gain 0.0 dB.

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
| 10 | adv HP 40 Hz order 2 | same |
| 11 | adv LP 4000 Hz order 6 | same |

### `EQ77Media`

Shared, `0x28f6`, global gain +17.7 dB.

| Band | Type | Freq | Gain or order | Q |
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
| 10 | adv HP | 45 Hz | order 3 | 0.0 |
| 11 | adv LP | 4000 Hz | order 2 | 0.0 |

### `EQ80Media`

Mode 0 `0x29be`, mode 1 `0x2a86`; both global gain 0.0 dB.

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
| 10 | adv HP 40 Hz off | same |
| 11 | adv LP 18000 Hz, off | same |

## Runtime Dynamic EQ Blocks

216 bytes:

```text
i32 is_bypass
i32 n_section
4 × 52-byte band records
```

Band record:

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

Shared, `0x3157`, `is_bypass = 0`, `n_section = 2`.

| Band | Freq | Q | Gain | Attack | Release | Threshold | Range2 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 7000 Hz | 0.7 | +2.0 dB | 10 ms | 300 ms | -50.0 | -10.0 |
| 1 | 4700 Hz | 2.8 | +3.5 dB | 10 ms | 300 ms | -50.0 | -10.0 |

### `DynamicMedia`

Mode 0 `0x2fa7`, mode 1 `0x307f`; both `is_bypass = 0`, `n_section = 1`.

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

## Gain Blocks

12 bytes: `i32 is_bypass`, `i32 reverse_phase`, `f32 gain_db`.

- `Gain3Media`: shared `0x3399`, `is_bypass = 0`, -11.0 dB.
- `Gain4Media`: shared `0x33a5`, `is_bypass = 0`, -15.0 dB.

## EffectDev Blocks

`EffectDev1Media` / `EffectDev2Media` use `effect_dev0`, a 64-byte vendor block:

```c
struct user_effect_tool_param {
    int   int_param[8];
    float float_param[8];
};
```

They are active and are the only mode-dependent custom nodes in Media. `EffectDev1Media`: mode 0 `0x3299`, mode 1 `0x32d9`.

```text
mode 0 int_param   = [500, 500, -10000, -9, 200, 160, 300, 650]
mode 0 float_param = [500.0, 700.0, -1500.0, -80.0, -20.0, 15.0, 60.0, -200.0]
mode 1 int_param   = [700, 90, -8000, -500, 230, 100, -500, 650]
mode 1 float_param = [0.0, 20.0, -1500.0, -80.0, -100.0, -50.0, 88800.0, 1200.0]
```

`EffectDev2Media`: mode 0 `0x3319`, mode 1 `0x3359`.

```text
mode 0 int_param   = [600, 100, -10000, -84, 800, -100, 150000, 950]
mode 0 float_param = [100.0, 280.0, -6000.0, -300.0, -500.0, 9.0, 200.0, 200.0]
mode 1 int_param   = [800, -100, -5000, -84, 230, 300, 150000, 8000]
mode 1 float_param = [30.0, 70.0, -2000.0, -100.0, -10.0, -80.0, 60.0, 100.0]
```

## Bypassed Nodes in Media

- `NoiseGateMedia`: `is_bypass = 1`, attack 300 ms, release 5 ms, threshold -90.3 dB.
- `HarmonicMedia`: `is_bypass = 1`, wet high-pass 100 Hz, wet low-pass 20000 Hz, wet gain 50, dry gain 100, exciter type 0.
- `StereoWide88E51`: `is_bypass = 1`, widener 2, intensity 50.
- `VBassMedia`: `is_bypass = 1`, ratio 35, boost 0, fc 50 Hz, keep low freq 1.
- `MDRC1Media` / `MDRC2Media`: `is_bypass = 1`, 2-way crossover 100 Hz / 1000 Hz, order 2.

## Measured EQ Filter Semantics

Acoustic measurements at 44.1 kHz confirm:

| `iir_type` | Behavior |
|---:|---|
| 0 | RBJ high-pass; `q` is a true Q; `gain` ignored |
| 1 | RBJ low-pass; `q` is a true Q; `gain` ignored |
| 2 | RBJ peaking/bell; `q` is a true Q |
| 3 | RBJ high shelf; `q` stores shelf slope S, not Q |
| 4 | RBJ low shelf; `q` stores shelf slope S, not Q |
| 5 | RBJ high shelf; `q` is a true Q |
| 6 | RBJ low shelf; `q` is a true Q |
| 7 | Advanced high-pass; `gain` stores filter order (0 = disabled) |
| 8 | Advanced low-pass; `gain` stores filter order (0 = disabled) |

- Sample rate is 44.1 kHz: a 15 kHz, -18 dB, Q8 bell on `EQ75Media` fits 44.1 kHz at 0.13 dB RMS vs 0.66 dB at 48 kHz.
- Types 0–6 match RBJ models within about 0.1–0.6 dB across cut/boost and Q/S ranges.
- Types 7/8 are 44.1 kHz Butterworth filters of orders 1–6; order 0 disables the filter. See [EQ measurements](eq-tail-analysis.md).

## Stock Bass Roll-off Below 50 Hz

Both modes route bass through the 40 Hz second-order high-pass in `EQ76Media` and the 45 Hz third-order high-pass in `EQ77Media`; `EQ80Media` boosts 50 Hz by 5 dB at Q 3. A separate 50 Hz third-order high-pass at `0x2426` belongs to EQ82 outside the Media graph.

## Tone Path and Other Paths

The tone-normal pipeline has MDRC3 and MDRC4 active with real threshold curves; tones are stored in the `tone_en` resource directory (see [custom-tones.md](custom-tones.md)).

- `CVP` uses `DRCAdvance42501` / `DRCAdvance42502`.
- `PCAudio` and `recorder` use simpler gain / mixer chains.
- `LE_Audio` redirects into the Media chain through the sink/source map.
