# Flash environment, hardware validation and verification status

## Hardware validation

A high-cut EQ validation patch (working file under gitignored `tests/`) provides an end-to-end hardware test. It lowers the Media low-pass filters to 1000 Hz and cuts the high-frequency boost bands to -24 dB. It is a validation patch, not a tuning baseline.

Observed results:

- Changed sectors: 3 (`281`, `283`, `284` at `0x119000`, `0x11b000`, `0x11c000`).
- Baseline reads of those sectors matched the stock dump byte-for-byte.
- Only those 4 KiB sectors were erased/written; the VM / settings region was untouched.
- Readback of all three sectors matched the patched sector SHA256 exactly.
- The chip reset, re-enumerated as normal USB `3654:4655` (COM3), and booted normally.
- Audio playback confirmed the high-cut EQ effect was applied on the device.

Build and flash pattern for a validation patch:

```bash
python3 tools/build_tuning.py <validation_patch.json> --name high_cut
pwsh tools/flash_tuning.ps1 -Name high_cut
```

The validation patch was a working file under gitignored `tests/`; tracked
minimal smoke-test patches are in `examples/` (see `README.md`).

## Flash environment

Flashing requires **Linux** (or WSL2 with USB passthrough). Plain Windows cannot do it:

- Windows binds the speaker to `usbser.sys`, exposing it as COM3 (CDC-ACM), and `usbser.sys` does not pass the raw vendor control transfer needed to trigger UBOOT.
- After UBOOT triggers, the device enumerates as SCSI (`4c4a:3442`, `UBOOT1.00`). Windows sees it as a disk, while `jluboottool.py` requires `/dev/sgN`, which is Linux-only.

Tested setup:

- Windows 11 host
- WSL2 with Arch
- `usbipd-win` 5.3.0 to share the USB device into WSL
- `vhci-hcd` kernel module loaded as root inside WSL
- `pyusb` (`python-usb` on Arch) plus `jl-uboot-tool/requirements.txt`

The UBOOT trigger is a vendor control request sent to the normal-mode speaker (`3654:4655`): `bmRequestType=0x83`, `bRequest=0`, `wValue=0xFC`, `wIndex=0xFE`. A USBError/disconnect during the transfer is expected because the device immediately reboots. It re-enumerates as `4c4a:3442` (`UBOOT1.00`); after attaching to WSL, `/dev/sgN` appears and `jluboottool.py` loads the BR28 loader.

One-command Windows + WSL2 flash path:

```powershell
# 1. Build patched stream.bin, full image, sectors and manifest
python3 tools/build_tuning.py my_tuning.json --name mytuning

# 2. Attach, trigger UBOOT, baseline-read, write changed sectors, verify, reset
pwsh tools/flash_tuning.ps1 -Name mytuning
```

`tools/flash_tuning.ps1` uses `tools/flash_sectors_wsl.py` (run as root in WSL) and `tools/trigger_uboot.py`. The initial `usbipd bind` may require an elevated PowerShell once; subsequent runs work normally.

Bare Linux works directly with usbfs and `/dev/sgN`, without passthrough: run `tools/trigger_uboot.py` and then `tools/flash_sectors_wsl.py --repo <repo> --name <name> --out <dir>`.

## Verification status

**Verified offline (byte-for-byte, in software):**

1. Patch JSON → `stream.bin` edit → byte-level diff matches the intended change.
2. Edited `stream.bin` → full 2 MB image → decrypt → unpack → the embedded `stream.bin` is byte-identical to the edited file.
3. Full image → 4 KiB sector extraction → sector hashes match the intended values.
4. `stream_tool.py verify` re-parses the edited file and confirms the descriptor table, section boundaries, and stored CRC are unchanged.

**Verified on real hardware:**

1. The vendor USB control transfer triggers UBOOT1.00; the BR28 loader uploads and flash access works.
2. Baseline reads of the target sectors match the stock dump.
3. Writing only the changed 4 KiB sectors succeeds and readback SHA256 matches the built sector files.
4. Reset returns the speaker to normal USB mode (COM3) and the speaker boots.
5. Audio playback confirms the EQ change is audible on the device.

**Not verified:**

1. The `0x16EF` USB_KEY hardware recovery path.
2. Whole-chip erase or full 2 MB image writes. The validated path writes only changed 4 KiB sectors.
3. Exhaustive regression of buttons, charging, Bluetooth, and all runtime modes after flashing.
4. Hardware validation of individual patch classes other than the EQ validation patch (such as Dynamic EQ, EffectDev, VBass, or tone replacement).

## Safety status

- Validated hardware write path: changed 4 KiB sectors only, through UBOOT. The VM / settings region is not touched.
- The stock 2 MB dump is preserved and hash-verified (`bddb5ec7…71f5550`).
- The `0x16EF` USB_KEY hardware recovery path is untested. `erasechip` and full-image writes have no verified recovery path.
- A full flash backup should be taken before any write.

