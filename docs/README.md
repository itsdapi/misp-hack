# Xiaomi Sound Party (MDZ-39-DB) technical documentation

- **Device:** Xiaomi Sound Party (MDZ-39-DB), JieLi JL7016C6 (JL701N / BR28), 2 MB internal flash
- **Analyzed firmware:** `reference/unpacked/files/stream.bin` (SHA256 `a503e3e70f446973bbe6b670810b907febc4445721d005d6652ee1d4c11cacd5`)
- **Scope:** `stream.bin` container format, decoded Media DSP chain and parameter blocks, live tuning protocol, flash layout/recovery, editing and build tools.

This directory splits the technical findings into topic-focused documents:

| Document | Contents |
|---|---|
| [stream-format.md](stream-format.md) | stock artifacts, `stream.bin` container, pipeline list, CRC, sparse EQ table |
| [media-dsp-chain.md](media-dsp-chain.md) | decoded Media signal chain, EQ / Dynamic EQ / Gain / EffectDev blocks, tone and other paths |
| [media-nodes.md](media-nodes.md) | machine-readable cheat sheet of decoded node-level parameter blocks |
| [media-adjustable-nodes.md](media-adjustable-nodes.md) | per-node parameter layouts and offline / live adjustment recipes (Gain, VBass, Harmonic, StereoWide, NoiseGate, Dynamic EQ, EQ, MDRC, EffectDev, Volume, EnergyDete) |
| [custom-tones.md](custom-tones.md) | extract WTS from `tone_en`, decode to WAV, encode custom tones, package and flash |
| [live-tuning.md](live-tuning.md) | USB CDC live tuning framing, commands, merge updates, readback, mode behavior, audible checks |
| [topology-and-recovery.md](topology-and-recovery.md) | flash layout, recovery model, topology editability |
| [tooling-and-build.md](tooling-and-build.md) | `stream_tool.py`, offline build path, EQ playground, proof-of-concept artifacts |
| [flash-and-validation.md](flash-and-validation.md) | UBOOT flash environment, hardware validation, verification status, safety notes |
| [usb-dac-plan.md](usb-dac-plan.md) | USB DAC (UAC) implementation plan, RAM feasibility check, board-support requirements, safety gates |

## Tested environment

- Windows 11 x64, Python 3.14.2 and usbipd-win 5.3.
- Windows serial and storage drivers, with pyserial for live tuning.
- The tested hardware procedure starts with the speaker powered off and connected with a USB data cable. See the [hardware prerequisites](../README.md#windows-hardware-prerequisites).

## Summary

- The runtime signal chain and parameter blocks are decoded directly from `stream.bin`.
- `stream.bin` is a JieLi `jlstream` file with a TLV container, descriptor table, and parameter blocks. The runtime path uses section 0 for graph topology, section 5 for node parameters, and section 3 for a stored CRC value.
- The Media (Bluetooth music) path is fully decoded, including the two-branch main / bass path and every parameter block on it.
- `tools/stream_tool.py` provides in-place editing of EQ, Dynamic EQ, MDRC, DRC Advance, gain, bypassable effect blocks, and the two `EffectDev` blocks without changing block sizes or descriptor offsets.
- `tools/eq_playground.html` provides an interactive Ableton EQ Eight–style UI for the Media EQ nodes and emits patch JSON accepted by `stream_tool.py`.
- `tools/build_tuning.py` converts a patch JSON into a patched `stream.bin`, full 2 MB image, and 4 KiB sector files with a validation report.
- The hardware path supports writing only the changed 4 KiB sectors through UBOOT without touching the VM / settings region.
- The runtime form-node lookup ignores `node_cfg_format.type`; descriptor matching is by `mode_index`, `JBHash16(name)`, and `config_index`.
- The stored `stream.bin` CRC is a plain `u16` in section 3; it is returned directly by `jlstream_read_stream_crc()` and is not recomputed from file bytes at runtime.
- `EQ75Media` mode 1 runtime EQ block band 6 has 4500 Hz / 0.0 dB / Q 0.7. The 4500 Hz +2.0 dB Q2.0 entry exists only in the unused type-7 sparse table, not in the runtime EQ block.
