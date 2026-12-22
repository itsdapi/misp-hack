# Flash layout, recovery model and topology editability

## Firmware and recovery model

The speaker does not run Linux/Android: there is no user/kernel split, no
process isolation and no A/B slot or automatic app rollback. It is a single
bare-metal/RTOS firmware image on the JieLi JL701N (BR28), alongside the Boot
ROM and second-stage `uboot.boot` in the first 8 KiB of flash.

Stock 2 MB flash layout (decrypted image):

| Range | Contents |
|---|---|
| `0x000000..0x001FFF` | flash header, `uboot.boot` SPL, `isd_config.ini` (8 KiB) |
| `0x002000..0x0ECF1F` | `app_area_head` (0x100 B) + `app.bin` (962,080 B) |
| `0x0ECF20..0x11E349` | resource area (`tone_en`, `cfg_tool.bin`, `p11_code.bin`, `stream.bin`) |
| `0x11E34A..0x122FFF` | 0xFF padding before VM (~19.2 KiB) |
| `0x123000..0x124FFF` | VM / settings region (8 KiB) |
| `0x1FE000..0x1FEFFF` | additional non-0xFF area (not yet analyzed) |

What is verified for recovery:

- With the speaker powered off and USB data connected, the normal USB interface
  `3654:4655` can enumerate. The [Windows maintenance tool](windows-native.md)
  uses the local USB/IP service to switch to UBOOT1.00 (`4c4a:3442`) and
  opens its Windows storage interface.
- In UBOOT, the BR28 loader can read, erase and write 4 KiB sectors. Baseline
  read, write and readback verification succeeded on the resource area and
  stock values were restored byte-for-byte.
- Only resource-area sectors have been written on real hardware so far.
  Writing/restoring `app.bin` sectors or the top/SPL area has not been tested.

What is not verified / where brick risk remains:

- If `app.bin` code no longer boots or never enumerates USB, the normal-mode
  trigger cannot be sent. JieLi's `jl-uboot-tool` notes say the Boot ROM enters
  USB download mode when flash has no valid firmware (blank/corrupted boot
  area), but that automatic fallback has not been tested on this hardware.
- The hardware `0x16EF` USB_KEY entry path (JieLi updater dongle / bit-banged
  USB key with bus isolation) is also untested.
- `erasechip`, whole-chip erase and full 2 MB writes have no verified recovery
  path. A power loss during an erase/write can corrupt a sector.

Therefore: modifying only resource sectors (`stream.bin`, `tone_en`) while
keeping the top 8 KiB, `app.bin` and VM region intact is the verified-risk
envelope. Original stock sectors can be restored through the same verified
UBOOT path as long as the app still reaches normal-mode USB. Large firmware
changes to `app.bin` or the boot area can brick the unit unless a hardware
recovery path is first verified.

## Can the DSP topology be changed?

Live mode cannot change topology: `EFF_ADJ_CMD` only calls
`jlstream_set_node_param()` for existing pipeline nodes; it cannot add,
remove or rewire nodes.

Offline, `stream.bin` does contain the graph:

- Section 0 holds all pipeline link lists. Each pipeline record is
  `u16 pipeline_uuid`, `u16 length`, followed by `length/8` links of 8 bytes:
  `out_uuid u16, out_number u8, out_port u8, in_uuid u16, in_number u8,
  in_port u8`. Media (`0x1408`) has 68 links over 32 nodes.
- A node instance is identified by `(uuid, subid)`: `uuid` selects the node
  implementation compiled into the firmware, `subid` is the instance number.
- Section 2 maps `(uuid, subid)` to the 16-byte node name. Section 5
  descriptors look up parameter blocks by `mode_index`, `JBHash16(name)` and
  `config_index` (not by descriptor `type`). Section 7 is the redirect map.
- Runtime uses sections 0, 2, 3, 5 and 7; sections 4, 6, 8 and 10 appear to be
  metadata / PC-tool visual data (not all runtime use is confirmed). Section 3
  stores the graph CRC (`0x753e`) only for the PC tool's online check; the
  runtime does not recompute it from file bytes.

Feasibility by operation type:

1. **Parameter edits within the existing graph** — verified live and offline.
2. **Rewire/reorder existing node instances** (no new nodes) — plausible:
   edit section 0 links (and section lengths) while keeping the same node ids,
   names and descriptors. Example: swap two adjacent nodes, move a bypassed
   node, or reroute a branch. Port/channel format compatibility, app-expected
   endpoints (`A2DP_RX7`, `IIS0_TX1`, `Vol_BtmMusic`, mode/energy nodes, etc.)
   and memory/CPU limits must still hold. This is untested on hardware.
3. **Add/remove node instances** — harder: needs new `(uuid, subid)`, name-table
   entry, descriptors and parameter blocks for every mode/config, and likely a
   larger `stream.bin`. The outer resource entry size/offset/CRC and resource
   encryption must be rebuilt, and the resource area only has ~19.2 KiB of
   slack before the VM region (whether the partition may grow there is
   unverified). Node types must already exist in the firmware; new DSP
   algorithms cannot be added from `stream.bin`.
4. **New node types/UUIDs** — require firmware/app code changes; not possible
   by editing `stream.bin` alone.

Topology edits are therefore an **offline build → resource-sector flash →
reboot** operation, separate from live RAM tuning. Current tools
(`stream_tool.py`, `build_stream_patch.py`) enforce in-place, same-size
parameter edits only. Rebuilding topology requires a custom builder that
updates section 0 (and possibly sections 2/5), the resource wrapper CRC and
encryption.

