# Live DSP tuning over USB CDC

The stock firmware exposes a working JieLi visual-branch `cfg_tool` / `effects_adj`
channel over the normal-mode USB CDC port (`3654:4655`, Windows COM3 / Linux
`/dev/ttyACM0`). All tests below were read-only or RAM-only live updates; no
flash writes or reset/upgrade commands were sent. Every live change was restored
to its stock value.

## Framing

```text
TX/RX: 5A AA A5 | CRC16 LE | L u16 LE | T | SQ | payload
CRC16: CRC-16/CCITT, poly 0x1021, init 0x0000, over bytes from L through payload
L   : 2 + len(payload)  (covers T, SQ, payload)
T   : 0x21 for both new_cfg_tool and effects_adj requests
SQ  : sequence byte, echoed in the reply
```

Device replies use `T=0x00`, echo `SQ`, and carry either `OK`, `ER`, or the
operation-specific payload. `tools/cfg_tool_probe.py` (commit `443c0c6`) was
used for probing, file reads, and single-band EQ updates; scratch scripts were
used for the other live commands.

## Device probe / file channel

`QUERY_BASIC_INFO 0x400`:

```text
TX: 5a aa a5 f2 86 06 00 21 01 00 04 00 00
RX: 5a aa a5 dd c5 68 00 00 01 00 00 1a ae a5 b3 0e 22 ... 16 10 01 00
```

Decoded report from the stock speaker:

```json
{
  "protocolVer": 0,
  "sdkName": "jl701n_V100-@20250212-$33cdc64c",
  "pid": "JL701N",
  "vid": "0.01",
  "max_buffer_size": 4118,
  "support_node_merge": 1,
  "comm_type": "0x0"
}
```

File channel verified read-only:

- file id 1 (`stream.bin`): **19689 bytes**, SHA256
  `a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5`
  (exact stock match).
- file id 0 (`cfg_tool.bin`): **565 bytes**, SHA256
  `9606837d6bb378048fa34ab16542100d6b7cd7e21b3a6bb02c995a93dc0ae2ca`
  (exact stock match).

## effects_adj commands used/confirmed

UUIDs advertised by `EFF_ONLINE_CMD 0x507`:

```text
0xdbf5, 0xa4e1, 0x74e3, 0xd06d, 0x88e5, 0xb0d5, 0xa248, 0xda15,
0x737b, 0x4250, 0x4731, 0x1b2a, 0x74cb, 0xa904, 0x2a10, 0xfb00,
0xb7c4, 0xe955
```

Relevant Media nodes: `0x737b` EQ, `0xa904` gain, `0xb0d5` VBass,
`0x88e5` stereo widener, `0x1b2a` harmonic exciter, `0x4731` Dynamic EQ,
`0x74cb` MDRC, `0xa4e1` EffectDev, `0xb7c4` noise gate, `0x74e3` volume.

Live EQ update frame payload:

```text
cmd   u32 = EFF_ADJ_CMD 0x500
uuid  u16 = NODE_UUID_EQ 0x737b
rsv   u16 = 0
name  char[16]
type  u32 = EQ subcommand
param ...
```

EQ subcommands:

| Command | Value | Payload after `type` |
|---|---:|---|
| `EQ_IS_BYPASS_CMD` | `0x2` | `int is_bypass` |
| `EQ_SEG_NUM_CMD` | `0x3` | `int seg_num` |
| `EQ_SEG_CMD` | `0x7` | one `eq_seg_info` (16 B) |
| `EQ_GLOBAL_GAIN_CMD` | `0x8` | `float global_gain` |
| `EQ_SPECIAL_CMD` | `0x9` | `int bypass, float global_gain, int seg_num` |
| `EQ_SPECIAL_SEG_CMD` | `0xA` | array of `eq_seg_info` (16 B each) |
| `EQ_TAB_CMD` | `0xB` | full coefficient table (not tested) |

