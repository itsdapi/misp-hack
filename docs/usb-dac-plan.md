# USB DAC (UAC) implementation plan and safety strategy

This document plans how to add USB Audio Class playback ("USB DAC" / USB
speaker) to the Xiaomi Sound Party (MDZ-39-DB, JieLi JL701N / BR28) with the
smallest practical risk to the only test unit.

Only the USB-DAC mechanism is taken from the public MDZ-39-DB reference
project: enabling the JieLi SoundBox UAC speaker path on this SoC and routing
it to the board audio output. Its full-image flasher, VM handling, prebuilt
binaries and other claims are not part of this plan.

## Current constraints

| Item | Known state |
|---|---|
| SoC | JieLi JL701N / BR28 (JL7016C6), pi32v2, 2 MB internal flash |
| RAM | ~640 KiB on-chip SRAM, no verified PSRAM path on this board |
| Audio output | External `ACM8625P` digital amplifier via I2S/I2C, not the SoC's internal DAC |
| Charging / battery | External `IP2363` over software I2C |
| Stock USB | CDC ACM only (`cfg_tool` / `effects_adj` live tuning); stock `app.bin` has no UAC code |
| Stock audio path | `stream.bin` Media DSP graph with tuned EQ and effect nodes |
| Flash recovery | Resource-sector read/write/verify is verified; `app.bin`, boot/SPL writes and `0x16EF USB_KEY` hardware recovery are not verified |

## RAM feasibility check

RAM is the first gating item. The chip has enough RAM for an SDK soundcard
UAC build in isolation, but it has **not** been proven that UAC plus the stock
feature set fits.

### Verified memory map

From the public JieLi AC701N SoundBox SDK linker script (`cpu/br28/sdk_ld.c`,
`sdk_1.4.3_beta2` branch):

| Range / constant | Meaning |
|---|---|
| `0x100000..0x1A0000` | Physical SRAM address window: 655,360 bytes (640 KiB) |
| `RAM_LIMIT_L = 0x100000` | Start of linker RAM |
| `_MASK_MEM_BEGIN = 0x19FC00` | Start of mask-ROM reserved area (`0x1A4` bytes) |
| Update reserve | `UPDATA_SIZE = 0x80`, `UPDATA_BEG = 0x19FB80` |
| Linker RAM limit | `0x19FB80 - 0x100000 = 0x9FB80` = 654,208 bytes (~638.9 KiB) |
| Heap requirement | Linker asserts `MALLOC_SIZE >= 0x8000` (32 KiB minimum heap) |

The linker layout inside that window is:

```text
0x100000  MMU TLB (64 KiB alignment)
          boot info
          IRQ stacks
          .data
          .bss
          .data_code
          movable slot
          audio overlays
          HEAP  ->  RAM_LIMIT_H (0x19FB80)
0x19FC00  mask-ROM / IRQ reserved area
0x1A0000  top of physical SRAM window
```

Only the unallocated tail after all static sections, movable code and audio
overlays is available as heap. UAC playback buffers, USB descriptors/FIFOs,
audio stream buffers, tasks and stacks all come from that remaining heap.
There is no evidence that this board has usable PSRAM, and the stock firmware
does not rely on PSRAM.

### What the reference USB-DAC image tells us

The public reference image contains a replacement application that unpacks to:

- `app_uac.bin`: 673,508 bytes, built from the JieLi SoundBox SDK
  `board_jl701n_soundcard` target with UAC strings (`uac_audio_start`,
  `usb_audio_play_open`, `USB_AUDIO_PLAY_OPEN`, etc.)
- `eq_cfg_hw.bin`: 12,466 bytes (generic SDK EQ configuration)
- `tone.cfg`: 170,064 bytes (repacked tone files)
- `cfg_tool.bin`: 559 bytes (modified copy of the stock configuration blob)
- `p11.bin`: 11,692 bytes (same hash as stock `p11_code.bin`)

That confirms UAC code can be compiled and linked for BR28 using this SDK
memory map. It does **not** prove enough RAM for our target, because:

1. The reference application is a generic old SDK build, not the stock
   `jl701n_V100` firmware with its board drivers and Media DSP chain.
2. Its SDK source, `.map` file and runtime heap measurements are not public.
3. Flash size (2 MB) is not RAM; the smaller application binary says nothing
   about static RAM or heap headroom.
4. The reference image has no `ACM8625P` or `IP2363` driver strings and no
   stock `stream.bin`; its RAM footprint is therefore not representative of a
   build that keeps the stock hardware support and tuning.

### Verdict and gate

**RAM is finite and tight enough that it must be treated as a hard go/no-go
gate, not assumed.** A standalone generic UAC build is plausible on this chip;
a UAC build that also preserves the stock board support, Bluetooth path and
DSP/EQ feature set has not yet been shown to fit.

Before any hardware write, the build must produce a linker map and pass:

