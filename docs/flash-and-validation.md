# Backup, Flashing and Recovery

**Flashing can brick the speaker.** Keep a verified backup of this exact device. Only changed resource sectors have been tested. Read [recovery limits](#recovery-limits) before writing.

[Windows CLI](#windows-hardware-prerequisites) · [macOS and Linux CLI](#macos-and-linux-cli) · [Troubleshooting](#troubleshooting) · [Validation results](#validation-results)

Run commands from the repository root.

## Windows Hardware Prerequisites

**Start with the speaker powered off. Connect it directly to Windows with a USB data cable and leave the power button alone.** Wait until Windows detects exactly one Xiaomi Sound Party (MDZ-39-DB) as USB `3654:4655`. Its serial port can be any COM number. Leave the cable connected while switching modes, backing up or flashing.

- Tested with Windows 11 x64, Python 3.14.2 and [usbipd-win 5.3](https://github.com/dorssel/usbipd-win/releases). The local usbipd-win service handles the switch to UBOOT; Windows then reads and writes flash through its native storage driver.
- Install dependencies from the repository root: `python -m pip install pyserial PyYAML pycryptodomex tqdm`.
- Use an **administrator PowerShell** for backup and flash operations. Run `usbipd list` and find the single line for `3654:4655`. If it says `Not shared`, run `usbipd bind --busid <BUSID>`. The workflow expects the device to show as `Shared`. Keep the Windows serial and storage drivers installed.
- For a hardware write, keep a fresh, verified **2 MiB backup of the same speaker** as the build baseline. Use a compatible tuning JSON from this repository's tools or examples. The flash input is the generated `*_flash_plan.json` together with its baseline and target images at the paths recorded in the plan. The tool checks the live baseline of every target sector before erasing any sector.

## Back Up the Speaker

Use a new output path in administrator PowerShell:

```powershell
python tools/uboot.py dump --switch builds/my-speaker-backup.bin
```

The command switches to UBOOT (`4c4a:3442`), checks device identity through Windows SCSI and compares two full reads in memory. If they match, it saves one 2 MiB image and reports its SHA-256. Pass a new directory instead of a `.bin` path to have the image named with a timestamp and ID. Continue once the speaker has returned to `3654:4655`. Keep the verified image for recovery.

## Build a Tuning Patch

[Prepare a patch](stream-format.md#offline-editing). Use a fresh build name for each write.

```powershell
python tools/build_tuning.py patch.json --name my_tune --stock builds/my-speaker-backup.bin
python tools/stream_tool.py verify builds/tuning/my_tune_stream.bin
```

| Output | Path |
|---|---|
| Patched `stream.bin` | `builds/tuning/my_tune_stream.bin` |
| Full 2 MiB target image | `builds/tuning/my_tune_full.bin` |
| Changed 4 KiB sectors, manifest and flash plan | `builds/tuning/my_tune_sectors/` |

The build checks that the target image contains the exact patched `stream.bin`. `--stock` must point to your own verified backup; no firmware image is bundled in this repository.

## Flash the Plan

Keep the speaker in the [same USB-only starting state](#windows-hardware-prerequisites). Use a fresh build name for each write. From administrator PowerShell:

```powershell
python tools/uboot.py flash --switch builds/tuning/my_tune_sectors/my_tune_flash_plan.json
```

Before erasing anything, the command extracts the current device firmware with two matching 2 MiB reads and checks that it matches the firmware about to be flashed outside the tuning region. Any mismatch stops immediately with no sector erased; runtime VM/settings state is ignored. It then compares all target sectors with the baseline, erases, writes and verifies each changed 4 KiB sector before continuing. A successful flash reports `PASS: baseline and readback verified for every planned sector.` Verify that the speaker returns to ordinary USB mode before using the serial port.

Check the persisted configuration after reboot:

```powershell
python tools/cfg_tool_probe.py file auto 1 builds/tuning/my_tune_readback.bin
Get-FileHash builds/tuning/my_tune_stream.bin, builds/tuning/my_tune_readback.bin
```

## Troubleshooting

| Problem | What to check |
|---|---|
| No `3654:4655` in `usbipd list` | Keep the power button untouched; verify the USB data cable, host port and USB enumeration. |
| Speaker is `Not shared` | Run `usbipd bind --busid <BUSID>` in administrator PowerShell for the current bus ID. |
| No UBOOT after the switch | Check `usbipd list`; appearance of `4c4a:3442` determines whether the switch succeeded. |
| UBOOT appears, disk cannot be opened | Check administrator privileges and confirm Windows uses its storage driver for UBOOT. |
| Baseline mismatch | Take a new verified backup and build from that image; the flasher stops before erase. |
| Write or readback failure | Stop and keep the cable connected; preserve the original backup and captures before recovering. |
| Reset reports WinError 121 | Check whether `3654:4655` has reappeared; the reset can disconnect UBOOT before the host receives a reply. |

## Recovery Limits

The JL701N has no A/B firmware slots or automatic application rollback. If ordinary USB still works, use a fresh dump and the desired resource image with `tools/build_sector_patch.py` to prepare a reverse plan. Both images must agree outside the resource region.

**Never use `erasechip` or write a whole image.** Power loss can corrupt a sector. If the application stops enumerating over USB, the usual UBOOT trigger is unavailable. Neither the Boot ROM fallback nor the `0x16EF` USB_KEY entry path has been verified on this speaker. Leave boot, application and VM sectors intact.

<details>
<summary>Reference image layout (decrypted, 2 MiB)</summary>

| Range | Contents |
|---|---|
| `0x000000..0x001FFF` | flash header, `uboot.boot` SPL, `isd_config.ini` (8 KiB) |
| `0x002000..0x0ECF1F` | `app_area_head` (0x100 B) + `app.bin` (962,080 B) |
| `0x0ECF20..0x11E349` | resource area (`tone_en`, `cfg_tool.bin`, `p11_code.bin`, `stream.bin`) |
| `0x11E34A..0x122FFF` | `0xFF` padding before VM (~19.2 KiB) |
| `0x123000..0x124FFF` | VM / settings region (8 KiB) |
| `0x1FE000..0x1FEFFF` | additional non-`0xFF` area (not analyzed) |

Offsets are sample-specific; the builder derives sector locations from the target backup.

</details>

## macOS and Linux CLI

The desktop flashing workflow is validated on Windows. The experimental CLI uses PyUSB and libusb 1.0. On macOS install libusb with Homebrew; on Linux install the distribution's libusb 1.0 runtime.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyusb PyYAML pyserial
.venv/bin/python -m unittest discover -s tests -t . -p test_usb_uboot.py
.venv/bin/python tools/uboot.py devices
.venv/bin/python tools/uboot.py ready
```

Connect one powered-off speaker directly with a data cable and leave the power button untouched. An empty device list means libusb found neither expected USB ID; on macOS compare with `ioreg -p IOUSB -w0`. `ready` checks for eight FF bytes from the normal-mode device without rebooting it.

On Linux the following stages need hardware validation. On macOS use the Terminal launcher below for backup. Run commands individually and stop on errors. `enter` changes USB mode; dismiss disk initialization prompts. `probe` checks the BR28 identity. `dump` uploads a temporary loader to RAM, reads 2 MiB twice, saves matching reads to a new file and requests reset. Driver detachment requires an explicit macOS backup option. The generic CLI flash command remains disabled on both platforms.

```sh
.venv/bin/python tools/uboot.py enter
.venv/bin/python tools/uboot.py probe
.venv/bin/python tools/uboot.py dump speaker-backup.bin
```

On macOS, `./tools/hardware/macos/backup.command` runs the backup with sudo and libusb (`dump --switch --detach`).

The [hardware package](../tools/hardware/) is shared by the CLI and Studio. `backend.py` selects the host implementation; each of `windows/`, `macos/` and `linux/` defines its capabilities and driver handling. macOS and Linux share the USB protocol in `transports/libusb.py`; Windows uses its own SCSI and USB/IP modules. `session.py` handles discovery, loader lifetime, keepalive and reset; `core.py` verifies device identity, backups and sector writes. Studio decides which tuning changes to apply in `misp/sound_flash.py`.

## Validation Results

- **Windows, international sample:** two matching 2 MiB reads verified the backup. The EQ77 example changed 17 bytes in sectors 281 and 283; baseline matched before erase and both readbacks matched exactly. After reset, the 19,689-byte `stream.bin` read over serial matched the build byte-for-byte.
- **China retail sample:** backup, flash, readback and reverse restore all verified. After restoring, the serial `stream.bin` matched stock; a final dump matched the original outside the runtime VM/settings sectors (expected post-boot state).
- **Offline checks:** edited `stream.bin` re-parses with descriptor table, section boundaries and stored CRC preserved; extracting it from the rebuilt image returns exact edited bytes. The flash plan records baselines, targets, hashes and changed sectors. The builder derives the resource range from the image's own JLFS entries (`0x0ECF20`–`0x11E34A` international, `0x0ECE64`–`0x11E3DF` China) and never touches unparsed bytes after the resource chain. The flasher checks all baseline sectors before the first erase and verifies each readback before the next sector. Studio applies tuning to the image read and verified in the current session, requires equality outside its `stream.bin` entry, and skips matching sectors.
- **macOS:** the backup path was verified on Apple Silicon (BR28 UBOOT1.00, flash `0x856015`, two matching 2 MiB reads, normal-mode readiness after reset). The Studio backend was verified with RAM-only Preview and persistent writes at `0x119000`/`0x11B000`; readback matched and sectors restored to the backup. The desktop GUI flash flow was not tested on macOS.
- **RAM-only Preview:** see [EQ measurements](eq-tail-analysis.md).
