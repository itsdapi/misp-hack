#!/usr/bin/env python3
"""Play a WAV to the Sound Party endpoint with optional Windows volume setting."""
from __future__ import annotations

import argparse
import math
import time

import numpy as np
import sounddevice as sd

from sweep_measure import read_wav
from play_record import find_device, device_hostapi


def db(x: float) -> float:
    return 20.0 * math.log10(max(x, 1e-12))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", required=True)
    ap.add_argument("--volume", type=float, default=100.0, help="software volume percent (default 100)")
    ap.add_argument("--system-volume", type=float, default=None, help="also set Windows default output volume percent")
    ap.add_argument("--out-device", default=None)
    args = ap.parse_args()

    if args.system_volume is not None:
        from pycaw.pycaw import AudioUtilities
        spk = AudioUtilities.GetSpeakers()
        pct = max(0.0, min(100.0, args.system_volume))
        spk.EndpointVolume.SetMasterVolumeLevelScalar(pct / 100.0, None)
        print(f"Windows output [{spk.FriendlyName}] volume -> {spk.volume_percent:.1f}% mute={spk.EndpointVolume.GetMute()}")

    fs, nch, width, channels = read_wav(args.file)
    out_dev = find_device("out", args.out_device)
    out_info = sd.query_devices(out_dev)
    print(f"output: [{out_dev}] {out_info['name']} host={device_hostapi(out_dev)} fs={fs} dur={len(channels[0])/fs:.2f}s volume={args.volume:g}%")
    gain = args.volume / 100.0
    left = channels[0]
    right = channels[1] if nch > 1 else channels[0]
    data = np.empty((len(left), 2), dtype=np.float32)
    data[:, 0] = np.asarray(left, dtype=np.float32) * gain
    data[:, 1] = np.asarray(right, dtype=np.float32) * gain
    pos = 0

    def cb(outdata, frames, t, status):
        nonlocal pos
        if pos >= len(data):
            outdata.fill(0)
            return
        n = min(frames, len(data) - pos)
        outdata[:n] = data[pos:pos + n]
        if n < frames:
            outdata[n:].fill(0)
        pos += n

    with sd.OutputStream(device=out_dev, samplerate=fs, channels=2, dtype="float32",
                         callback=cb, blocksize=1024):
        time.sleep(len(data) / fs + 0.15)
    print(f"played {args.file} peak={db(float(np.max(np.abs(data)))):+.2f} dBFS (software)")


if __name__ == "__main__":
    main()