Studio sends each EQ as two consecutive single-node frames. The `0x9`
header sets bypass, global gain and count (12). The `0xA` frame carries
all 12 records in slot order. Neither frame participates in a merge.
Legacy projects missing `is_bypass` skip that EQ with a warning.

See [acoustic measurements](eq-tail-analysis.md) for the results and
limits of this sequence. The individual commands below are protocol examples.
`EQ_GLOBAL_GAIN_CMD` example (`EQ77Media` +17.7 dB → 0 dB, audible bass drop):

```text
TX: 5a aa a5 0e 5a 22 00 21 62 00 05 00 00 7b 73 00 00 45 51 37 37 4d 65 64 69 61 00 00 00 00 00 00 00 08 00 00 00 00 00 00 00
RX: 5a aa a5 f7 17 04 00 00 62 4f 4b   # OK
```

`EQ_IS_BYPASS_CMD` example (`EQ77Media` bypass 1):

```text
TX: 5a aa a5 6d a1 22 00 21 64 00 05 00 00 7b 73 00 00 45 51 37 37 4d 65 64 69 61 00 00 00 00 00 00 00 02 00 00 00 01 00 00 00
RX: 5a aa a5 57 a5 04 00 00 64 4f 4b   # OK
```

`EQ_SPECIAL_SEG_CMD` example (`EQ77Media` bands 0–3 set to -24 dB in one frame):

```text
TX: 5a aa a5 ae d9 5e 00 21 66 00 05 00 00 7b 73 00 00 45 51 37 37 4d 65 64 69 61 00 00 00 00 00 00 00 0a 00 00 00 00 00 02 00 96 00 00 00 00 00 c0 c1 00 00 c0 3f 01 00 02 00 c8 00 00 00 00 00 c0 c1 00 00 00 40 02 00 02 00 64 00 00 00 00 00 c0 c1 00 00 20 40 03 00 02 00 ea 00 00 00 00 00 c0 c1 00 00 80 40
RX: 5a aa a5 37 cb 04 00 00 66 4f 4b   # OK
```

## Merge update (`EFF_NODE_MERGE_UPDATE`)

`EFF_ADJ_CMD` with top-level `reserve = 1` (`EFF_NODE_MERGE_UPDATE` = BIT(0))
processes multiple node updates in one frame. Layout:

```text
cmd     u32 = 0x500
uuid    u16 (ignored by merge path)
reserve u16 = 1 (EFF_NODE_MERGE_UPDATE)
repeat:
  len       u16 = length of inner eff_struct (uuid + reserve + data)
  eff_struct:
    uuid    u16
    reserve u16 = 0
    data       char name[16] + u32 EQ type + payload
```

Each single-band EQ record is 42 bytes on the wire. Merge replies `OK`.
The merge path returns `OK` even if an individual inner record is invalid;
per-record errors are not reported, so host-side validation is required.

Scaling test results for the legacy `0x7` merge path (bands 0–9 only; bands
10–11 are HP/LP extremes and the initial online EQ cache defaults to 10 slots;
formal Studio EQ Preview does not use merge for EQ):

| Records | Payload | Frame | Audible result |
|---:|---:|---:|---|
| 2 | 92 B | 101 B | both high + low cuts heard |
| 10 | 428 B | 437 B | bass cut heard |
| 30 | 1268 B | 1277 B | bass cut heard |
| 60 | 2528 B | 2537 B | bass cut heard |
| 96 | 4040 B | 4049 B | last-record marker heard |

Reported `max_buffer_size` is 4118; 4049 bytes (96 records) tested successfully.
Practical chunk size: **60 records / ~2537 bytes per frame**.

2-record merge example:

