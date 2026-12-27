# Custom tones (startup/shutdown and UI sounds)

Custom startup, shutdown and UI sounds are stored in the `tone_en` resource
directory of the firmware, not in `stream.bin`. Replacing a tone file in
`tone_en` changes only the resource area; `app.bin`, `stream.bin` and the VM /
settings region are not modified.

## Stock tone layout

`tone_en` is a JLFS directory containing `index.idx` and the individual tone
files. Stock entries are mostly `.wts` files (JieLi WTGv2 encoded audio), plus
`spk_5000.msbc` (mSBC).

- `index.idx` is a `TIDX` table mapping tone indices to filenames.
- Existing tone names should be kept when replacing sounds, because
  `tools/build_tone_patch.py` replaces files by name and does not regenerate
  `index.idx`. Adding or removing entries requires rebuilding `index.idx`
  (reference helper: `jl-misctools/firmware/tonecfgmk.py`) and is not covered
  by the validated patch flow.
- Generated files under `builds/` and `decoded_tones/` are gitignored.

Common tone files:

| File | Event |
|---|---|
| `power_on.wts` | power on |
| `power_off.wts` | power off |
| `bt_conn.wts` / `bt_dconn.wts` | Bluetooth connect / disconnect |
| `bt_pair.wts` | Bluetooth pairing |
| `tws_conn.wts` / `tws_dconn.wts` / `tws_close.wts` / `tws_mode.wts` | TWS events |
| `low_power.wts` | low battery |
| `ring.wts` | incoming ring |
| `vol_max.wts` | maximum volume |
| `version.wts` | version prompt |
| `0.wts` ... `9.wts` | digit prompts |
| `spk_5000.msbc` | mSBC test tone |
| `spk_500.wts`, `spk_play.wts`, `sweep.wts`, `aging.wts` | test / service tones |

The reference name mapping is also visible in `wts-tools/tone.lua`.

## Extracting WTS files from firmware

### From an unpacked image

If the firmware has already been unpacked with `jl-misctools`, the tone files
are under `reference/unpacked/files/tone_en-extracted/`:

```text
reference/unpacked/files/tone_en               # raw tone_en JLFS directory
reference/unpacked/files/tone_en-extracted/    # index.idx and per-tone .wts / .msbc files
```

### From the stock 2 MB dump

The resource area is encrypted in the raw dump. The minimal extraction below
uses the same decryption and JLFS parsers as `tools/build_tone_patch.py`:

```python
import sys
from pathlib import Path

sys.path.insert(0, "tools")
sys.path.insert(0, "tools/_vendored")
sys.path.insert(0, "jl-misctools/firmware")

from jltech.cipher import jl_sfc_cipher
from build_tone_patch import (
    APP_BASE, CHIPKEY, RES_START, RES_OLD_END,
    parse_outer_entries, parse_inner_entries,
)

stock = bytearray(Path("reference/dumps/xiaomi_sound_party_stock_dump1.bin").read_bytes())
jl_sfc_cipher(stock, RES_START, RES_OLD_END - RES_START, APP_BASE, CHIPKEY)
entries = parse_outer_entries(stock, RES_START, RES_OLD_END)

tone = next(e for e in entries if e["name"] == "tone_en")
inner, _ = parse_inner_entries(stock, tone["pos"])

out = Path("decoded_tones/tone_en")
out.mkdir(parents=True, exist_ok=True)
for f in inner:
    (out / f["name"]).write_bytes(f["data"])
    print(f["name"], len(f["data"]))
```

The general JieLi unpacker also extracts them:

```bash
PYTHONPATH=tools/_vendored python3 jl-misctools/firmware/fwunpack_newfw.py \
  --dirname reference/unpacked reference/dumps/xiaomi_sound_party_stock_dump1.bin
```

It additionally requires `pyyaml` and the `jl-uboot-tool/requirements.txt`
packages.

## Decoding WTS to playable audio

Use the WTGv2 decoder to convert `.wts` to a standard RIFF WAV file:

```bash
mkdir -p decoded_tones
wts-tools/wtgv2_decode_bd19.exe \
  reference/unpacked/files/tone_en-extracted/power_on.wts \
  decoded_tones/power_on.wav
```

The decoder writes 16-bit PCM WAV. For stock `tone_en` files the output is
8000 Hz, 2 channels (the mono tone is duplicated to both channels), so the
result opens in ordinary audio editors and players. Decoding all stock tones
into `decoded_tones/tone_en/` is a convenient way to inspect durations and
levels before replacing them.

`wts-tools/tone.lua` documents the upstream JieLi conversion flow; the
repository's tested decoder is `wtgv2_decode_bd19.exe` (input WTS, output WAV,
no extra coefficient file argument).

## Preparing custom audio

### Target format

- Encoded format: `.wts` (JieLi WTGv2 / SILK-based codec), not WAV or MP3.
- Stock `tone_en` `.wts` files decode at **8000 Hz** and carry roughly
  **16 kbps** of compressed audio (about 2000 bytes/s; file size scales with
  duration). Use 8000 Hz as the target sample rate for parity with stock
  tones.
