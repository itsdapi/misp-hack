# Tooling and offline build path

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
python3 tools/stream_tool.py info reference/unpacked/files/stream.bin
python3 tools/stream_tool.py media reference/unpacked/files/stream.bin
python3 tools/stream_tool.py show reference/unpacked/files/stream.bin EQ74Media --all-modes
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

In-place edits preserve the file size, descriptor table, section boundaries, and stored CRC for both EQ and effect edits.

## Offline build path (one command)

`tools/build_tuning.py` turns a patch JSON into everything needed for a flash, without touching hardware:

```bash
python tools/build_tuning.py <patch.json> --name tuning --stock builds/my-speaker-backup.bin
```

It produces:

| Output | Path |
|---|---|
| Patched `stream.bin` | `builds/tuning/<name>_stream.bin` |
| Full 2 MB image | `builds/tuning/<name>_full.bin` |
| 4 KiB sector files, inspection manifest and Windows flash plan | `builds/tuning/<name>_sectors/` |

It also prints file sizes, SHA-256 hashes, change counts, changed sectors and the `stream.bin` round-trip result. The image layout is derived automatically from the JLFS app/resource entry chain, so international and China backups share the same path; changes must stay inside the parsed resource area and keep the resource structure unchanged. Use a fresh backup from the target speaker for hardware builds. The repository stock dump remains the default for offline builds.

For the bass POC patch, the generated outputs match the manually built artifacts byte-for-byte (same SHA256s), the round-trip check passes, and the stock dump is unchanged.

## Interactive EQ playground

`tools/eq_playground.html` is a self-contained, Ableton EQ Eight–style tuning UI. No server, no build step — open it in any browser and it works offline.

Features:

- Node selector covering the six Media EQ nodes (`Eq0Media`, `EQ74Media`, `EQ75Media`, `EQ76Media`, `EQ77Media`, `EQ80Media`).
- Mode selector `0 · 标准` / `1 · BASS`, with shared vs split block badges and a per-node block-map note.
- Draggable band handles directly on the SVG response curve — horizontal drag changes frequency, vertical drag changes gain, scroll over a handle changes Q.
- Ableton-style filter type icon strip (HP / LP / Bell / Hi shelf / Lo shelf / Notch), mapped to the firmware `iir_type` values.
- Stock reference curve overlay (muted dashed line) showing deviation from stock.
- Collapsed 12-band detail table below the graph for precise numeric entry.
- Global gain slider.
- Patch JSON output in the exact format `stream_tool.py` expects, with a copy button and a reset-to-stock button.
- No remote resources, no binary data, no `100vh` / `height: 100%`.

Round-trip result: a page-emitted patch for `EQ74Media` mode 0 band 0 (gain 4.6 → 5.1) applied to a copy of stock `stream.bin` changes exactly 1 byte at `0x2520`; `stream_tool.py verify` passes and the original stock `stream.bin` is untouched. Chromium and jsdom interaction tests complete with no console errors.

Sample patch emitted by the page: `tests/eq_playground_sample_patch.json` (working artifact; `tests/` is gitignored).

The response curve is approximate; the firmware's actual biquad implementation differs slightly, especially for the advanced high-pass / low-pass types. Hardware playback is the authoritative check of the resulting response.

## Proof-of-concept artifacts

A minimal BASS-only proof-of-concept patch changes one EQ band in BASS mode only. The following working artifacts were produced during validation (`tests/` and `builds/` are gitignored):

- Patch JSON: `tests/bass_poc_patch.json`
- Edited `stream.bin`: `tests/bass_poc_stream.bin`
- Full-image output: `builds/xiaomi_sound_party_bass_poc.bin`
- Changed sector files: `tests/bass_poc_sectors/`

The patch changes `EQ76Media` mode 1 / band 4 from +4.0 dB to +4.5 dB. It is a small reversible test patch, not a tuning baseline.

Diff summary:

- edited `stream.bin`: 1 changed byte at `0x2880`
- full image: 10 changed bytes in total
- changed 4 KiB sectors: 2 (`0x119000` and `0x11b000`)
- sector `0x119000`: 9 changed bytes (the `stream.bin` resource header CRCs)
- sector `0x11b000`: 1 changed byte (the actual tuning value)

The full image round-trips through the JieLi unpacker and yields the same edited `stream.bin`.

Build command:

```bash
python3 tools/build_tuning.py tests/bass_poc_patch.json --name bass_poc
```

