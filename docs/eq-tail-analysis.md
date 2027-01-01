# EQ Segments 11 and 12: What They Control

**The two cutoff frequencies and factory orders of EQ77 are confirmed by measurement.** These segments set where the low-frequency branch begins and ends its roll-off; higher orders give steeper slopes.

| Position | Factory EQ77 value | How it was verified |
|---|---|---|
| Segment 11 (high-pass) | 45 Hz, 3rd order | Moved to 50 Hz, the response at 50 Hz dropped 1.17 and 1.24 dB in two runs; the 3rd-order model predicts 1.16 dB |
| Segment 12 (low-pass) | 4000 Hz, 2nd order | Moved to 3800 Hz, the response changed consistently; at 2000 Hz away from the crossover, the 2nd-order model fits best |

The factory order is stored in the `gain_db` field. Changing Q alone from 0 to 1 produced no stable effect, so the original value is kept. Other nodes use different cutoffs and orders; see the factory parameter table below.

## In Studio

- **Preview sends all 12 segments.** With a full EQ77 sync, the midrange stays within −0.004 dB across a 5 s stop and restart of the audio stream.
- **Orders 1–6 are supported; 0 disables the filter.** Studio draws high-pass and low-pass curves using the Butterworth model.
- **A backend experiment with the six EQs alone succeeded.** Moving the EQ77 high-pass from 45 to 50 Hz dropped 49–51 Hz by 0.98 dB; restoring returned to within about 0.2 dB of the starting point.

## Preview vs. Flash

**The frequency response of this EQ77 configuration is essentially identical.** In standard mode, Studio sends the full project with only two EQ77 changes: high-pass from 45 Hz 3rd order to 80 Hz 4th order, and 150 Hz gain from −2.5 to −8.5 dB. All other modules keep factory values.

| Absolute difference per frequency, 45 Hz–4.5 kHz | Median | 95th percentile |
|---|---:|---:|
| Preview, then flash and restart | 0.34 dB | 0.65 dB |
| Same Bluetooth connection, flashed state vs. preview again | 0.10 dB | 0.25 dB |

## EQ77 Sweep Results

- **Segment 11.** 45 → 50 → 45 → 50 → 45 Hz. The response at 50 Hz drops by 1.17 and 1.24 dB; the 3rd-order Butterworth prediction is 1.16 dB. Over 45–80 Hz the measurement matches 3rd order (RMS 0.049 dB; 2nd and 4th order give 0.270 and 0.207 dB).
- **Segment 12.** 4000 → 3800 Hz moves 2.5–4.5 kHz consistently and fits the 2nd-order Butterworth model best. With the cutoff temporarily at 2000 Hz, 1–2.5 kHz fits 2nd order at 0.069 dB RMS (1st order 0.747, 3rd order 0.623). Both experiments support a 4000 Hz 2nd-order low-pass.
- **Q.** Changing Q alone from 0 to 1 under factory cutoff and order changes the response by only 0.015 dB (high-pass) and 0.043 dB (low-pass) median absolute difference. The stored value is kept.
- **Stability and restore.** The response holds at −0.004 dB across a 5 s audio-stream stop and restart. Restoring all factory records returns the response to 0.021 dB median absolute difference from the baseline.

## Order Tests

With a fixed cutoff, one filter's frequency and order were changed at a time. Values are RMS error (dB) between the measured order and its model; lower is better.

| Test | Fit range | 1st | 4th | 5th | 6th |
|---|---|---:|---:|---:|---:|
| EQ76 low-pass 800 Hz | 450–1250 Hz | 0.211 | 0.165 | 0.261 | 0.128 |
| EQ77 high-pass 110 Hz | 70–180 Hz | 0.213 | 0.645 | 0.537 | 0.813 |
| EQ77 high-pass 250 Hz (repeat) | 160–410 Hz | — | — | 0.121 | 0.098 |

Candidates from order 0 to 8 were compared for each group. At 110 Hz, 6th order fits with 7th order as runner-up at 0.808 dB; at 250 Hz, 5th and 6th orders both match the written value, with next-best model errors of 1.474 and 1.463 dB. Orders 7 and 8 were calculated only. Every order at each frequency was measured once, so these results do not establish a hardware limit.

Separately, changing the EQ77 high-pass from 3rd to 2nd order fits 2nd order best among orders 0–6; after correcting the overall level offset, the error drops from 0.43 to 0.20 dB. Changing the low-pass order directly at 4000 Hz is inconclusive (3rd and 4th order both around 0.17 dB RMS), so the factory 2nd-order conclusion rests on the cutoff-change experiment.

## Other EQs