```text
TX: 5a aa a5 1e 1c 5e 00 21 55 00 05 00 00 00 00 01 00 28 00 7b 73 00 00 45 51 37 35 4d 65 64 69 61 00 00 00 00 00 00 00 07 00 00 00 08 00 02 00 b2 1e 00 00 00 00 c0 c1 33 33 33 3f 28 00 7b 73 00 00 45 51 37 37 4d 65 64 69 61 00 00 00 00 00 00 00 07 00 00 00 09 00 04 00 e8 03 00 00 00 00 c0 c1 f4 fd 34 3f
RX: 5a aa a5 c2 57 04 00 00 55 4f 4b   # OK
```

## Live readback

- `EFF_FORM_CMD 0x506` works for **volume**: querying `Vol_BtmMusic` (uuid
  `0x74e3`) returned `05 00 03 00 00 00` (len=5, type=u32, value=3).
- `EFF_FORM_CMD` for EQ (`EQ77Media`, uuid `0x737b`) returns **`ER`**.
  Firmware `form_node_get_parm()` only handles volume and bass/treble nodes;
  there is no generic EQ GET command in the stock protocol.
- `EFF_ONLINE_CMD 0x507` returns the supported online-adjust UUID list.
- `get_eff_online_param()` exists in firmware as an internal cache, not a host
  query command. Host-side tooling therefore needs to track local shadow state
  for EQ and re-send the overlay after mode switches.

## Mode behavior and RAM lifetime

- Live updates are RAM-only.
- Switching modes (Standard ↔ BASS) reloads node parameters from flash and
  discards the live overlay. Both **shared** (`EQ77Media`) and **per-mode**
  (`EQ75Media`) nodes behaved identically: cut disappeared after one mode
  switch and did not return after switching back.
- Live updates target only the currently active runtime node; there is no
  `mode_index` field in the live EQ command.
- A reboot also resets live RAM edits.
- Shared vs per-mode only affects how `stream.bin` stores parameters, not live
  persistence.

### USB mode notification