- Linker succeeds without increasing RAM use beyond the `0x100000..0x19FB80`
  window.
- `MALLOC_SIZE` is at least the SDK-required 32 KiB, with a recorded margin.
- Record the size of `.data`, `.bss`, `.data_code`, movable slot, overlays and
  heap for both a stock-like build and the UAC build.
- Instrument heap usage in a RAM-only/read-only test firmware: record idle
  free heap, minimum ever free heap and free heap during stereo 48 kHz USB
  playback; require no `malloc` failure and a documented safety margin.
- If headroom is insufficient, reduce scope first (UAC playback only, no UAC
  microphone/recording, disable unused decoders/effects, move optional code to
  movable regions) rather than guessing.

## Proposed implementation stages

### Stage 0 — Freeze the baseline

1. Record stock full-dump and `stream.bin` SHA-256 hashes.
2. Keep the stock 2 MB backup and a verified restore procedure.
3. Do not modify boot/SPL, VM, Bluetooth calibration or resource layout during
   development.
4. Use the existing verified envelope (resource 4 KiB sectors) for any
   hardware experiment until a safer app-write path is proven.

### Stage 1 — Reproduce a stock-like SDK build and prove RAM budget

1. Use a SoundBox 701N SDK version matching the stock firmware generation as
   closely as possible; create a `board_jl701n_sound_party` target.
2. First build a stock-like target without UAC and compare its flash/RAM map
   with stock behavior (audio path, board init, UI/keys, battery).
3. Enable only UAC speaker playback (`SPEAKER_CLASS`, soundcard/UAC path) and
   keep UAC microphone/recording disabled unless separately required.
4. Generate `.map`; compute all RAM section sizes and heap headroom; run the
   runtime heap instrumentation described above.
5. **Gate:** stop here if RAM headroom fails. Do not flash an app build just
   because it links.

### Stage 2 — Port the real board support

The stock board is not the generic SDK soundcard board. At minimum, reproduce
and verify:

- `ACM8625P` amplifier: I2C address discovery per datasheet (probe candidates
  `0x58`, `0x5A`, `0x5C`, `0x5E`), register initialization, mute/unmute,
  digital/analog gain and volume curve.
- `IP2363` charger/battery management, including charge on/off, full/status
  reporting and any reverse-charge behavior present on stock.
- I2S/GPIO pinmux from stock `cfg_tool.bin`; keep the stock `cfg_tool.bin` IO
  table where compatible instead of adopting a generic board's pin map.
- Keys, LED/lighting behavior, power on/off and low-power handling.
- Decide explicitly between keeping the stock `stream.bin` DSP graph/tuning or
  using SDK EQ configuration. Do not claim stock EQ/Harman tuning is preserved
  unless the generated firmware actually contains and uses the stock tuning
  data.
- Keep stock tone files and verify power/connection/low-battery tones.

### Stage 3 — Build layout and packaging

Preferred layout:

- Keep stock boot header, SPL/`uboot.boot`, `isd_config.ini` and partition
  offsets unchanged.
- Replace only the application area with the new UAC build, keeping it within
  the stock app area size and entry layout.
- Keep stock resource area, `tone`/`tone_en`, `cfg_tool.bin`, `p11_code.bin`
  and VM region unchanged.
- Do not copy the reference project's full-image layout, its generic
  `eq_cfg_hw.bin` replacement, or its whole-flash update design.

If the new app cannot fit the stock layout or requires boot/SPL changes, treat
that as a hard stop until the recovery path is verified on hardware.

### Stage 4 — Offline validation

Before any hardware write:

1. Verify SHA-256 of the generated application, full image and every changed
   4 KiB sector.
2. Inspect the linker map and confirm RAM gate results from Stage 1.
3. Check that the binary contains expected UAC and board-driver code and does
   not contain a generic-board-only audio output configuration.
4. Confirm the change manifest contains only allowlisted app sectors; reject
   any manifest touching boot, SPL, VM, calibration or unknown sectors.
5. Keep the generated images and manifests reproducible from source.

### Stage 5 — Recovery gate before first app write

Current verification status:

- UBOOT1.00 entry from normal mode: verified.
- Resource-sector read/write/readback: verified.
- `app.bin` sector write: not verified.
- Boot/SPL write: not verified.
- `0x16EF USB_KEY` hardware entry / Boot ROM blank-flash fallback: not
  verified on this unit.

Required before writing the app region:

1. Confirm the device can always re-enter UBOOT even if the new app fails to
   boot or fails to enumerate USB. Do not assume the normal-mode vendor
   request works when the app is broken.
2. Verify the hardware recovery path or document an equivalent guaranteed
   recovery method. If that cannot be verified, do not write the app region on
   the only speaker; use a spare/second unit or stop at offline work.
3. Keep a full 2 MB stock backup with verified hash and a tested restore
   command that does not depend on the new app running.

### Reference rescue-flow assessment

