# Hardware backup and flash validation

Desktop hardware operations are supported on Windows. For the macOS Terminal workflow, see [macOS and Linux](#experimental-macos-and-linux-cli). See the [README for connection, input and command requirements](../README.md#windows-hardware-prerequisites).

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

## Recovery limits

The tested write scope is changed resource sectors. The boot area, application bytes and VM/settings data are outside that scope. Keep the verified original 2 MiB backup. A reverse plan can restore verified resources while the device still enters maintenance mode. Whole-chip erase and the hardware USB_KEY recovery path remain unverified. See [flash layout and recovery](topology-and-recovery.md).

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

On the same Apple Silicon Mac, standard-mode RAM preview of the EQ75 high
cut and restoration each received 14/14 batch acknowledgements. The listener
confirmed an audible change. The live encoder skipped band indices 10 and 11.
The edited band was index 8.

A separate Terminal test of the Studio Python backend used the speaker's
live double read and restricted each write pass to 0x119000 and 0x11B000.
The EQ75 example changed eight bytes. Both sectors passed immediate readback
on both passes. After each reset the normal USB serial channel returned the
expected 19,689-byte stream (high cut 2d66ca68…e86bb0, restored a503e3e7…1cacd5).
Both restored sectors hashed identically to the initial backup. The test
preserved live state outside the tuning entry, including 49 bytes that differed
from the earlier backup in sector 293. The desktop GUI was not tested.
