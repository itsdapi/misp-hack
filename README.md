# misp-hack

> **ALPHA:** This project is currently in alpha. Many features have not been tested yet and may be unstable.

> **WARNING: Use at your own risk.**
>
> I am not a professional in embedded development. Everything in this repo —
> the analysis, tools, patches and flashing steps — was done or found using
> LLMs. I tested the documented flow on my own speaker, but I can't guarantee
> it's correct, complete, or safe for your device. Flashing firmware can brick
> your speaker. Proceed only if you understand and accept that risk.

Xiaomi Sound Party (MDZ-39-DB) firmware analysis, tuning tools and patches.

For backup and flashing, start with the [Windows hardware prerequisites](#windows-hardware-prerequisites).

For MISP Studio desktop development with hot reload, run the [PowerShell quick start](studio/README.md#热更新开发模式).

For Apple Silicon macOS development, packaging, installer verification and CI, see the [macOS Studio guide](docs/macos-studio.md) (Chinese).

Licensed under the [MIT License](LICENSE). Third-party components keep their
own licenses (`jl-uboot-tool/`, `jl-misctools/` are MIT by Andrey Grigoryev;
vendored `crcmod` is MIT by Raymond L. Buvel and Craig McQueen). Vendor firmware dumps, extracted resources, and
the JieLi SDK reference under `reference/jl701n_soundbox_ref/` remain the property of
their respective owners and are not covered by this license.

## Legal notice and disclaimer

This is an independent, non-commercial hobbyist and security-research project.
It is **not affiliated with, sponsored by, endorsed by, or authorized by**
Xiaomi Inc., ZhuHai Jieli Technology Co., Ltd., or any of their subsidiaries
or affiliates. Product names, trademarks, firmware, SDK code and other
proprietary materials referenced or included in this repository belong to
their respective owners and are used only for identification, interoperability,
educational, repair and research purposes. Such references do not imply any
endorsement or partnership.

The analysis and tools are intended solely for use on devices you own or are
otherwise legally authorized to modify, and for lawful purposes such as
interoperability, personal backup, repair and education. You are responsible
for complying with all applicable laws and agreements in your jurisdiction,
including copyright, trademark, consumer-protection, export-control and
warranty rules. Do not use this project for unauthorized access, commercial
redistribution of proprietary firmware, or any activity that infringes the
rights of others. Nothing in this repository is intended to circumvent
copyright protection or digital rights management.

Firmware dumps, extracted resources and reference files are included only as
technical reference material for research and preservation. If you are a
rights holder and believe any material in this repository infringes your
rights, please open an issue and the maintainer will review and remove the
material promptly.

This repository is provided "as-is", without warranty of any kind, and the
maintainer accepts no liability for damage to devices, data, or legal
consequences arising from its use. Nothing in this repository constitutes
legal advice.

This repo reverse-engineers the JieLi JL7016C6 (JL701N / BR28) audio DSP
tuning in the speaker's 2 MB internal flash and provides safe in-place editors
for the `stream.bin` parameter blocks that control the EQ / DSP chain.

Native Windows backup and verified 4 KiB sector flashing have been tested on real hardware.
Only the changed sectors are written, so the VM / settings region is left
untouched. See [Safety and recovery](#safety-and-recovery).

---

## Repository layout

| Path | Purpose |
|---|---|
| `docs/` | Split technical documentation covering stream format, Media DSP chain, live tuning, recovery, tooling, and custom tones |
| `reference/` | Archived read-only reference material: stock dumps, unpacked firmware, and the JieLi SDK subset |
| `reference/dumps/` | Reference stock flash dumps and checksums |
| `reference/unpacked/` | Reference unpacked stock firmware image and extracted resources |
| `reference/jl701n_soundbox_ref/` | Reference subset of the JieLi JL701N soundbox SDK used for analysis |
| `examples/` | Small example EQ patches for the live tuning and flashing workflows |
| `tools/` | Project scripts and browser UIs for parsing, building, live probing, UBOOT triggering, and flashing |
| `wts-tools/` | JieLi tone conversion tools, reference conversion flow, and sample test files |
| `jl-uboot-tool/` | Third-party JieLi UBOOT dumper/flasher and loader data |
| `jl-misctools/` | Third-party JieLi firmware unpacking and packing utilities |

Ignored working directories: `builds/`, `decoded_tones/`, `tests/`. Root files include `.gitignore` and `README.md`.

---

## Requirements

### For tuning and building patches

- Python 3. No `pip install` needed — `crcmod` is vendored in `tools/_vendored/`.
- Any modern browser for the interactive tuning playgrounds.

### Windows hardware prerequisites

**Start with the speaker powered off. Connect it directly to Windows with a USB data cable and leave the power button alone.** Wait until Windows detects exactly one Xiaomi Sound Party (MDZ-39-DB) as USB `3654:4655`. Its serial port can be any COM number. Leave the cable connected while switching modes, backing up or flashing.

- Tested with Windows 11 x64, Python 3.14.2 and [usbipd-win 5.3](https://github.com/dorssel/usbipd-win/releases). The local usbipd-win service handles the switch to UBOOT. Windows then reads and writes the flash through its native storage driver.
- From the repository root, run `python -m pip install pyserial PyYAML pycryptodomex tqdm`. `pyserial` is used for live tuning and reading the running configuration.
- Use an **administrator PowerShell** for backup and flash operations. Run `usbipd list` and find the single line for `3654:4655`. If it says `Not shared`, run `usbipd bind --busid <BUSID>` using that line’s bus ID. The workflow expects the device to show as `Shared`. Keep the Windows serial and storage drivers installed.
- For a hardware write, keep a fresh, verified **2 MiB backup of the same speaker** as the build baseline. Use a compatible tuning JSON from this repository’s tools or examples. The flash input is the generated `*_flash_plan.json`, together with its original baseline and target images. Keep those files at the paths recorded in the plan. The tool checks the live baseline of every target sector before erasing any sector.

---

## Limitations

- Current support only covers modifying parameters of existing DSP nodes
  (including bypass and node-specific blocks).
- Custom node connections / topology editing has not been researched or
  implemented; the existing signal graph is treated as fixed.
- Fully custom DSP nodes are not supported yet.

---

## Step 1 — Back up your speaker

Meet the [Windows hardware prerequisites](#windows-hardware-prerequisites), then use a new output directory:

```powershell
python tools/uboot.py dump --switch builds/my-speaker-backup.bin
```

The command switches to UBOOT (`4c4a:3442`), checks the device identity through Windows SCSI and compares two full reads in memory. If they match, it saves one 2 MiB image and reports its SHA-256. Pass a new directory instead of a `.bin` path to have the tool name the image with a timestamp and ID. Continue once the speaker has returned to `3654:4655`. Keep the verified image for recovery. The images in `reference/dumps/` serve as references for offline work.

---

## Step 2 — Tune the config

### Interactive tuning

1. Open `tools/eq_playground.html` in a browser to tune the six Media EQ nodes
   with draggable band handles. Use `tools/vbass_playground.html` for the
   virtual bass generator.
2. Adjust bands, filter types, Q, gain, or global gain as desired.
3. Copy the patch JSON the page emits and save it as a file, for example
   `my_tuning.json`.

A patch JSON looks like this:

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
      "op": "set_eq_band",
      "node": "EQ76Media",
      "mode": 1,
      "band": 4,
      "gain_db": 4.5
    }
  ]
}
```

### Inspect existing values from the command line

```bash
# List top-level sections and descriptors
python3 tools/stream_tool.py info reference/unpacked/files/stream.bin

# Show the decoded Media chain
python3 tools/stream_tool.py media reference/unpacked/files/stream.bin

# Show one node's bands for both modes
python3 tools/stream_tool.py show reference/unpacked/files/stream.bin EQ74Media --all-modes
```

See [docs/media-nodes.md](docs/media-nodes.md) for all decoded parameter blocks and
[`docs/README.md`](docs/README.md) for the technical documentation index
(`stream.bin` format, Media DSP chain, live tuning, flash/recovery, build
tools).

### Example EQ patches

Two small patches under `examples/` match the live hardware checks:

| Example | Target | Effect |
|---|---|---|
| `examples/eq75_high_cut.json` | `EQ75Media` band 8 (7858 Hz) -24 dB in mode 0 and mode 1 | cuts high-branch highs |
| `examples/eq77_low_cut.json` | `EQ77Media` band 8 changed to a 1000 Hz low shelf at -24 dB (shared block) | cuts bass-branch low end |

### Live debugging (RAM only)

Live tuning talks to the running firmware through its Windows USB serial port. Only one process can use that port at a time. The CLI selects the port by USB ID when you pass `auto`. If multiple speakers are connected, use `ports` and specify a COM port.

```powershell
python tools/cfg_tool_probe.py ports
python tools/cfg_tool_probe.py probe
python tools/cfg_tool_probe.py eq auto EQ75Media 8 7858 -24 0.7 2
python tools/cfg_tool_probe.py eq auto EQ77Media 8 1000 -24 0.707 4
```

An `OK` reply confirms the live update. Switching modes or rebooting reloads the saved parameters. See the [live tuning notes](docs/live-tuning.md) for multi-node updates.

---

## Step 3 — Build the tuning files

Use the verified backup from Step 1 as the input. This example applies a 1 kHz, −24 dB low shelf to `EQ77Media` band 8.

```powershell
python tools/build_tuning.py examples/eq77_low_cut.json --name eq77_low_cut --stock builds/my-speaker-backup.bin
python tools/stream_tool.py verify builds/tuning/eq77_low_cut_stream.bin
```

| Output | Path |
|---|---|
| Patched `stream.bin` | `builds/tuning/eq77_low_cut_stream.bin` |
| Full 2 MiB target image | `builds/tuning/eq77_low_cut_full.bin` |
| Changed 4 KiB sectors, manifest and flash plan | `builds/tuning/eq77_low_cut_sectors/` |

The build checks that the target image contains the exact patched `stream.bin`. For offline experiments, omitting `--stock` uses the repository’s reference image.

---

## Step 4 — Flash the plan

Keep the speaker in the [same USB-only starting state](#windows-hardware-prerequisites). Use a fresh build name for each write so its baseline and readback captures have a new directory. From administrator PowerShell, run:

```powershell
python tools/uboot.py flash --switch builds/tuning/eq77_low_cut_sectors/eq77_low_cut_flash_plan.json
```

Before erasing anything, the command extracts the current device firmware with two matching 2 MiB reads and checks that it matches the firmware about to be flashed outside the tuning region. Any mismatch (for example a firmware built from a different regional backup) stops immediately with an error and no sector is erased; runtime VM / settings state is ignored. It then compares all target sectors with the baseline, erases, writes and immediately verifies each changed 4 KiB sector before continuing. The EQ77 example changed two sectors in the hardware test. A successful flash reports `PASS: baseline and readback verified for every planned sector.` Verify that the speaker returns to ordinary USB mode before using the serial port.

To check the persisted configuration after reboot:

```powershell
python tools/cfg_tool_probe.py file auto 1 builds/tuning/eq77_readback.bin
Get-FileHash builds/tuning/eq77_low_cut_stream.bin, builds/tuning/eq77_readback.bin
```

---

## Troubleshooting

| Problem | What to check |
|---|---|
| No `3654:4655` in `usbipd list` | Keep the power button untouched and verify the USB data cable, host port and USB enumeration. |
| Speaker is `Not shared` | Run `usbipd bind --busid <BUSID>` in administrator PowerShell for the speaker’s current bus ID. |
| No UBOOT after the switch | Check `usbipd list` and the speaker’s connection state. The appearance of `4c4a:3442` determines whether the switch succeeded. |
| UBOOT appears, but the disk cannot be opened | Check administrator privileges and confirm Windows uses its storage driver for UBOOT. |
| Baseline mismatch | Take a new verified backup and build from that image. The flasher stops before erase. |
| Write or readback failure | Stop and keep the cable connected. Preserve the original backup and the captures saved beside the plan before deciding how to recover. |
| Reset reports WinError 121 | Check whether `3654:4655` has reappeared. The reset can disconnect UBOOT before the host receives a reply. |

---

## Safety and recovery

- Only the changed 4 KiB sectors are written; the VM / settings region is not
  touched.
- Flash writes and readback verification have been tested on real hardware:
  the live baseline and readback matched the images, and the speaker returned
  to ordinary USB mode.
- **Do not run `erasechip` or write a full 2 MB image.** The hardware
  `0x16EF` USB_KEY recovery path is still untested.
- Keep the original verified backup. To restore resource changes, create a reverse
  plan with `build_sector_patch.py` from a fresh dump of the current device to
  the desired resource image. Both images must preserve the same bytes outside
  the resource region.
- Flashing and modifying firmware is at your own risk; only flash hardware you
  own.

---

## Tools

| Script | What it does |
|---|---|
| `tools/stream_tool.py` | Parse / inspect / in-place edit `stream.bin` (the DSP tuning file) |
| `tools/build_tuning.py` | One command: patch JSON → patched stream.bin + full image + sector files |
| `tools/build_stream_patch.py` | Replace `stream.bin` inside the 2 MB resource region and re-encrypt |
| `tools/build_sector_patch.py` | Extract only the changed 4 KiB sectors from a full image |
| `tools/build_tone_patch.py` | Replace tone files inside the `tone_en` resource directory |
| `tools/eq_playground.html` | Interactive Ableton EQ Eight–style tuning UI (EQ nodes) |
| `tools/vbass_playground.html` | Interactive virtual bass generator tuning UI |
| `tools/uboot.py` | Hardware CLI. Existing Windows scripts can still use `tools/windows_uboot.py`. |
| `tools/hardware/macos/backup.command` | [macOS Terminal backup and validation](docs/flash-and-validation.md#experimental-macos-and-linux-cli) |
| `tools/hardware/` | Shared loader, verification and USB transport selection |
| `tools/cfg_tool_probe.py` | Discover the serial port, probe the running firmware, read configuration files and apply live EQ |

## Reference docs

| Document | What it covers |
|---|---|
| `docs/README.md` | Index for the split technical documentation |
| `docs/stream-format.md` | `stream.bin` container, pipelines, CRC, sparse EQ table |
| `docs/media-dsp-chain.md` | Media signal chain, EQ / Dynamic EQ / Gain / EffectDev blocks |
| `docs/live-tuning.md` | USB CDC live tuning protocol, merge updates, readback, audible checks |
| `docs/topology-and-recovery.md` | Flash layout, recovery model, topology editability |
| `docs/tooling-and-build.md` | Editor, offline build path, EQ playground, proof-of-concept artifacts |
| `docs/macos-studio.md` | Apple Silicon Studio development, worker/app/DMG builds, checksum verification, CI and troubleshooting |
| `docs/flash-and-validation.md` | Flash environment, hardware validation, verification status, safety notes |
| `docs/media-nodes.md` | Machine-readable cheat sheet of every decoded parameter block |
| `docs/media-adjustable-nodes.md` | Per-node parameter layouts and offline / live adjustment recipes |
| `docs/custom-tones.md` | Extract/decode WTS tones, prepare custom audio, package and flash `tone_en` |
| `docs/usb-dac-plan.md` | USB DAC (UAC) implementation plan, RAM feasibility check, board-support requirements, safety gates |
| `jl-uboot-tool/docs/how-to-enter-uboot.md` | How to enter the chip's USB download (UBOOT) mode |
| `jl-uboot-tool/docs/usb-loader-v2.md` | The USB loader protocol used to read / write flash |

---

## TODO

- Customize connections between existing nodes (topology editing).
- Fully custom nodes.
