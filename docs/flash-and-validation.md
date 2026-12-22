# Hardware backup and flash validation

The supported workflow uses Windows. See the [README for connection, input and command requirements](../README.md#windows-hardware-prerequisites).

## Native Windows hardware results

- With the speaker powered off and the USB data cable connected, Windows enumerated ordinary mode as `3654:4655`. The local USB/IP request switched the device to `4c4a:3442`, where Windows exposed a `BR28 UBOOT1.00` storage interface.
- Two independent 2 MiB reads matched byte-for-byte. The SHA-256 of this speaker’s backup was `41ac1fa2c977dafda1e1d816057c142f914f8cdd5e70e9867823eb8d857a5345`. Its differences from the repository reference were confined to settings sector 292.
- The [EQ77 example](../examples/eq77_low_cut.json) used the verified device backup as the baseline. Its full target image differed by 17 bytes across sectors 281 and 283 at `0x119000` and `0x11b000`. Both baseline sectors matched before erase and each 4 KiB readback matched the target exactly.
- The reset request returned WinError 121 and the speaker re-enumerated in ordinary mode. The 19,689-byte `stream.bin` subsequently read through the Windows serial port matched the build byte-for-byte, with SHA-256 `becd3572495a1d5e782861b2e1afada20e1f1dd7575cb972a25161502274bb23`. This example’s audible response remains unverified.

A separate earlier high-cut hardware test verified sectors 281, 283 and 284 and confirmed an audible EQ change. That test used a local patch under `tests/`; the tracked EQ77 example above has its own native flash and readback results.

## Offline checks

- The edited `stream.bin` can be parsed again and its descriptor table, section boundaries and stored CRC field are preserved.
- Extracting the embedded `stream.bin` from the rebuilt full image returns the exact edited bytes.
- The flash plan records the baseline and target images, their full SHA-256 hashes and the exact changed sector offsets. The builder and writer reject byte changes outside the resource region `0x0ECF20`–`0x122FFF`.
- The writer checks all target baseline sectors before the first erase. After each write it checks the readback before starting the next sector.

## Recovery limits

The tested write scope is changed resource sectors. The boot area, application bytes and VM/settings data are outside that scope. Keep both original 2 MiB backups. A reverse plan can restore verified resources while the device still enters maintenance mode. Whole-chip erase and the hardware USB_KEY recovery path remain unverified. See [flash layout and recovery](topology-and-recovery.md).
