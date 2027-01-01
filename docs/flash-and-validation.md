# Backup, flashing and recovery

**Flashing can brick the speaker.** Keep a verified backup of this exact device.
Only changed resource sectors have been tested. Read [recovery limits](#recovery-limits) before writing.

[Windows CLI](#windows-hardware-prerequisites) · [macOS and Linux CLI](#experimental-macos-and-linux-cli) · [Troubleshooting](#troubleshooting) · [Validation results](#native-windows-hardware-results)

Run commands from the repository root.

## Windows hardware prerequisites

**Start with the speaker powered off. Connect it directly to Windows with a USB data cable and leave the power button alone.** Wait until Windows detects exactly one Xiaomi Sound Party (MDZ-39-DB) as USB `3654:4655`. Its serial port can be any COM number. Leave the cable connected while switching modes, backing up or flashing.

- Tested with Windows 11 x64, Python 3.14.2 and [usbipd-win 5.3](https://github.com/dorssel/usbipd-win/releases). The local usbipd-win service handles the switch to UBOOT. Windows then reads and writes the flash through its native storage driver.
- From the repository root, run `python -m pip install pyserial PyYAML pycryptodomex tqdm`. `pyserial` is used for live tuning and reading the running configuration.
- Use an **administrator PowerShell** for backup and flash operations. Run `usbipd list` and find the single line for `3654:4655`. If it says `Not shared`, run `usbipd bind --busid <BUSID>` using that line’s bus ID. The workflow expects the device to show as `Shared`. Keep the Windows serial and storage drivers installed.
- For a hardware write, keep a fresh, verified **2 MiB backup of the same speaker** as the build baseline. Use a compatible tuning JSON from this repository’s tools or examples. The flash input is the generated `*_flash_plan.json`, together with its original baseline and target images. Keep those files at the paths recorded in the plan. The tool checks the live baseline of every target sector before erasing any sector.

## Back up the speaker

Use a new output path in administrator PowerShell.

```powershell
python tools/uboot.py dump --switch builds/my-speaker-backup.bin
```

The command switches to UBOOT (`4c4a:3442`), checks the device identity through Windows SCSI and compares two full reads in memory. If they match, it saves one 2 MiB image and reports its SHA-256. Pass a new directory instead of a `.bin` path to have the tool name the image with a timestamp and ID. Continue once the speaker has returned to `3654:4655`. Keep the verified image for recovery. The images in `reference/dumps/` serve as references for offline work.

## Build a tuning patch

Choose a [patch](../examples/) or [prepare your own](stream-format.md#offline-editing).
The following example applies a −24 dB low shelf at 1 kHz to EQ77 band 8.
It affects both modes because they share the same block. Use a fresh build name for each write.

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

## Flash the plan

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

## Recovery limits

The JL701N has no A/B firmware slots or automatic application rollback.
If ordinary USB still works, use a fresh dump and the desired resource image
with `tools/build_sector_patch.py` to prepare a reverse plan. Both images
must agree outside the resource region.

**Never use `erasechip` or write a whole image.** Power loss can corrupt a sector.
If the application stops enumerating over USB, the usual UBOOT trigger is
unavailable. Neither the Boot ROM fallback nor the `0x16EF` USB_KEY entry
path has been verified on this speaker. Leave boot, application and VM sectors intact.

<details>
<summary>International reference image layout (decrypted, 2 MiB)</summary>

| Range | Contents |
|---|---|
| `0x000000..0x001FFF` | flash header, `uboot.boot` SPL, `isd_config.ini` (8 KiB) |
| `0x002000..0x0ECF1F` | `app_area_head` (0x100 B) + `app.bin` (962,080 B) |
| `0x0ECF20..0x11E349` | resource area (`tone_en`, `cfg_tool.bin`, `p11_code.bin`, `stream.bin`) |
| `0x11E34A..0x122FFF` | 0xFF padding before VM (~19.2 KiB) |
| `0x123000..0x124FFF` | VM / settings region (8 KiB) |
| `0x1FE000..0x1FEFFF` | additional non-0xFF area (not yet analyzed) |

These offsets are sample-specific. The builder derives sector locations from the target backup.

</details>

## Native Windows hardware results

- With the speaker powered off and the USB data cable connected, Windows enumerated ordinary mode as `3654:4655`. The local USB/IP request switched the device to `4c4a:3442`, where Windows exposed a `BR28 UBOOT1.00` storage interface.
- Two independent 2 MiB reads matched byte-for-byte. The SHA-256 of this speaker’s backup was `41ac1fa2c977dafda1e1d816057c142f914f8cdd5e70e9867823eb8d857a5345`. Its differences from the repository reference were confined to settings sector 292.
- The [EQ77 example](../examples/eq77_low_cut.json) used the verified device backup as the baseline. Its full target image differed by 17 bytes across sectors 281 and 283 at `0x119000` and `0x11b000`. Both baseline sectors matched before erase and each 4 KiB readback matched the target exactly.
- The reset request returned WinError 121 and the speaker re-enumerated in ordinary mode. The 19,689-byte `stream.bin` subsequently read through the Windows serial port matched the build byte-for-byte, with SHA-256 `becd3572495a1d5e782861b2e1afada20e1f1dd7575cb972a25161502274bb23`. This example’s audible response remains unverified.

A separate earlier high-cut hardware test verified sectors 281, 283 and 284 and confirmed an audible EQ change. That test used a local patch under `tests/`; the tracked EQ77 example above has its own native flash and readback results.

### China retail sample results

- Pre-write serial read of the 19,696-byte `stream.bin` matched the verified China backup stream (SHA-256 `1816790d…4b32c`).
- The China EQ77 plan wrote and read back sectors 281 (`0x119000`) and 284 (`0x11C000`) exactly. After reset, the serial `stream.bin` matched the patched build byte-for-byte (SHA-256 `8e15eacc…f1687`).
- The reverse plan then restored both sectors through the same UBOOT path, with exact baseline and readback matches. After reset, the serial `stream.bin` matched the stock stream again.
- A final read-only 2 MiB dump matched the original backup everywhere outside the runtime VM/settings sectors 291 and 292 (`0x123000`–`0x124FFF`); the two written resource sectors matched the stock backup exactly. The VM/settings changes are expected post-boot state and were never in the write scope.

## Offline checks

- The edited `stream.bin` can be parsed again and its descriptor table, section boundaries and stored CRC field are preserved.
- Extracting the embedded `stream.bin` from the rebuilt full image returns the exact edited bytes.
- The flash plan records the baseline and target images, their full SHA-256 hashes and the exact changed sector offsets. The builder and writer derive the exact resource area from the image's own JLFS entries (`app_dir_head` → `app_area_head` → contiguous resource entries ending at `stream.bin`) and reject changes outside it. There are no per-region layout constants: the parsed range is `0x0ECF20`–`0x11E34A` for the international backup and `0x0ECE64`–`0x11E3DF` for the China backup, and unparsed bytes after the resource chain (including the China tail at `0x11EFE0`–`0x11EFFF`) are never in scope.
- Studio applies the complete selected tuning to the image read and verified in the current device session. It derives write addresses from that image, requires byte-for-byte equality outside its `stream.bin` entry, and skips sectors that already match. The separate Windows `flash` command still compares the device with its prebuilt target before erasing any sector, excluding the tuning scope and runtime VM/settings area.
- The writer checks all target baseline sectors before the first erase. After each write it checks the readback before starting the next sector.
- China offline validation against a verified 2 MiB backup (`builds/china-backup`, SHA-256 `9e76081da578513f379dc2410e15ea20eb0ab5e828b49f7f99b9dec3a620eaca`) used the same-size EQ77 patch. The rebuilt image changed 17 bytes in sectors 281 and 284, the embedded 19,696-byte `stream.bin` matched the expected SHA-256 `8e15eacc…f1687`, and all bytes outside `0x1196CF`–`0x11E3DF` were preserved, including the 15 non-`0xFF` bytes at `0x11EFE0`–`0x11EFFF`. The Windows writer validated the China plan and rejected out-of-scope changes at `0x11E3DF`, `0x11EFE0` and `0x123000`. The Studio sound-flash path now derives the `stream.bin` entry range and sectors from the same structural layout detector, so it handles international and China images through the same code path.

## Experimental macOS and Linux CLI

The desktop flashing workflow is validated on Windows. The experimental CLI
uses PyUSB and libusb 1.0. On macOS install libusb with Homebrew. On Linux
install the distribution's libusb 1.0 runtime. From the repository root run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyusb PyYAML pyserial
.venv/bin/python -m unittest discover -s tools -p test_usb_uboot.py
.venv/bin/python tools/uboot.py devices
.venv/bin/python tools/uboot.py ready
```

Connect one powered-off speaker directly with a data cable. Leave its power
button untouched. An empty device list means libusb found neither expected
USB ID. On macOS compare with `ioreg -p IOUSB -w0`. The `ready` command
checks for eight FF bytes from the normal-mode device without rebooting it.

On Linux the following stages need hardware validation. On macOS use the Terminal launcher below for backup. Run them individually and
stop on errors. `enter` changes USB mode. Dismiss disk initialization prompts.
`probe` checks the BR28 identity. `dump` uploads a temporary loader to RAM,
reads 2 MiB twice, saves matching reads to a new file and requests reset.
The OS may already own the mass-storage interface. Driver detachment requires an explicit macOS backup option. The generic CLI flash command remains disabled on both platforms.

```sh
.venv/bin/python tools/uboot.py enter
.venv/bin/python tools/uboot.py probe
.venv/bin/python tools/uboot.py dump speaker-backup.bin
```

The [hardware package](../tools/hardware/) is shared by the CLI and Studio.
`backend.py` selects the host implementation. Each of `windows/`, `macos/`
and `linux/` defines its own capabilities and driver handling in `backend.py`.
macOS and Linux share the USB protocol in `transports/libusb.py`.
Windows uses its own SCSI and USB/IP modules.
`session.py` handles discovery, loader lifetime, keepalive and reset.
`core.py` verifies device identity, backups and sector writes.
Studio decides which tuning changes to apply in `misp/sound_flash.py`.
The Windows CLI name remains available for existing scripts.

### Apple Silicon test results

On macOS 27.2.1, a USB hub exposed the normal serial interface. The readiness
check passed and the mode switch produced BR28UBOOT1.00 (4c4a:3442).
The switch can return a USB pipe error during disconnect. Only subsequent
UBOOT discovery confirms success.

**Verified backup path:** From Apple Terminal run `./tools/hardware/macos/backup.command`
with the virtual environment above. The launcher uses sudo and libusb
(`dump --switch --detach`). On this Mac it verified BR28 UBOOT1.00, uploaded
the loader to RAM, identified flash 0x856015 and saved two matching 2 MiB
reads as one image. The reset produced a pipe error followed by successful
normal-mode readiness. The saved file hash matched the in-memory hash.
See the similar
[Terminal vs GUI report](https://github.com/ArcaneLantern/fx30-open-gate-test/issues/22).

When launched via an AppleScript administrator dialog the libusb interface claim failed. A separate native IOUSBHost test used
device capture and configuration, but opening IOUSBHostInterface returned
0xe00002c9 at 0.1, 0.5 and 1.5 second discovery delays, even with administrator
privileges. No INQUIRY, loader upload or flash read succeeded in this test.
The speaker returned to normal mode automatically.

For development, build the optional native pipe adapter from the repo root
with the macOS SDK. The experimental macOS dump option `--capture` uses this
library and temporarily takes exclusive control of the matching USB device.

```sh
clang -fobjc-arc -dynamiclib -framework Foundation -framework IOKit -framework IOUSBHost tools/hardware/macos/experimental/usb.m -o tools/hardware/macos/experimental/usb.dylib
```

### Studio backend verification on macOS

For RAM-only Preview tests, see [EQ measurements](eq-tail-analysis.md).
The following results concern persistent writes.
A separate Terminal test of the Studio Python backend used the speaker's
live double read and restricted each write pass to 0x119000 and 0x11B000.
The EQ75 example changed eight bytes. Both sectors passed immediate readback
on both passes. After each reset the normal USB serial channel returned the
expected 19,689-byte stream (high cut 2d66ca68…e86bb0, restored a503e3e7…1cacd5).
Both restored sectors hashed identically to the initial backup. The test
preserved live state outside the tuning entry, including 49 bytes that differed
from the earlier backup in sector 293. The desktop GUI was not tested.
