#!/usr/bin/env python3
"""Play a WAV to a selected output device while recording a selected input.

Used for the acoustic EQ sweep measurements. Requires numpy + sounddevice
(`python -m pip install numpy sounddevice`). Levels are reported in dBFS so
the playback volume can be raised safely step by step.

Default devices on this machine:
  input : Windows WDM-KS "Line (Rubix24)" (mono, 48 kHz)
  output: MME "Headphones (2- Xiaomi Sound Party)" (stereo, 48 kHz)

The MME/WASAPI input endpoints did not deliver callbacks with PortAudio here,
while the WDM-KS endpoint did, so input defaults to WDM-KS.
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import time

import numpy as np
import sounddevice as sd

from sweep_measure import read_wav, write_wav


def device_hostapi(i: int) -> str:
    d = sd.query_devices(i)
    return sd.query_hostapis(d["hostapi"])["name"]


def find_device(kind: str, wanted: str | None):
    devices = sd.query_devices()
    if wanted is not None:
        try:
            idx = int(wanted)
            d = devices[idx]
            if (kind == "in" and d["max_input_channels"] <= 0) or (kind == "out" and d["max_output_channels"] <= 0):
                raise ValueError(f"device {idx} has no {kind} channels")
            return idx
        except ValueError:
            pass
        matches = []
        for i, d in enumerate(devices):
            if (kind == "in" and d["max_input_channels"] <= 0) or (kind == "out" and d["max_output_channels"] <= 0):
                continue
            if wanted.lower() in d["name"].lower():
                matches.append(i)
        if matches:
            return matches[0]
        raise SystemExit(f"no {kind} device matching {wanted!r}")
    if kind == "in":
        # Prefer WDM-KS Rubix; MME/WASAPI input produced no callbacks here.
        for want_host, needle in (("WDM-KS", "rubix"), ("WDM-KS", "roland"), ("MME", "rubix")):
            for i, d in enumerate(devices):
                if d["max_input_channels"] <= 0:
                    continue
                if want_host in device_hostapi(i) and needle in d["name"].lower():
                    return i
    else:
        # Prefer MME stereo output for the Bluetooth Sound Party endpoint.
        for want_host, needle in (("MME", "sound party"), ("DirectSound", "sound party"), ("WASAPI", "sound party")):
            for i, d in enumerate(devices):
                if d["max_output_channels"] <= 0:
                    continue
                if want_host in device_hostapi(i) and needle in d["name"].lower():
                    return i
    default = sd.default.device[0 if kind == "in" else 1]
    if default < 0:
        raise SystemExit(f"no default {kind} device; pass --{kind}-device")
    return default


def db(x: float) -> float:
    return 20.0 * math.log10(max(x, 1e-12))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", required=True, help="WAV file to play")
    ap.add_argument("--out", required=True, help="recording WAV output")
    ap.add_argument("--volume", type=float, default=5.0, help="software playback volume in percent (default 5)")
    ap.add_argument("--in-device", default=None, help="input device index or name substring (default: WDM-KS Rubix)")
    ap.add_argument("--out-device", default=None, help="output device index or name substring (default: MME Sound Party)")
    ap.add_argument("--in-channels", type=int, default=2, help="input channel count (default 2; mic is on channel 2)")
    ap.add_argument("--lead", type=float, default=0.5, help="seconds to record before playback")
    ap.add_argument("--tail", type=float, default=1.0, help="seconds to record after playback")
    ap.add_argument("--bits", type=int, default=24, choices=(16, 24, 32))
    args = ap.parse_args()

    fs_file, nch, width, channels = read_wav(args.file)
    fs = fs_file
    in_dev = find_device("in", args.in_device)
    out_dev = find_device("out", args.out_device)
    in_info = sd.query_devices(in_dev)
    out_info = sd.query_devices(out_dev)
    in_ch = args.in_channels
    print(f"input : [{in_dev}] {in_info['name']} host={device_hostapi(in_dev)} ch={in_ch}/{in_info['max_input_channels']}")
    print(f"output: [{out_dev}] {out_info['name']} host={device_hostapi(out_dev)} ch=2/{out_info['max_output_channels']}")
    print(f"file  : {args.file} fs={fs} ch={nch} dur={len(channels[0])/fs:.2f}s volume={args.volume:g}%")

    gain = args.volume / 100.0
    if nch == 1:
        left = right = channels[0]
    else:
        left, right = channels[0], channels[1]
    frames_total = len(left)
    play_data = np.empty((frames_total, 2), dtype=np.float32)
    play_data[:, 0] = np.asarray(left, dtype=np.float32) * gain
    play_data[:, 1] = np.asarray(right, dtype=np.float32) * gain

    for label, dev, ch in (("input", in_dev, in_ch), ("output", out_dev, 2)):
        try:
            if label == "input":
                sd.check_input_settings(device=dev, samplerate=fs, channels=ch, dtype="float32")
            else:
                sd.check_output_settings(device=dev, samplerate=fs, channels=ch, dtype="float32")
        except Exception as exc:
            raise SystemExit(f"{label} device does not accept {fs} Hz / {ch} ch: {exc}")

    rec_chunks: list[np.ndarray] = []
    in_status: list[str] = []
    out_pos = 0

    def in_cb(indata, frames, t, status):
        if status:
            in_status.append(str(status))
        rec_chunks.append(indata.copy())

    def out_cb(outdata, frames, t, status):
        nonlocal out_pos
        if out_pos >= frames_total:
            outdata.fill(0)
            return
        n = min(frames, frames_total - out_pos)
        outdata[:n] = play_data[out_pos:out_pos + n]
        if n < frames:
            outdata[n:].fill(0)
        out_pos += n

    in_stream = sd.InputStream(device=in_dev, samplerate=fs, channels=in_ch,
                               dtype="float32", callback=in_cb, blocksize=1024)
    out_stream = sd.OutputStream(device=out_dev, samplerate=fs, channels=2,
                                 dtype="float32", callback=out_cb, blocksize=1024)
    with in_stream:
        time.sleep(args.lead)
        with out_stream:
            time.sleep(frames_total / fs + args.tail)
    if in_status:
        print("input status:", "; ".join(sorted(set(in_status))), file=sys.stderr)
    if not rec_chunks:
        raise SystemExit("no input audio was received")
    rec = np.concatenate(rec_chunks, axis=0)
    peak = float(np.max(np.abs(rec))) if rec.size else 0.0
    print(f"recorded {len(rec)/fs:.2f}s; peak={peak:.6f} ({db(peak):+.2f} dBFS)")
    if peak >= 0.999:
        print("WARNING: recording is clipping!", file=sys.stderr)
    elif peak > 0.5:
        print("WARNING: recording peak is above -6 dBFS; lower volume/gain", file=sys.stderr)
    elif peak < 0.0001:
        print("WARNING: recording peak is below -80 dBFS; check mic/gain/device", file=sys.stderr)
    rec_ch = [rec[:, c].astype(float).tolist() for c in range(rec.shape[1])]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    write_wav(args.out, fs, rec_ch, args.bits)
    print(f"wrote {args.out} ({args.bits}-bit, {len(rec_ch)} ch, {len(rec)/fs:.2f}s)")


if __name__ == "__main__":
    main()
