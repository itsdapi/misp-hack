# Live DSP Tuning over USB CDC

The stock firmware exposes a JieLi `cfg_tool` / `effects_adj` channel over the normal-mode USB CDC port (`3654:4655`). Live updates are RAM-only: they persist until a mode switch or reboot, which reloads parameters from flash. Send stock values to restore.

## Framing

```text
TX/RX: 5A AA A5 | CRC16 LE | L u16 LE | T | SQ | payload
CRC16: CRC-16/CCITT, poly 0x1021, init 0x0000, over bytes from L through payload
L   : 2 + len(payload)  (covers T, SQ, payload)
T   : 0x21 for both new_cfg_tool and effects_adj requests
SQ  : sequence byte, echoed in the reply
```

Replies use `T=0x00`, echo `SQ`, and carry `OK`, `ER`, or a payload.

## Device probe and file channel

`QUERY_BASIC_INFO 0x400` returns:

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

The file channel is read-only and returns two files:

- file id 1 (`stream.bin`): 19,689 bytes, SHA-256 `a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5`
- file id 0 (`cfg_tool.bin`): 565 bytes, SHA-256 `9606837d6bb378048fa34ab16542100d6b7cd7e21b3a6bb02c995a93dc0ae2ca`

## effects_adj Commands

`EFF_ONLINE_CMD 0x507` advertises these UUIDs:

```text
0xdbf5, 0xa4e1, 0x74e3, 0xd06d, 0x88e5, 0xb0d5, 0xa248, 0xda15,
0x737b, 0x4250, 0x4731, 0x1b2a, 0x74cb, 0xa904, 0x2a10, 0xfb00,
0xb7c4, 0xe955
```

Media nodes: `0x737b` EQ, `0xa904` gain, `0xb0d5` VBass, `0x88e5` stereo widener, `0x1b2a` harmonic exciter, `0x4731` Dynamic EQ, `0x74cb` MDRC, `0xa4e1` EffectDev, `0xb7c4` noise gate, `0x74e3` volume, `0xa248` energy detector.

Parameter update payload:

```text
cmd   u32 = EFF_ADJ_CMD 0x500
uuid  u16 = node UUID
rsv   u16 = 0
name  char[16]
type  u32 = EQ subcommand (EQ only)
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
| `EQ_TAB_CMD` | `0xB` | full coefficient table (untested) |

Studio sends each EQ as two consecutive single-node frames: a `0x9` header (bypass, global gain, count 12) and a `0xA` frame with all 12 records in slot order. Neither frame participates in a merge. Legacy projects missing `is_bypass` skip that EQ with a warning. See [EQ measurements](eq-tail-analysis.md) for the measured result of this sequence.

## Merge Update (`EFF_NODE_MERGE_UPDATE`)

Setting top-level `reserve = 1` (`EFF_NODE_MERGE_UPDATE` = BIT(0)) packs multiple node updates into one frame:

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

Each single-band EQ record is 42 bytes on the wire. Merge replies `OK` even when an individual inner record is invalid; per-record errors are not reported, so host-side validation is required.

Measured capacity (bands 0–9; the online EQ cache defaults to 10 slots; Studio Preview does not use merge for EQ):

| Records | Payload | Frame |
|---:|---:|---:|
| 2 | 92 B | 101 B |
| 10 | 428 B | 437 B |
| 30 | 1268 B | 1277 B |
| 60 | 2528 B | 2537 B |
| 96 | 4040 B | 4049 B |

`max_buffer_size` is 4118 and 96 records were accepted. Practical chunk size: 60 records (~2537 bytes) per frame.

## Live Readback

- `EFF_FORM_CMD 0x506` works for volume: querying `Vol_BtmMusic` (`0x74e3`) returns `05 00 03 00 00 00` (len=5, type=u32, value=3).
- `EFF_FORM_CMD` for EQ (`0x737b`) returns `ER`; only volume and bass/treble are handled, so there is no generic EQ GET in the stock protocol.
- `EFF_ONLINE_CMD 0x507` returns the supported UUID list.
- The firmware's internal online cache is not readable from the host. Host tooling tracks a local shadow state for EQ and re-sends the overlay after mode switches.

## Mode Behavior and RAM Lifetime

- Live updates are RAM-only; a reboot resets them.
- Switching modes (Standard ↔ BASS) reloads node parameters from flash and discards the live overlay, for both shared (`EQ77Media`) and per-mode (`EQ75Media`) nodes.
- The live EQ command has no `mode_index` field; it targets the active runtime node only.

### USB Mode Notification

`EFF_MODE_CMD = 0x502` uses a packed little-endian payload `<IHHH>`: command, pipeline UUID, mode count, mode index. The stock Media pipeline is `0x1408` with two modes (0 = Standard, 1 = BASS). The device acknowledges the notification, but the reference `eff_mode_switch()` only logs the fields, so an ACK establishes only receipt, not a hardware mode change or DSP reload.

## Why Studio Sends All 12 Records

Full 12-record synchronization keeps the measured response stable across playback stop and restart (−0.004 dB midrange in the EQ77 test). Partial single-segment edits are not reliable, and the default online cache has only 10 records, so tail slots 10 and 11 must only be written after a full 12-record sync.

## Toolkit

`tools/cfg_tool_probe.py ports` lists matching serial ports; `probe` selects the port automatically when there is one match. `--hexdump` prints framed messages. Close other applications using the port first.