| Node | Change | Observed result |
|---|---|---|
| EQ74 / EQ75 | High-pass 4000 → 2000 Hz | 3.7–4.3 kHz rises by 8.15 / 3.33 dB |
| EQ76 | High-pass 40 → 60 Hz; low-pass 4000 → 2000 Hz | 45–80 Hz falls by 2.25 dB; 3.7–4.3 kHz rises by 6.41 dB |
| EQ77 | High-pass, low-pass and Q individually | See the sweep results above |
| EQ80 | Regular segment 92 Hz gain +5.5 → 0 dB | 90–94 Hz falls by 5.43 dB |
| Eq0 | 150 Hz marker written while bypassed, then enabled | Marker takes effect when enabled |

Order 0 means disabled: switching the EQ77 high-pass from 3rd order to 0, and the EQ80 high-pass from 0 to 2, both behave accordingly.

## Factory Parameters

The factory backup SHA-256 is `bddb5ec7ee32ad30b94c87469b95e13e55a0280482d4eb66620234eec71f5550`. 23 EQ descriptors point to 18 independent offsets, all using indices 0–11, with the last two types being 7 and 8. The six Media nodes bind 9 configurations across two modes. The offsets below are byte offsets in `stream.bin`, not flash addresses; where modes differ, standard mode comes first.

| Node | Segment 11 offset | Segment 12 offset | High-pass | Low-pass | Reference sections |
|---|---|---|---|---|---:|
| Eq0Media | 0x24EE | 0x24FE | off | off | 10, node bypassed |
| EQ74Media | 0x25B6 | 0x25C6 | 4000 Hz 3rd | off | 12 |
| EQ75Media | 0x267E / 0x2746 | 0x268E / 0x2756 | 4000 Hz 2nd | off | 11 |
| EQ76Media | 0x280E / 0x28D6 | 0x281E / 0x28E6 | 40 Hz 2nd | 4000 Hz 6th | 14 |
| EQ77Media | 0x299E | 0x29AE | 45 Hz 3rd | 4000 Hz 2nd | 13 |
| EQ80Media | 0x2A66 / 0x2B2E | 0x2A76 / 0x2B3E | off | off | 10 |

Each record is 16 bytes: index, type, frequency, order, Q. Frequency is at +4, order at +8. The field is still named `gain_db` but stores the order as a float. Block header +4 is bypass, +5 is record count. The two modes share EQ77, so editing either changes the same physical block. The two filter types follow the reference library: for non-negative integer order N, each higher-order filter contributes ceil(N/2) sections and order 0 contributes none (EQ77: 12 − 2 + 2 + 1 = 13); type 7/8 designs skip the Q check and use Butterworth high-pass/low-pass design with the gain rounded to an integer order.

Offline checks, run from the repository root with your own firmware file:

```sh
python -m tools.audit_eq_tail path/to/your-backup.bin
python -m unittest misp.test_eq_tail misp.test_preview
```

Firmware-dependent tests skip unless `MISP_TEST_STREAM` or `MISP_TEST_FIRMWARE` points to your local file.

## Firmware Evidence

From the JL701N reference library (`media.a`, SHA-256 `19390101e79e09ae060c74b9c581e1f3f003abe5364a4ba34fd5f065f0523314`): `eq_ioc_start` validates the segment count and `eq_adapter_ioctl` updates the header; a single-segment update reads that header and passes count and record to `audio_eq_update_seg_info`, which `eq_seg_fade_update` applies to the active section count. `audio_eq_tab_check` counts sections per record and preserves record order. `eq_seg_design` passes no Q to `butterworth_hp_design`/`butterworth_lp_design`. The reference implementation switches to all-pass near 0.45 × sample rate (19844 Hz at 44.1 kHz); this boundary is not verified on the device firmware.

The local `app.bin` (SHA-256 `fa0a7b9260690f9265d0427d509756a031c6b044793e0946c0b2960cca64d66c`) shows the matching capacity behavior, all at file offsets:

- `0xA8B00` / `0xA8B88` compare against a threshold of 35 with diagnostic parameter 34; the second reads the record count from header byte 5.
- `0x4DF82` creates a 192-byte cache with 10 records; `0x4DBBC–0x4DC0A` reallocates 32 + 16 × N bytes on a segment-count change and writes bypass, global gain and record count (N = 12 gives 224 bytes).
- `0x4DD52` and `0xA8C1E` use 576-byte temporary buffers (32 + 16 × 34).
- `0x4DDDE–0x4DE6E` handle the header (count, bypass, gain) and contiguous records in order. 34 is the table-capacity evidence, not a guarantee that any node supports 34 segments or arbitrary orders.

The ordinary online path starts with a 10-record cache; changing the segment count can reallocate the table and keep only some header fields. Direct writes of indices 10 and 11 to the default cache are not valid. A full sync uses two commands: `EQ_SPECIAL_CMD` (0x9: bypass, global gain, record count) and `EQ_SPECIAL_SEG_CMD` (0xA: contiguous records). `eq_fast_update` still calls the per-node path and returns no per-record status, so a merged ACK does not prove all 12 records took effect.
