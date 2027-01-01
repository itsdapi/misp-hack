# Custom Tones (Startup/Shutdown and UI Sounds)

Custom startup, shutdown and UI sounds live in the `tone_en` resource directory of the firmware, not in `stream.bin`. Replacing a tone changes only the resource area; `app.bin`, `stream.bin` and the VM/settings region are untouched.

## Stock Tone Layout

`tone_en` is a JLFS directory containing `index.idx` and the tone files. Stock entries are mostly `.wts` (JieLi WTGv2 audio) plus `spk_5000.msbc` (mSBC).

- `index.idx` is a `TIDX` table mapping tone indices to filenames.
- Keep existing tone names when replacing: `tools/build_tone_patch.py` replaces files by name and does not regenerate `index.idx`. Adding or removing entries requires rebuilding `index.idx` (`jl-misctools/firmware/tonecfgmk.py`), which is not covered by the validated patch flow.
- Generated files under `builds/` and `decoded_tones/` are gitignored.

Common tones: `power_on.wts`, `power_off.wts`, `bt_conn.wts`, `bt_dconn.wts`, `bt_pair.wts`, `tws_conn.wts`, `tws_dconn.wts`, `tws_close.wts`, `tws_mode.wts`, `low_power.wts`, `ring.wts`, `vol_max.wts`, `version.wts`, `0.wts`–`9.wts`, `spk_5000.msbc`, `spk_500.wts`, `spk_play.wts`, `sweep.wts`, `aging.wts`. The name mapping is also in `wts-tools/tone.lua`.

## Extracting WTS Files

An unpacked image has them under `reference/unpacked/files/tone_en-extracted/`.

From the stock 2 MB dump, the resource area is encrypted. Extract with the same parsers as `tools/build_tone_patch.py`:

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
```

The general unpacker also works (requires `pyyaml` and `jl-uboot-tool/requirements.txt`):

```bash
PYTHONPATH=tools/_vendored python3 jl-misctools/firmware/fwunpack_newfw.py \
  --dirname reference/unpacked reference/dumps/xiaomi_sound_party_stock_dump1.bin
```

## Decoding WTS to WAV

`wts-tools/wtgv2_decode_bd19.exe <input.wts> <output.wav>` writes 16-bit PCM WAV at 8000 Hz, 2 channels (mono duplicated to both). Stock tones decode to 8 kHz.

## Preparing Custom Audio

- Encoded format: `.wts` (JieLi WTGv2 / SILK-based codec), not WAV or MP3.
- Stock `.wts` files are 8000 Hz, about 16 kbps (~2000 bytes/s). Use 8000 Hz as the target rate.
- Encoder input is mono signed 16-bit little-endian PCM at the target rate after a fixed 2:1 downsampling step.
- Fade the start/end and avoid clipping to prevent clicks.
- Stock durations are short (`power_on.wts` ~1.72 s, `power_off.wts` ~1.64 s); stay close to them to avoid delaying boot/shutdown and growing the resource area.

Pipeline (`wts-tools/tone.lua`): `ffmpeg` → mono s16le PCM at 2× sample rate → `wtgv2_resample.exe` 2:1 downsample → `wtgv2_encode.exe`.

```bash
mkdir -p builds/custom_tones

# 1. Source -> mono s16le PCM at 16000 Hz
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

`wtgv2_encode.exe` argument order is `<input.pcm> <output.wts> <raw_name> <bitrate> <sample_rate> 20 0.35`. This matches the bundled `wts-tools/sdk_<bitrate>_<sample_rate>.wts` samples (`sdk_16000_8000.wts` = bitrate 16000, sample rate 8000); the recorded `tone.lua` lists the two values in the opposite order. Supported rates are 8000–24000 Hz and bitrate 5000–60000; only 8000 Hz matches stock tones.

Always decode the generated `.wts` again as a sanity check:

```bash
wts-tools/wtgv2_decode_bd19.exe \
  builds/custom_tones/power_on.wts \
  builds/custom_tones/power_on_check.wav
```

## Packaging into Firmware

`tools/build_tone_patch.py` replaces files inside `tone_en`, rebuilds the JLFS directory headers and CRCs, rebuilds the outer `tone_en` entry and re-encrypts the resource region:

```bash
python3 tools/build_tone_patch.py \
  --stock builds/my-speaker-backup.bin \
  --out builds/tuning/custom_tones_full.bin \
  --replace power_on.wts=builds/custom_tones/power_on.wts \
  --replace power_off.wts=builds/custom_tones/power_off.wts
```

- `index.idx` is preserved; replacement filenames must match existing entries.
- If a replacement changes file size, all following resource entries shift and the whole resource region is re-encrypted, changing many sectors (a 3459 → 907 byte `power_on.wts` changed 48 resource sectors). Same-size replacements minimize changes.
- The resource area is located from the image's JLFS entry chain, so the same parser works for international and China backups. Keep the resource length unchanged for the flash plan validator.

Generate a flash plan from the same verified device backup used to build the target:

```bash
python3 tools/build_sector_patch.py \
  --stock builds/my-speaker-backup.bin \
  --patched builds/tuning/custom_tones_full.bin \
  --outdir builds/tuning/custom_tones_sectors \
  --name custom_tones

python tools/uboot.py flash --switch builds/tuning/custom_tones_sectors/custom_tones_flash_plan.json
```

The flasher reads target sectors as baseline, writes only changed 4 KiB sectors, verifies readback by SHA256 and resets the device. Check the [Windows hardware prerequisites](flash-and-validation.md#windows-hardware-prerequisites) before applying. Never use whole-image writes or `erasechip`; see [recovery limits](flash-and-validation.md#recovery-limits).