The reference tool implements "restore" as `do_restore()` through the same
`connect()` path used for flashing:

1. Look for an existing UBOOT mass-storage disk and upload the loader, or
2. If no UBOOT disk is present, find normal-mode `3654:4655` and send the
   vendor control request to reboot into UBOOT.

It does not implement hardware-level recovery: no `0x16EF USB_KEY` key
generation, no UART/JTAG path, no boot-failure detection and no alternate
transport.

| Situation | Can the reference restore work? | Assessment |
|---|---|---|
| Write/verify failure while still in the same UBOOT session | Automatic rollback is attempted | Plausible if USB, power and the RAM loader remain alive; rollback writes all 512 sectors from offset 0, including boot/SPL with sector 0 first, so interruption can make matters worse |
| New firmware boots and exposes normal-mode `3654:4655` trigger | In principle yes | Depends on the new UAC firmware exposing the same VID/PID and vendor request; this is not verified for the reference firmware |
| New firmware fails to boot, stock SPL still alive | No reliable path | Normal-mode trigger is unavailable; whether the Boot ROM enters USB download mode is not verified on this hardware |
| Boot/SPL corrupted or flash blank | Maybe via Boot ROM fallback | JieLi documentation says blank/invalid firmware can enter download mode, but automatic fallback is unverified on this unit and not exercised by the reference tool |
| Device no longer enumerates any USB mode | No | Requires external hardware recovery or chip-level work |

Additional weaknesses of the reference restore path:

- `do_restore()` only checks that the backup file is exactly 2 MB; it does
  not verify a stored backup hash or expected stock hash.
- `rollback_from_data()` rewrites every sector of the 2 MB flash instead of
  only changed sectors, increasing write time and power-loss exposure.
- There is no recovery test between backup creation and flashing, and no
  automatic post-flash boot-health check.
- It triggers UBOOT from the normal application's vendor request; if the new
  application does not implement that request or uses another PID, one-click
  restore after a reboot cannot start.

Conclusion: the reference "救砖" feature is a useful conditional restore
mechanism while UBOOT is reachable, but it is **not** a proven unbrick
solution for a device that no longer boots or enumerates USB. Our plan must
validate recovery independently before writing the app region.

### Stage 6 — Hardware validation (gated, explicit approval only)

No hardware write happens until the user has reviewed the exact plan and given
an explicit "go". When approved:

1. Prefer RAM-only/read-only checks first.
2. Write the smallest allowlisted set of sectors; require baseline readback to
   match the recorded stock hash before each write.
3. Write, read back, and verify every sector; abort on any mismatch.
4. Test in order:
   - Boots to normal mode
   - USB enumeration as USB Audio playback device
   - Stereo 48 kHz playback, no dropouts, no distortion, no unexpected reset
   - Volume/mute control and amplifier behavior
   - Bluetooth pairing, A2DP playback and coexistence
   - Battery, charging, low-battery indication and keys/LED behavior
   - Stock restore test back to the original dump
5. Record heap and crash/assert logs for the UAC path; do not accept "USB
   enumerates" as proof that the audio path or board support works.

## Safety rules (maximum-risk reduction)

| Rule | Reason |
|---|---|
| Keep stock boot/SPL and VM/calibration untouched | They are not yet verified restorable; corrupting them can prevent the normal-mode UBOOT trigger |
| Prefer drop-in app replacement over full-image replacement | Avoids changing partition layout, bootloader and resources unnecessarily |
| Never write unverified sectors automatically | A full-image diff writes whatever differs, including VM/boot; use explicit sector allowlists |
| Require baseline hash match before each write | Detects unexpected prior state and prevents flashing over unknown firmware |
| Backup full 2 MB first and verify readback | Provides the only practical restore path |
| Read back and SHA-256 verify every written sector | Catches flash/protocol errors immediately |
| Preserve a known-good restore route independent of the new app | Normal-mode trigger cannot recover a non-booting app by itself |
| Test recovery before first app write | Single unit, no A/B slot or rollback partition |
| Keep writes to stable USB/power, no low battery | Power loss during erase/write can corrupt a sector |
| Treat the reference project as design inspiration only | Its image drops stock board drivers/DSP, overwrites VM sectors and lacks public hardware verification |

## Open questions

- Does the stock RAM budget after enabling UAC still fit the stock DSP/EQ
  feature set, or must some stock effects be dropped?
- Can the stock `jlfw`/partition layout be kept while replacing only the app
  area, and does the stock bootloader accept the new app entry/header layout?
- What is the exact `ACM8625P` I2C address and initialization sequence on this
  board? (Candidate addresses from the datasheet still need board verification.)
- Is the stock `stream.bin` DSP chain usable from an SDK rebuild, or does the
  SDK use a different audio graph/configuration format?
- Which recovery path (`0x16EF` USB_KEY, Boot ROM blank/flash fallback, or a
  hardware method) can be proven safe before any app-region write?