- The encoder input is mono signed 16-bit little-endian PCM at the target
  sample rate after a fixed 2:1 downsampling step. Prepare the source as mono;
  the decoded WAV is stereo only because both channels carry the same signal.
- Fade the start/end and avoid clipping; this is not a container requirement,
  but prevents clicks and distortion on short UI sounds.
- Stock durations are short (for reference: `power_on.wts` ~1.72 s,
  `power_off.wts` ~1.64 s). Keeping custom files close to the original
  duration avoids noticeably delaying boot/shutdown and limits resource-area
  growth.

### Conversion pipeline

The reference JieLi tool flow (`wts-tools/tone.lua`) is:

1. `ffmpeg` converts the source to mono 16-bit PCM at `2 * target_sample_rate`.
2. `wtgv2_resample.exe` performs the 2:1 downsample to the target rate.
3. `wtgv2_encode.exe` encodes the PCM to `.wts`.

Example for an 8000 Hz `power_on.wts`:

```bash
mkdir -p builds/custom_tones

# 1. Source -> mono s16le PCM at 2x target sample rate (16000 Hz)
ffmpeg -y -i custom_power_on.wav \
  -ar 16000 -ac 1 -f s16le -acodec pcm_s16le \
  builds/custom_tones/power_on_2x.pcm

# 2. Fixed 2:1 resample -> 8000 Hz mono s16le PCM
wts-tools/wtgv2_resample.exe \
  builds/custom_tones/power_on_2x.pcm \
  builds/custom_tones/power_on_8k.pcm

# 3. Encode to WTS
wts-tools/wtgv2_encode.exe \
  builds/custom_tones/power_on_8k.pcm \
  builds/custom_tones/power_on.wts \
  o.raw 32000 8000 20 0.35
```

For the `wtgv2_encode.exe` binary in this repository, the numeric argument
order is:

```text
wtgv2_encode.exe <input.pcm> <output.wts> <raw_name> <bitrate> <sample_rate> 20 0.35
```

This order was verified against the bundled `wts-tools/sdk_<bitrate>_<sample_rate>.wts`
samples (`sdk_16000_8000.wts` matches bitrate `16000`, sample rate `8000`, and
decodes as 8000 Hz). The recorded `tone.lua` lists the two values in the
opposite order; use the order above with the repository binary. The WTS
reference UI lists supported sample rates `8000`, `11025`, `12000`, `16000`,
`22050`, `24000` Hz and bitrate range `5000` to `60000`; only 8000 Hz matches
the stock `tone_en` tones.

Always decode the generated `.wts` again as a sanity check:

```bash
wts-tools/wtgv2_decode_bd19.exe \
  builds/custom_tones/power_on.wts \
  builds/custom_tones/power_on_check.wav
```

## Packaging custom tones into the firmware

`tools/build_tone_patch.py` replaces files inside the `tone_en` inner
directory, rebuilds the JLFS directory headers and CRCs, rebuilds the
`tone_en` outer entry and re-encrypts the resource region. `--replace` can be
repeated for multiple tones:

```bash
python3 tools/build_tone_patch.py \
  --stock builds/my-speaker-backup.bin \
  --out builds/tuning/custom_tones_full.bin \
  --replace power_on.wts=builds/custom_tones/power_on.wts \
  --replace power_off.wts=builds/custom_tones/power_off.wts
```

The script reports the new resource length and changed 4 KiB sectors. Notes:

- `index.idx` is preserved unchanged; replacement filenames must match existing
  entries in `tone_en`.
- If a replacement changes file size, all following entries in the resource
  area shift and the resource region is re-encrypted. This can change many
  resource sectors; the tested example replacing `power_on.wts` (3459 bytes)
  with a 907-byte file changed 48 resource sectors. Same-size replacements
  minimize changed sectors.
- The resource area is located from the image's JLFS entry chain, not a
  hardcoded region offset. Inner `tone_en` offsets are aligned relative to the
  outer entry base, so the same parser works for international and China
  backups. Keep the resource length unchanged when generating a flash plan:
  the current plan validator requires both images to have the same parsed
  resource structure and rejects changes outside the parsed resource area.

Generate a flash plan from the same verified device backup used to build the target. Check the [Windows hardware prerequisites](../README.md#windows-hardware-prerequisites) before applying the plan.

```bash
python3 tools/build_sector_patch.py \
  --stock builds/my-speaker-backup.bin \
  --patched builds/tuning/custom_tones_full.bin \
  --outdir builds/tuning/custom_tones_sectors \
  --name custom_tones

python tools/windows_uboot.py flash --switch builds/tuning/custom_tones_sectors/custom_tones_flash_plan.json
```

The flasher reads target sectors as baseline, writes only the changed 4 KiB
sectors, reads them back for SHA256 verification and resets the device. Stock
values can be restored with the same flow using the original `tone_en` files
or by restoring the stock dump sectors. Do not use whole-image writes or
`erasechip`; see [topology-and-recovery.md](topology-and-recovery.md) and
[flash-and-validation.md](flash-and-validation.md) for recovery limits and
safety notes.

For a smaller single-tone test, start with `power_on.wts` or `power_off.wts`,
decode the result to WAV before flashing, and keep the stock dump backed up.
