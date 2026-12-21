# Live Tuning Studio — Sketch Architecture

Status: concept / architecture sketch based on verified live-tuning behavior on
Xiaomi Sound Party (MDZ-39-DB, JieLi JL701N / BR28).

## Goal

A local application to:
1. Connect to the speaker over USB CDC in APP mode (`3654:4655`).
2. Read the stock/config baseline from `stream.bin` / `cfg_tool.bin`.
3. Live-tune the active DSP chain in RAM and hear changes immediately.
4. Keep a clear picture of the two-branch Media signal flow and which nodes
   affect which frequency region.
5. Export a patch for persistent flashing separately — live preview never writes
   flash.

## Core facts from protocol testing

- Frame format: `5A AA A5 | CRC16 LE | L u16 LE | T=0x21 | SQ | payload`.
- Replies: `T=0x00`, echoed `SQ`, `OK` / `ER` / payload.
- Allowed operations for the studio:
  - Read-only: `QUERY_BASIC_INFO 0x400`, `QUERY_FILE_SIZE 0x0B`,
    `QUERY_FILE_CONTENT 0x0C`, `READ_ADDR_RANGE 0x27`,
    `EFF_ONLINE_CMD 0x507`, `EFF_FORM_CMD 0x506`.
  - Live RAM: `EFF_ADJ_CMD 0x500`.
  - Hard deny: `0x22` prepare write, `0x24` erase, `0x25` write,
    `0x26` enter upgrade, `0x505` CPU reset.
- Live updates are **RAM-only**:
  - Mode switch resets live changes (shared and per-mode nodes alike).
  - Reboot resets live changes.
  - Only the currently active mode/runtime node is addressed; there is no mode
    field in the live frame.
- EQ live readback is not exposed (`EFF_FORM_CMD` returns `ER` for EQ); volume
  readback works. The studio therefore keeps a local baseline + live overlay.
- Merge updates (`reserve = EFF_NODE_MERGE_UPDATE = 1`) work; safe tested frame
  up to 4049 bytes (96 records), recommended studio chunk size 60 records /
  ~2537 bytes.
- Non-EQ live nodes confirmed: Gain, StereoWide, VBass, Harmonic, DynamicEQ.
  EffectDev is opaque/untested; MDRC enable was not clearly audible and skipped.

## High-level architecture

```text
┌─────────────────────────────────────────────────────────────┐
│                        Browser UI                           │
│  Flow map / EQ bands / global gain / bypass / non-EQ panels │
│  status badges: pending / applied / error / stale overlay   │
└──────────────────────────────┬──────────────────────────────┘
                               │ WebSocket / local HTTP (JSON)
┌──────────────────────────────▼──────────────────────────────┐
│                    Python Studio Backend                    │
│  ┌───────────────┐  ┌───────────────┐  ┌────────────────┐   │
│  │ Serial/CDFrame │  │  State Model  │  │ Patch/Export   │   │
│  │ owner + CRC16  │  │ baseline +    │  │ emit patch JSON│   │
│  │ SQ / timeout   │  │ live overlay  │  │ + flash tools  │   │
│  └───────────────┘  └───────────────┘  └────────────────┘   │
└──────────────────────────────┬──────────────────────────────┘
                               │ USB CDC (COM3 / ttyACM0)
┌──────────────────────────────▼──────────────────────────────┐
│             Xiaomi Sound Party firmware (RAM)               │
│  eq0 -> splitter -> high branch / low branch -> output      │
└─────────────────────────────────────────────────────────────┘
```

## Components

### 1. Serial / frame transport layer

- Single owner of the serial port (prefer native OS serial, e.g. pyserial).
- Open/probe/reconnect lifecycle; handle USB disappear/re-enumerate.
- Frame encoder/decoder:
  - CRC16 poly `0x1021`, init `0x0000`, over `L..payload`.
  - 16-bit `L = 2 + len(payload)`, `T=0x21`, monotonic `SQ`.
  - Parse buffered replies; validate CRC; match `SQ`.
- Strict operation allowlist in code; reject anything outside the allowed set
  before serial write.
- Hex TX/RX log ring buffer for UI debug and issue reports.
- Timeout/error handling: one in-flight request, bounded retries; `ER` surfaces
  to UI; never retry flash/unsafe ops.

### 2. Device adoption / baseline loader

1. Connect and `QUERY_BASIC_INFO 0x400` → show SDK/device info and `LIVE`.
2. Read `cfg_tool.bin` (file 0) and `stream.bin` (file 1), verify sizes and
   SHA256 against known stock or user-provided dump.
3. Parse `stream.bin` with `tools/stream_tool.py`:
   - node graph / branches,
   - descriptors, shared vs per-mode flags,
   - stock band values, global gain, bypass, non-EQ block structures.
4. Build baseline model per mode (Standard = 0, BASS = 1). Since active mode is
   not queryable from the protocol, treat the baseline as "current active mode
   uses the mode's stock values" and reapply overlay explicitly after user
   reports/switches mode.

### 3. State model

```text
Baseline:
  mode_values[mode][node][control] = stock values from stream.bin

Live session overlay:
  active_mode_guess / user_selected_mode
  changes: map[(node, control)] -> desired value
  transport_status: applied / pending / error
  stale_since_mode_switch: bool
```

Rules:
- User edits update `changes`; engine computes minimal delta frames.
- `Reset node` / `Reset all` sets desired values back to baseline and sends
  restore frames.
