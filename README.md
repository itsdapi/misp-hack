# misp-hack

Xiaomi Sound Party (MDZ-39-DB) firmware analysis, tuning tools and patches.

Reverse-engineers the JieLi JL7016C6 (JL701N / BR28) audio DSP tuning in the
speaker's 2 MB internal flash, and provides safe in-place editors for the
`stream.bin` parameter blocks that control the EQ / DSP chain.

## Quickstart

```bash
git clone https://github.com/itsdapi/misp-hack.git
cd misp-hack

# Verify the stock dump parses (expect exit 0)
python3 tools/stream_tool.py verify unpacked/files/stream.bin

# Build the bass proof-of-concept image (expect SHA256 86b0c5fe...)
python3 tools/build_tuning.py tests/bass_poc_patch.json --name poc

# Check the result
shasum -a 256 builds/tuning/poc_full.bin
```

Pure Python 3. No pip install — `crcmod` is vendored in `tools/_vendored/`.

## Tuning workflow

1. Open `tools/eq_playground.html` in a browser to tune the six Media EQ nodes
   with draggable band handles, or `tools/vbass_playground.html` for the
   virtual bass generator.
2. Copy the patch JSON the page emits.
3. Save it to a file (e.g. `my_tuning.json`).
4. Run `python3 tools/build_tuning.py my_tuning.json --name mytuning`.

That produces:

| Output | Path |
|---|---|
| Patched `stream.bin` | `builds/tuning/mytuning_stream.bin` |
| Full 2 MB image | `builds/tuning/mytuning_full.bin` |
| 4 KiB sector files + `jluboottool` command list | `builds/tuning/mytuning_sectors/` |

The sector files are what you actually write to flash. Writing only the changed
sectors avoids touching the VM / settings region.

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

## Reference docs

| Document | What it covers |
|---|---|
| `STREAM_TUNING_REPORT.md` | Full technical report: `stream.bin` format, decoded Media chain, EQ / Dynamic EQ / MDRC / DRC / EffectDev values, CRC, type-7 table, verification status |
| `MEDIA_NODES.md` | Machine-readable cheat sheet of every decoded parameter block |
| `jl-uboot-tool/docs/how-to-enter-uboot.md` | How to enter the chip's USB download (UBOOT) mode |
| `jl-uboot-tool/docs/usb-loader-v2.md` | The USB loader protocol used to read / write flash |

## Flash environment

Flashing requires Linux (or WSL2 with USB passthrough on Windows). Plain
Windows cannot do it — the speaker is bound to `usbser.sys` and the UBOOT
trigger needs raw usbfs access.

Proven setup: Windows 11 host + WSL2 (Arch) + `usbipd-win` 5.3.0 + `vhci-hcd`.

The `0x16EF` USB_KEY hardware recovery path should be prepared and verified
before any flash.

## Safety status

- No firmware write has been performed. All work is offline / in software.
- The stock 2 MB dump is preserved and hash-verified.
- The full offline chain (patch JSON → stream.bin edit → full image → decrypt →
  unpack → sector extraction) is verified byte-for-byte.
- The real end-to-end flash test (write to the actual speaker, read back, hash
  verify, reboot, audible check) still requires the speaker connected and
  explicit user approval.
