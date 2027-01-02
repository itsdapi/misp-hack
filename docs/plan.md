# Speaker USB transport plan

Use the normal USB serial interface for detection, live tuning and entry into upgrade mode. Keep flash operations in the existing shared BR28 loader and verification code.

| Operation | Windows | macOS |
| --- | --- | --- |
| Detect and preview | COM via pyserial | USB serial for preview, retain libusb detection fallback |
| Enter UBOOT | JL701N CDC command | Keep the existing USB request until CDC is validated |
| Access UBOOT | Native Windows SCSI | libusb bulk transfers |

## Windows

1. Connect one powered speaker with a data cable. Detect VID/PID 3654:4655 without opening the COM port during background checks. No USB sharing or extra service is required.
2. Before switching, query basic information (0x400) and verify JL701N identity. Send [ENTER_UPGRADE_MODE](https://gitlab.zh-jieli.com/JL-Studio/SoundBox/701N/JL701N_SoundBox_1.0.0/-/blob/master/SDK/apps/common/config/include/cfg_tool.h#L94) (0x26) once. Wait for 4c4a:3442 and verify the BR28 UBOOT identity. Skip the switch if already in UBOOT.
3. Keep the elevated helper, full backup, write limits, readback verification and reset checks. Confirm normal enumeration after reset.

## Follow-up and acceptance

- Validate CDC entry on macOS with the packaged app before sharing the switch implementation. Verify permissions, disconnect timing and return to normal mode.
- Consider a serial-only tuning read separately. Compare its bytes with the stream extracted from a full backup. Preserve full backups for writes and recovery.
- On each platform test missing, busy, ambiguous and unexpected devices, a powered-on speaker and an existing UBOOT device. Reject ambiguous targets and never automatically repeat a switch after a timeout.
- Verify live preview by listening and restoring the original settings. Verify a reversible tuning edit and its restoration by readback. Account for runtime VM changes separately.