- On mode switch or reconnect: mark overlay **stale** (not deleted). Offer
  "Reapply live session" to send the overlay to the newly active mode, or clear.
- Keep optional per-mode virtual patches for saving/persistent-flash export,
  but only one mode is live at a time.

### 4. Update engine

- Coalesce/debounce slider input (e.g. 30–60 ms); ensure one request in flight.
- Send changes either as:
  - single-band `EQ_SEG_CMD 0x7`, or
  - batched `EFF_ADJ_CMD` merge packet (`reserve=1`) with <= 60 records per
    frame (~2.5 KB) for safety; allow up to 96 records/4049 B if needed.
- Support EQ:
  - per-band: `index`, `iir_type`, `freq`, `gain_db`, `q`,
  - node: global gain `0x8`, bypass `0x2`, multi-segment `0xA` (and later
    `EQ_SPECIAL_CMD 0x9` / `EQ_TAB_CMD 0xB` after verification).
- Support non-EQ blocks via UUID + native struct:
  - Gain `0xa904`, StereoWide `0x88e5`, VBass `0xb0d5`,
    Harmonic `0x1b2a`, DynamicEQ `0x4731`.
  - Validate/clamp values before send; offer conservative bounds; keep
    Stock snapshot for one-click restore.
- EffectDev `0xa4e1` and MDRC `0x74cb` initially read-only/hidden or
  advanced/experimental due to opaque parameters.
- Track replies; only mark applied after `OK`. Log exact TX/RX hex.

### 5. UI

- Main view: the signal-flow map (from `tools/eq_playground.html`):
  - Input → Eq0Media → splitter →
    - Main/High: DynamicEQ → EQ74 → EffectDev1 → EQ75
    - Low/Bass: VBass → DynamicM → EQ76 → EQ80 → EffectDev2 → EQ77
    → merge → output.
  - Editable nodes highlighted; bypassed nodes dimmed; branch frequency hints.
- Node editor:
  - 12-band table (index/type/freq/gain/Q) with drag or numeric inputs.
  - Global gain, bypass, per-band/reset controls.
  - Non-EQ parameter panels for verified nodes.
  - Status chips per control: `pending`, `applied`, `rejected`, `stale`.
- Session controls:
  - Connect/Probe, Read device info, Load/verify baseline.
  - Reapply overlay, Undo/reset node, Reset all to stock.
  - Mode-switch reminder + "Reapply live session" button.
  - Save/load session JSON; export patch JSON.

### 6. Persistence / flashing boundary

- Live studio writes **RAM only**.
- Export path:
  1. Serialize current desired changes as existing patch JSON (`set_eq_band`,
     `set_eq_global`, `set_gain`, etc. as supported by `tools/stream_tool.py`).
  2. Offline `tools/build_tuning.py` → patched `stream.bin`, full image,
     sector manifest.
  3. Optional explicit flash via `tools/flash_tuning.ps1` — separate confirmation
     UI; never automatic from live session.
- Live session changes cannot persist across mode switch/reboot without flash.

### 7. Safety design

- Hard allowlist of operations; no flash opcodes in live UI.
- Validate ranges: EQ freq ~20–22000 Hz, gain commercial bounds, Q bounds, etc.
- Always keep baseline snapshot; restore all before disconnect/on user request.
- Prefer reducing/restoring values first; mark unknown/opaque blocks
  (EffectDev, MDRC) as advanced with warnings.
- Never send `0x22/0x24/0x25/0x26/0x505`.
- Handle USB errors without retry loops; stop and report if device disappears
  or appears as UBOOT/mass storage.

## Suggested implementation phases

### Phase 0 — Transport + probe
- Python serial backend, frame codec, `--hexdump` equivalent, allowlist.
- Probe + read `cfg_tool.bin` / `stream.bin`, verify hashes.
- Connect to existing `tools/eq_playground.html` flow map UI.

### Phase 1 — EQ live MVP
- Baseline parser using `stream_tool.py`.
- Load flow map + six EQ nodes/modes from stock baseline.
- Single-band EQ live updates, coalesced slider updates, OK/ER status, node and
  all reset, local shadow state.
- Mode-switch stale/reapply flow.

### Phase 2 — Whole-EQ + batching
- Global gain / bypass commands; optionally `EQ_SPECIAL_SEG_CMD`.
- Merge batching up to 60 records/frame; measure latency; restore-all via merge.
- Export patch JSON → build tool integration.

### Phase 3 — Non-EQ nodes
- Gain, VBass, StereoWide, Harmonic, DynamicEQ native block editors with
  validation and stock snapshots.
- Optional advanced raw editor for unknown nodes with strict warnings.

### Phase 4 — Persistent flash path
- Separate explicit build/flash screen using existing verified sector flow and
  confirmation; keep recovery reminders.

### Open questions / future protocol checks

- Exact max merge frame boundary beyond 96 records (4118 reported limit).
- Bands 10–11 (HP/LP extremes) live cache sizing (default seg_num 10).
- `EQ_SPECIAL_CMD 0x9` and `EQ_TAB_CMD 0xB` whole-node behavior.
- EffectDev parameter semantics and safe ranges.
- Any host-exposed readback for EQ; otherwise local overlay remains source of
  truth.
- Mode detection: no serial notification observed on mode switch; use explicit
  user action / reapply workflow for now.
