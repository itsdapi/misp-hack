# misp-hack

> **WARNING: Use at your own risk.**
>
> I am not a professional in embedded development. Everything in this repo —
> the analysis, tools, patches and flashing steps — was done or found using
> LLMs. I tested the documented flow on my own speaker, but I can't guarantee
> it's correct, complete, or safe for your device. Flashing firmware can brick
> your speaker. Proceed only if you understand and accept that risk.

Xiaomi Sound Party (MDZ-39-DB) firmware analysis, tuning tools and patches.

Licensed under the [MIT License](LICENSE). Third-party components keep their
own licenses (`jl-uboot-tool/`, `jl-misctools/` are MIT by Andrey Grigoryev;
vendored `crcmod` is MIT by Raymond L. Buvel and Craig McQueen). Vendor firmware dumps, extracted resources, and
the JieLi SDK reference under `jl701n_soundbox_ref/` remain the property of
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

Real-hardware 4 KiB sector flashing and the audible EQ change are verified.
Only the changed sectors are written, so the VM / settings region is left
untouched. See [Safety and recovery](#safety-and-recovery).

---

## Repository layout

| Path | Purpose |
|---|---|
| `docs/` | Split technical documentation covering stream format, Media DSP chain, live tuning, recovery, tooling, and custom tones |
| `dumps/` | Reference stock flash dumps and checksums |
| `examples/` | Small example EQ patches for the live tuning and flashing workflows |
| `tools/` | Project scripts and browser UIs for parsing, building, live probing, UBOOT triggering, and flashing |
| `unpacked/` | Reference unpacked stock firmware image and extracted resources |
| `wts-tools/` | JieLi tone conversion tools, reference conversion flow, and sample test files |
| `jl-uboot-tool/` | Third-party JieLi UBOOT dumper/flasher and loader data |
| `jl-misctools/` | Third-party JieLi firmware unpacking and packing utilities |
| `jl701n_soundbox_ref/` | Reference subset of the JieLi JL701N soundbox SDK used for analysis |

Ignored working directories: `builds/`, `decoded_tones/`, `tests/`. Root files include `.gitignore`, `README.md`, and `studio.md`.

---

## Requirements

### For tuning and building patches

- Python 3. No `pip install` needed — `crcmod` is vendored in `tools/_vendored/`.
- Any modern browser for the interactive tuning playgrounds.

### For dumping and flashing

Plain Windows cannot dump/flash the speaker directly because Windows binds it
to `usbser.sys` (COM3) and the UBOOT trigger needs raw Linux usbfs access.
Use **Linux** or **Windows 11 + WSL2**.

Proven setup:

- Windows 11 host
- WSL2 with Arch
- `usbipd-win` 5.3.0 (`usbipd.exe list` shows the speaker)
- `vhci-hcd` kernel module inside WSL:
  ```bash
  sudo modprobe vhci-hcd
  ```
- WSL packages: Python 3, `pyusb`, and `jl-uboot-tool/requirements.txt`
  (`pyyaml`, `pycryptodomex`, `tqdm`).

Bare Linux works too with usbfs and `/dev/sgN`, without `usbipd`.

> In the commands below, replace `/mnt/c/path/to/misp-hack` with the WSL path
> to your clone (for example `/home/you/misp-hack` or
> `/mnt/c/Users/you/misp-hack`).

---

## Limitations

- Current support only covers modifying parameters of existing DSP nodes
  (including bypass and node-specific blocks).
- Custom node connections / topology editing has not been researched or
  implemented; the existing signal graph is treated as fixed.
- Fully custom DSP nodes are not supported yet.

---

## Step 1 — Dump your speaker first

Always keep your own backup of the 2 MB flash before writing anything, even
though a reference dump is included in `dumps/`.

1. Connect the speaker by USB, power it on in normal mode, and confirm it
   appears in Windows as USB device `3654:4655` / COM3.

2. In an **elevated PowerShell** (needed once for `usbipd bind`), share and
   attach the normal-mode speaker to WSL:

   ```powershell
   usbipd list
   usbipd bind --busid <BUSID>                  # the 3654:4655 device
   usbipd attach --wsl Arch --busid <BUSID>
   ```

3. Load `vhci-hcd` and check that WSL sees the speaker:

   ```powershell
   wsl -d Arch -u root -- bash -lc "modprobe vhci-hcd; lsusb"
   # expect: 3654:4655 Jieli Technology USB Composite Device
   ```

4. Trigger UBOOT download mode from WSL:

   ```powershell
   wsl -d Arch -u root -- python3 /mnt/c/path/to/misp-hack/tools/trigger_uboot.py
   ```

   The speaker reboots into `UBOOT1.00` and `usbipd list` should now show
   `4c4a:3442` on a busid.

5. Attach the UBOOT device to WSL:

   ```powershell
   usbipd bind --busid <UBOOT_BUSID>
   usbipd attach --wsl Arch --busid <UBOOT_BUSID>
   ```

6. Find the `/dev/sgN` device whose model is `UBOOT1.00`:

   ```powershell
   wsl -d Arch -u root -- bash -lc 'for d in /sys/class/scsi_generic/sg*; do echo "$d $(cat $d/device/model)"; done'
   # example: /sys/class/scsi_generic/sg4 UBOOT1.00 -> use /dev/sg4
   ```

7. Read the full 2 MB flash twice and compare the hashes:

   ```bash
   cd /mnt/c/path/to/misp-hack/jl-uboot-tool
   sudo python3 jluboottool.py --device /dev/sgN \
     "read 0 0x200000 /mnt/c/path/to/misp-hack/dumps/my_dump1.bin" \
     "read 0 0x200000 /mnt/c/path/to/misp-hack/dumps/my_dump2.bin" \
     "exit"
   sha256sum ../dumps/my_dump1.bin ../dumps/my_dump2.bin
   ```

   Both hashes should match. The reference stock dump in this repo has SHA256
   `bddb5ec7ee32ad30b94c87469b95e13e55a0280482d4eb66620234eec71f5550`.
   If your dump is different, keep it safe and pass it with `--stock` when
   building patches (see below).

8. After dumping, reset/power-cycle the speaker to return it to normal mode.
   If needed, detach the USB device from WSL with
   `usbipd detach --busid <UBOOT_BUSID>`.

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
python3 tools/stream_tool.py info unpacked/files/stream.bin

# Show the decoded Media chain
python3 tools/stream_tool.py media unpacked/files/stream.bin

# Show one node's bands for both modes
python3 tools/stream_tool.py show unpacked/files/stream.bin EQ74Media --all-modes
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

Live EQ tuning talks to the running firmware over the USB CDC port. Use
Windows `COM3` (requires `pyserial`) or attach the speaker to WSL/Linux and use
`/dev/ttyACM0`. Only one process may own the port at a time.

Probe the device first:

```bash
python3 tools/cfg_tool_probe.py probe /dev/ttyACM0
# Windows example: python tools/cfg_tool_probe.py probe COM3
```

Apply the two example cuts live with `EFF_ADJ_CMD` / `EQ_SEG_CMD`:

```bash
# EQ75Media band 8: 7858 Hz peak, -24 dB, Q 0.7 (iir_type 2)
python3 tools/cfg_tool_probe.py eq /dev/ttyACM0 EQ75Media 8 7858 -24 0.7 2

# EQ77Media band 8: 1000 Hz low shelf, -24 dB, Q 0.707 (iir_type 4)
python3 tools/cfg_tool_probe.py eq /dev/ttyACM0 EQ77Media 8 1000 -24 0.707 4
```

An `OK` reply confirms the live update. These changes are RAM-only and affect
the currently active runtime node; switching modes or rebooting reloads stock
parameters. There are no flash writes in this flow. To restore stock while
live, resend the stock band values (or reboot):

```bash
# EQ75Media stock: 7858 Hz peak, 0 dB, Q 0.7
python3 tools/cfg_tool_probe.py eq /dev/ttyACM0 EQ75Media 8 7858 0.0 0.7 2

# EQ77Media stock: 10190 Hz peak, 0 dB, Q 0.7
python3 tools/cfg_tool_probe.py eq /dev/ttyACM0 EQ77Media 8 10190 0.0 0.7 2
```

For multi-node live batches, use `EFF_NODE_MERGE_UPDATE` with `reserve=1`; see
[docs/live-tuning.md](docs/live-tuning.md).

---

## Step 3 — Build the tuning files

```bash
python3 tools/build_tuning.py my_tuning.json --name mytuning
```

If you are using your own dump instead of the bundled stock dump:

```bash
python3 tools/build_tuning.py my_tuning.json --name mytuning --stock dumps/my_dump1.bin
```

This produces:

| Output | Path |
|---|---|
| Patched `stream.bin` | `builds/tuning/mytuning_stream.bin` |
| Full 2 MB image | `builds/tuning/mytuning_full.bin` |
| 4 KiB sector files + manifest + `jluboottool` commands | `builds/tuning/mytuning_sectors/` |

Validate the patched `stream.bin` before flashing:

```bash
python3 tools/stream_tool.py verify builds/tuning/mytuning_stream.bin
```

The build script also checks that the edited `stream.bin` round-trips inside
the full image byte-for-byte.

---

## Step 4 — Flash it

Connect and power on the speaker in normal mode. Make sure the WSL USB setup
from [Requirements](#for-dumping-and-flashing) is in place. Build and flash
the two example patches:

```powershell
python3 tools/build_tuning.py examples/eq75_high_cut.json --name eq75_high_cut
python3 tools/build_tuning.py examples/eq77_low_cut.json --name eq77_low_cut

python3 tools/stream_tool.py verify builds/tuning/eq75_high_cut_stream.bin
python3 tools/stream_tool.py verify builds/tuning/eq77_low_cut_stream.bin

pwsh tools/flash_tuning.ps1 -Name eq75_high_cut
pwsh tools/flash_tuning.ps1 -Name eq77_low_cut
```

The build step creates a patched `stream.bin`, a full 2 MB image and changed
4 KiB sectors under `builds/tuning/<name>_*` (`builds/` is gitignored).
Flashing writes only the changed sectors, verifies them by readback and resets
the speaker. Unlike live tuning, a flashed change persists across mode
switches and reboots. Restore stock by flashing a build made from stock values
(or restoring the recorded stock sectors).

For any other patch JSON, from the repo root in **PowerShell**:

```powershell
pwsh tools/flash_tuning.ps1 -Name mytuning
```

The flasher automates the whole process:

1. load `vhci-hcd` and attach the normal-mode speaker (`3654:4655`) to WSL
2. send the UBOOT trigger and attach the UBOOT device (`4c4a:3442`)
3. read the target sectors as a baseline
4. erase/write **only** the changed 4 KiB sectors from the manifest
5. read the sectors back and SHA256-verify them against the build
6. reset the speaker into normal mode

A successful run ends with:

```text
PASS: mytuning flashed and readback-verified. Speaker should reboot into normal mode.
```

Now play music through the speaker and listen for the tuning change.

If the first `usbipd bind` fails with access denied, run that one-time command
in an elevated PowerShell and try again.

### Bare Linux / manual flash

On Linux (without Windows/usbipd), run the trigger and worker directly as
root:

```bash
sudo python3 tools/trigger_uboot.py
# once UBOOT1.00 appears as /dev/sgN:
sudo python3 tools/flash_sectors_wsl.py --repo "$PWD" --name mytuning --out /tmp/misp-hack-flash
```

The generated `jluboottool` command list is also available in
`builds/tuning/mytuning_sectors/mytuning_jluboottool_commands.txt`.

---

## Troubleshooting

| Problem | What to check |
|---|---|
| Speaker not in `usbipd list` | Use a USB data cable, power the speaker on in normal mode, check it shows as `3654:4655` / COM3. |
| `usbipd bind` access denied | Run that command once in an elevated PowerShell. |
| UBOOT does not appear after trigger | Make sure the `3654:4655` device is attached to WSL and visible in `lsusb`; make sure `pyusb` is installed; run `trigger_uboot.py` again. |
| No `/dev/sgN` with model `UBOOT1.00` | Check the UBOOT device `4c4a:3442` is attached to WSL; check `modprobe vhci-hcd`; wait a moment and re-check `/sys/class/scsi_generic/`. |
| Flash worker waits forever for UBOOT | The USB attach or trigger failed; check `usbipd list` and the worker log path printed by the script. |
| Readback hash mismatch | Stop and do not unplug mid-write; re-run the flash after checking the manifest and cable connection. |

---

## Safety and recovery

- Only the changed 4 KiB sectors are written; the VM / settings region is not
  touched.
- Flash writes and readback verification have been tested on real hardware:
  baseline sectors matched the stock dump, readback SHA256 matched, the speaker
  rebooted normally, and audio playback confirmed the EQ change was audible.
- **Do not run `erasechip` or write a full 2 MB image.** The hardware
  `0x16EF` USB_KEY recovery path is still untested.
- Keep your own full backup dump safe. A patch is reversible by flashing a
  patch built from the stock values (or restoring sectors from your dump).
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
| `tools/flash_tuning.ps1` | One command (Windows+WSL2): attach, trigger UBOOT, flash, readback-verify, reset |
| `tools/flash_sectors_wsl.py` | WSL/Linux worker: baseline read, sector write, readback verify, reset |
| `tools/trigger_uboot.py` | Send the vendor USB control request that reboots the speaker into UBOOT1.00 |

## Reference docs

| Document | What it covers |
|---|---|
| `docs/README.md` | Index for the split technical documentation |
| `docs/stream-format.md` | `stream.bin` container, pipelines, CRC, sparse EQ table |
| `docs/media-dsp-chain.md` | Media signal chain, EQ / Dynamic EQ / Gain / EffectDev blocks |
| `docs/live-tuning.md` | USB CDC live tuning protocol, merge updates, readback, audible checks |
| `docs/topology-and-recovery.md` | Flash layout, recovery model, topology editability |
| `docs/tooling-and-build.md` | Editor, offline build path, EQ playground, proof-of-concept artifacts |
| `docs/flash-and-validation.md` | Flash environment, hardware validation, verification status, safety notes |
| `docs/media-nodes.md` | Machine-readable cheat sheet of every decoded parameter block |
| `docs/custom-tones.md` | Extract/decode WTS tones, prepare custom audio, package and flash `tone_en` |
| `docs/usb-dac-plan.md` | USB DAC (UAC) implementation plan, RAM feasibility check, board-support requirements, safety gates |
| `jl-uboot-tool/docs/how-to-enter-uboot.md` | How to enter the chip's USB download (UBOOT) mode |
| `jl-uboot-tool/docs/usb-loader-v2.md` | The USB loader protocol used to read / write flash |

---

## TODO

- Customize connections between existing nodes (topology editing).
- Fully custom nodes.
