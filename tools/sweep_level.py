"""Check Rubix recording levels against the Mac reference sweep."""
import argparse
import json
import subprocess
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import sounddevice as sd

ROOT = Path(__file__).resolve().parents[1] / "builds/sweep/mac01"


def db(value):
    return 20 * np.log10(np.maximum(value, 1e-7))


def assess(x, fs, meta, errors=False):
    # Match the spectrogram ridge to the logarithmic sweep. Estimate the
    # start from the recording so Bluetooth latency need not be known.
    size = fs // 10
    blocks = x[:len(x) // size * size].reshape(-1, size).astype(float)
    blocks -= blocks.mean(axis=1, keepdims=True)
    rms = db(np.sqrt(np.mean(blocks**2, axis=1)))
    noise = np.median(rms[4:18])
    peak = db(np.max(np.abs(x)))
    spectrum = np.abs(np.fft.rfft(blocks * np.hanning(size)))
    freq = np.argmax(spectrum[:, 2:], axis=1) + 2
    freq = freq * fs / size
    t = (np.arange(len(blocks)) + .5) * size / fs
    rate = np.log(meta["f2"] / meta["f1"]) / meta["dur"]
    starts = t - np.log(freq / meta["f1"]) / rate
    good = (freq >= 150) & (freq <= 9000) & (starts > 2) & (starts < 7)
    start = np.median(starts[good]) if good.any() else 0
    expected = meta["f1"] * np.exp(rate * (t - start))
    match = np.abs(freq - expected) < np.maximum(12, expected * .06)
    bands = {}
    for lo, hi in [(35, 80), (150, 2500), (2500, 5000)]:
        use = (expected >= lo) & (expected < hi)
        margin = np.median(rms[use]) - noise if use.any() else -140
        bands[f"{lo}-{hi} Hz"] = round(float(margin), 1)
    if errors:
        verdict = "重测：录音中断或丢帧"
    elif not good.any() or np.sum(match & good) < 70 or len(x)/fs < start + meta["dur"] - .1:
        verdict = "未识别到完整扫频，检查输入通道、麦克风权限及播放设备"
    elif peak >= -0.1:
        verdict = "疑似削波，降低输入增益后重测"
    elif peak > -6:
        verdict = "偏高，降低输入增益后重测"
    elif peak < -24:
        verdict = "偏低，稍微提高输入增益后重测"
    elif min(bands.values()) < 15:
        verdict = "部分频段与底噪差距不足，检查环境噪声和麦克风位置"
    else:
        verdict = "OK，可以开始基线测量"
    return dict(peak_dBFS=round(float(peak), 1), noise_dBFS=round(float(noise), 1),
                margin_dB=bands, verdict=verdict)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", type=int, choices=[1, 2], default=2)
    parser.add_argument("--baseline", action="store_true", help="Save three selected-channel WAVs and reports")
    parser.add_argument("--volume", type=int, choices=range(101), default=30, metavar="0-100")
    args = parser.parse_args()
    if args.baseline:
        folder = ROOT / datetime.now().strftime("baseline_%Y%m%d_%H%M%S")
        folder.mkdir()
        for i in range(1, 4):
            print(f"A{i}/3")
            if not measure(args, folder / f"A{i}.json"):
                raise SystemExit("本次录音未通过检查，已暂停。")
    else:
        measure(args)


def measure(args, path=None):
    meta = json.loads((ROOT / "reference.json").read_text())
    fs = meta["fs"]
    output = sd.query_devices(kind="output")["name"]
    if "sound party" not in output.lower():
        raise SystemExit(f"当前输出为 {output}，请先将 Mac 输出选为 Xiaomi Sound Party。")
    device = sd.query_devices("Rubix24", "input")
    print(f"{output} · ffplay {args.volume}% → Rubix24 · 以 IN {args.channel} 判断")
    chunks, errors = [], []

    def capture(data, frames, timing, status):
        if status:
            errors.append(str(status))
        chunks.append(data.copy())

    cmd = ["ffplay", "-loglevel", "error", "-nodisp", "-autoexit",
           "-volume", str(args.volume), str(ROOT / "reference.wav")]
    with sd.InputStream(device=device["index"], channels=2, samplerate=fs,
                        dtype="float32", callback=capture, blocksize=1024):
        print("测底噪 2 秒，请保持安静。")
        time.sleep(2)
        if len(chunks) * 1024 < 1.8 * fs or not any(np.any(c[:, args.channel-1]) for c in chunks):
            raise SystemExit("未收到足够录音，请检查终端麦克风权限后重试。")
        last = len(chunks)
        with subprocess.Popen(cmd) as player:
            try:
                while player.poll() is None:
                    time.sleep(.25)
                    end = len(chunks)
                    if end > last:
                        peaks = db(np.max(np.abs(np.concatenate(chunks[last:end])), axis=0))
                        print(f"\r实时峰值  IN 1 {peaks[0]:6.1f}   IN 2 {peaks[1]:6.1f} dBFS  ",
                              end="", flush=True)
                        last = end
                if player.returncode:
                    raise SystemExit("播放失败，请检查 ffplay。")
                time.sleep(1)
            finally:
                if player.poll() is None:
                    player.terminate()
    print()
    audio = np.concatenate(chunks)
    if len(audio) < (2 + meta["lead"] + meta["dur"] + meta["tail"]) * fs:
        errors.append(f"录音过短，仅收到 {len(audio)/fs:.2f} 秒")
    if path is None:
        path = ROOT / datetime.now().strftime("level_%Y%m%d_%H%M%S.json")
    else:
        samples = np.clip(audio[:, args.channel-1].astype(float), -1, 1)
        with wave.open(str(path.with_suffix(".wav")), "wb") as wav:
            wav.setparams((1, 4, fs, 0, "NONE", "NONE"))
            wav.writeframes(np.rint(samples * 2147483647).astype("<i4").tobytes())
    result = dict(volume=args.volume, channel=args.channel, output=output, errors=errors)
    for i in range(2):
        info = assess(audio[:, i], fs, meta, bool(errors))
        result[f"IN{i+1}"] = info
        print(f"IN {i+1}  峰值 {info['peak_dBFS']} dBFS  底噪 {info['noise_dBFS']} dBFS")
    selected = result[f"IN{args.channel}"]
    print("各段录音 RMS 高于宽带底噪", selected["margin_dB"], "dB")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print("结果已保存", path)
    print(f"IN {args.channel} 判定：{selected['verdict']}")
    # Keep marginal takes for repeatability analysis, without changing their verdict.
    return selected["verdict"].startswith(("OK", "部分频段"))


if __name__ == "__main__":
    main()