The [JL701N SDK header](https://gitlab.zh-jieli.com/JL-Studio/SoundBox/701N/JL701N_SoundBox_1.0.0/-/raw/a72c3562262c3893b48a8fd136a215a31d9d842f/SDK/interface/media/effects/effects_adj.h) defines `EFF_MODE_CMD = 0x502`.
The packed payload is little-endian `<IHHH` (command, pipeline UUID, mode count,
mode index). The stock Media pipeline is `0x1408` with two modes.

On 2026-12-31, `jl701n_V100-@20250212-$33cdc64c` acknowledged both USB CDC
notifications five seconds apart. Frames include the transport header.

| Requested mode | TX | Reply |
|---|---|---|
| BASS | `5a aa a5 a9 2c 0c 00 21 02 02 05 00 00 08 14 02 00 01 00` | SQ 2, OK |
| Standard | `5a aa a5 d1 c7 0c 00 21 03 02 05 00 00 08 14 02 00 00 00` | SQ 3, OK |

The reference `eff_mode_switch()` only logs the fields and the dispatcher returns
success. An ACK alone establishes neither a hardware mode change nor a reload
of the stored DSP configuration. Keep this separate from the physical button test.

## Why Studio sends all 12 records

An early partial EQ77 edit survived a serial reconnect but lost about
17.7 dB in the midrange after playback restarted. Full synchronization
avoided that loss in the [EQ77 test](eq-tail-analysis.md).

<details>
<summary>Legacy single-band and ten-record tests</summary>

### EQ77 segment count and update order (2026-12-31)

The stock sample has 23 EQ descriptors pointing to 18 distinct blocks.
The last two slots hold higher-order HP/LP filters. The initial online
cache has only ten slots. Avoid addressing slots 10 and 11 directly in it.

Measured only EQ77Media (same stock configuration for both modes, 45 Hz HP
and 4 kHz LP). The speaker and microphone stayed under the same cover.
Windows volume 44.9%, ffplay 30, 30 Hz to 12 kHz sweep at -30 dBFS, Rubix IN 2.
After two physical button toggles the 50 Hz to 11 kHz baseline returned within
0.18 dB median absolute difference. The mode LED was obscured.

| Run in chronological order | Update | 50 Hz | 3 kHz | 4 kHz |
|---|---|---:|---:|---:|
| First | Stock gain and slots 0–9 individually without count | +0.81 | -0.01 | +0.03 |
| First | Count 10 alone | -1.27 | +0.01 | +0.02 |
| First | Stock gain, count 10, merged slots 0–9 | +3.50 | +10.45 | -1.22 |
| Second | Stock gain, merged slots 0–9 without count | -0.12 | -0.02 | -0.02 |
| Second | Stock gain, count 10, individual slots 0–9 | +2.68 | +10.95 | -1.33 |

Values are tracked sweep level changes in dB from the immediately preceding
measurement at the nearest sampled frequency. The first two separate steps
in run one had median absolute changes of 0.04 and 0.03 dB over 50 Hz to
11 kHz. In run two the no-count merge gave 0.03 dB. The two count-then-update
curves correlated at 0.991 over 2.5–4.5 kHz. Local measurements are in
`builds/sweep/eq77_isolation.csv` (ignored by Git). No Flash writes.

The large changes followed coefficient updates after count 10 with either
transport. The runs were sequential and cannot establish internal filter
state or absolute phase. The following tests checked what happened when
the host omitted the count.

### Live edits without a segment count (2026-12-31)

A later double button press left the EQ77 10-slot response essentially
unchanged (0.10 dB median absolute difference from the previous test).
The LED was obscured. Verify the baseline acoustically after switching.
For this run the user power-cycled the speaker and we took a new baseline.

With no segment-count commands, changing EQ77's 150 Hz bell from -2.5 to
-5.5 dB gave a median -2.91 dB change at 145–155 Hz. Restoring the stock
value brought that band within 0.04 dB of baseline. Then all six Media EQs
received standard-mode stock global gains and a merged frame of 60 ordinary
slots. Across 554 usable points from 50 Hz to 11 kHz the median absolute
difference from boot was 0.030 dB (95th percentile 0.152 dB). At 2.5–4.5 kHz
the median was 0.010 dB. Data: local `builds/sweep/eq_no_count_validation.csv`.

The physical mode was unconfirmed. This tests magnitude response with
EQ-only updates, not phase equivalence, other DSP modules, or editing the
two tail filters. No Flash writes were performed.

### EQ77 after a Core Audio stop and restart (2027-01-01)

The 80% and 100% trials used Bluetooth playback in Standard mode and
Rubix24 input 2. In both, EQ77 slot 0 at 150 Hz changed from −2.5 to
−5.5 dB without a count command. Both showed a large midrange loss on
restart. The 100% trial below also tested a serial reconnect with
uninterrupted audio. B0 is the unedited baseline for this trial.

| State, relative to the new B0 (dB) | 145–155 Hz | 500–2000 Hz | 3700–4300 Hz |
|---|---:|---:|---:|
| 150 Hz marker | −3.00 | −0.05 | −0.14 |
| Serial port closed for 2 s and reopened, audio still running | −3.01 | −0.06 | −0.15 |
| Output stopped for 5 s and restarted | −19.69 | −17.66 | +4.24 |
| Slot 0 restored and output reopened | −16.84 | −17.60 | +4.26 |
| Stock global gain restored | +0.93 | +0.08 | +8.39 |
| All ten ordinary slots also restored | 0.00 | 0.00 | +8.60 |

Closing the serial handle and querying basic info again preserved the marker
in this run. The large change followed the playback interruption for a second
time. This control did not involve physically disconnecting USB. Files are
under `builds/sweep/mac100/B_20270101_105621/`, including `events.log`,
`B_deltas.csv`, `fit.csv` and the channel 2 WAVs.

After unplugging the speaker USB, power cycling and returning to Standard,
three interrupted captures were discarded. With a replacement hub, three
complete Bluetooth-only ffplay captures at volume 100 peaked at −4.7, −4.8
and −5.1 dBFS. Compared with the pointwise median of the three initial
ffplay sweeps, the signed median differences at 3.7–4.3 kHz were −0.92,
−1.21 and −1.23 dB. At 145–155 Hz they were +0.28, +0.15 and −0.09 dB.
The +8.60 dB anomaly was gone, but the original response was not reproduced
exactly. The 6–9 kHz differences varied from −2.02 to −0.36 dB. Keep the
post-restart captures separate from the pre-restart fit. See
`builds/sweep/mac100/recovery_20270101_110958/compare3.csv`.

For the earlier indirect analysis, [eq_tail_compare.py](../tools/eq_tail_compare.py)
compares the two runs and [eq_crossover_check.py](../tools/eq_crossover_check.py)
checks the two-branch amplitude bounds. The direct cutoff tests supersede
those estimates.

### Stop/start control without a new EQ edit

After recovery, two new sweeps used the same 100% Core Audio procedure with
a five-second output stop between them. No serial command was sent. Both
recordings peaked at −4.9 dBFS without clipping. The second had a 14.7 dB
margin over broadband noise in the 2.5–5 kHz band. Data are in
`builds/sweep/mac100/control_20270101_111436/response.csv`.

For this comparison only, subtract the sweep **immediately before the stop**
from the sweep after restart at each frequency, then take the signed median.
The edited 100% run used the post-serial-reopen sweep as its pre-stop reference.

| Run | 145–155 Hz | 500–2000 Hz | 3700–4300 Hz |
|---|---:|---:|---:|
| 80%, marker active | −16.71 | −17.67 | +3.33 |
| 100%, marker active | −16.72 | −17.59 | +4.42 |
| 100%, no new edit | −0.01 | −0.25 | −0.23 |

The large loss did not recur in the control. This supports an interaction
between the live edit and playback restart. The control followed a power
cycle, mode changes and a hub replacement, and does not establish which
firmware state caused the difference.

</details>

## Earlier listening tests

| Node / command | Test | Result |
|---|---|---|
| `EQ75Media` | high cut 7858 Hz -24 dB | clearly heard |
| `EQ77Media` | low shelf 1000 Hz -24 dB | clearly heard |
| `EQ77Media` | high cut 10190 Hz -24 dB | not heard (bass branch has little HF) |
| `Eq0Media` | 10190 Hz -12 dB | accepted `OK`, not heard |
| `EQ74Media` | 14000 Hz +4.6→+3.0 dB | accepted `OK`, not heard (too subtle) |
| `EQ77Media` | EQ global gain +17.7→0 dB | heard bass-branch drop |
| `EQ77Media` | bypass 0→1 | heard click + bass-branch drop |
| `EQ77Media` | `EQ_SPECIAL_SEG_CMD` bands 0–3 -24 dB | heard mid cut while sub/high remained |
| `Gain4Media` (`0xa904`) | -15→-30 dB | heard bass-branch quieter |
| `StereoWide88E51` (`0x88e5`) | bypass 1→0 stock params | heard phase-like effect on single speaker |
| `VBassMedia` (`0xb0d5`) | bypass 1→0 exact stock numbers | heard more bass |
| `HarmonicMedia` (`0x1b2a`) | bypass 1→0, wet_gain 200 | heard much louder/harmonic effect |
| `DynamicMedia` (`0x4731`) | band 0 gain +5→-20 dB | heard less bass |
| `MDRC2Media` (`0x74cb`) | bypass 1→0 stock curves | accepted `OK`, no clear audible difference; skipped |

All live updates were restored to stock; `MDRC2Media` bypass was restored to
`1`. EffectDev (`0xa4e1`) was not live-tested because its 16 parameters are
vendor-specific/opaque. `EQ_TAB_CMD 0xB` remains untested.

## Live-tooling notes

- `python tools/cfg_tool_probe.py ports` lists the Windows serial ports that match the speaker USB ID. `probe` chooses the port automatically when a single match is present.
- Use `--hexdump` to inspect the framed serial messages. Close other applications using the COM port before running the tool.
