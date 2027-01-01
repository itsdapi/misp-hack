"""Compare two EQ77 measurements offline. Requires NumPy and the original WAVs.

Each run directory contains B0.wav, B1.wav and ten.wav (the last can live in
a separate directory). The sweep reference JSON describes the log chirp.
Only single-channel 32-bit PCM captures from the Mac experiment are accepted.
"""
from __future__ import annotations

import argparse
import csv
import json
import wave
from pathlib import Path

import numpy as np

DSP_RATE = 44100
LOW = (45, 80)
PHASE = (45, 300)
HIGH = (1000, 2500)


def band(f, limits):
    return (f >= limits[0]) & (f <= limits[1])


def read_sweep(path, meta, f):
    fs = meta["fs"]
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (fs, 1, 4):
            raise ValueError(f"{path}: expected mono PCM32 at {fs} Hz")
        samples = np.frombuffer(wav.readframes(wav.getnframes()), "<i4") / 2**31
    if not samples.size or np.max(np.abs(samples)) >= .999:
        raise ValueError(f"{path}: empty or clipped input")
    if path.with_suffix(".json").exists() and json.loads(path.with_suffix(".json").read_text()).get("errors"):
        raise ValueError(f"{path}: capture reported errors")

    # Reproduce the original alignment and Hann windows, retaining complex phase.
    rate = np.log(meta["f2"] / meta["f1"]) / meta["dur"]
    t = np.arange(round(fs * meta["dur"])) / fs
    phase = 2 * np.pi * meta["f1"] * np.expm1(rate*t) / rate
    n = 1 << (len(samples) + len(t) - 2).bit_length()
    ref = np.fft.rfft(np.sin(phase), n)
    hz = np.fft.rfftfreq(n, 1/fs)
    ref[~band(hz, (500, 7000))] = 0
    correlation = np.fft.irfft(np.fft.rfft(samples, n) * ref.conj(), n)
    start = np.argmax(abs(correlation[:fs*7]))
    if start < 2*fs or start + len(t) > len(samples):
        raise ValueError(f"{path}: incomplete sweep or invalid alignment")
    z = samples[start:start+len(t)] * np.exp(-1j * phase)
    values = []
    for freq in f:
        center = round(fs * np.log(freq/meta["f1"]) / rate)
        half = round(fs * np.clip(6/freq, .024, .12))
        w = np.hanning(2*half)
        values.append(np.sum(z[center-half:center+half] * w) / w.sum())
    return np.array(values)


def warped(f, cutoff):
    return np.tan(np.pi*f/DSP_RATE) / np.tan(np.pi*cutoff/DSP_RATE)


def inverse_butter(f, cutoff, order, highpass):
    """Predicted complex ratio if one Butterworth filter disappears."""
    s = 1j * warped(f, cutoff)
    if highpass:
        s = 1/s
    poles = np.exp(1j*np.pi*(.5 + (np.arange(order)+.5)/order))
    return np.prod(s[..., None] - poles, axis=-1)


def marker(f, gain):
    s = 1j * warped(f, 150)
    a = 10**(gain/40)
    return (1 + s*s + s*a/1.5) / (1 + s*s + s/(a*1.5))


def phase_error(f, ratio):
    # An onset offset and a constant relative clock-rate error on a log sweep
    # contribute f and f*log(f) terms. Do not fit an arbitrary phase intercept.
    a = np.column_stack((f, f*np.log(f/100)))
    phase = np.rad2deg(np.unwrap(np.angle(ratio)))
    candidates = phase[:, None] + 360*np.arange(-3, 4)
    residual = candidates - a @ np.linalg.lstsq(a, candidates, rcond=None)[0]
    return float(np.min(np.sqrt(np.mean(residual**2, axis=0))))


def db(x):
    return 20*np.log10(abs(x))


def compare(f, runs):
    hp = inverse_butter(f, 45, 3, True)
    lp = inverse_butter(f, 4000, 2, False)
    low_phase = band(f, PHASE)
    for train, test in [(0, 1), (1, 0)]:
        for highpass, limits, fixed, step in [(True, LOW, 45, .05), (False, HIGH, 4000, 10)]:
            use = band(f, limits)
            grid = np.arange(.65*fixed, 1.4*fixed + .5*step, step)
            other = lp if highpass else hp
            obs = []
            for run in runs:
                diff = db(run)
                obs.append(diff[use] - np.median(diff[band(f, (400, 900))]) - db(other[use]))
            for order in range(1, 7):
                r = warped(f[use, None], grid)
                model = 10*np.log10(1+r**(-2*order if highpass else 2*order))
                best = np.argmin(np.mean((model - obs[train][:, None])**2, axis=0))
                fitted = grid[best]
                mag = np.sqrt(np.mean((obs[test] - model[:, best])**2))
                phase = ""
                if highpass:
                    prediction = inverse_butter(f, fitted, order, True) * lp
                    phase = round(phase_error(f[low_phase], (runs[test]/prediction)[low_phase]), 3)
                yield (train+1, test+1, "HP" if highpass else "LP", order,
                       round(float(fitted), 2), round(float(mag), 4), phase)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("captures", nargs=6, type=Path, help="B0 B1 ten for each run")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    meta = json.loads(args.reference.read_text())
    f = np.unique(np.r_[35*2**(np.arange(797)/96), 40, 45, 50, 60, 150, 3000, 3800, 4000])
    runs = []
    for i in (0, 3):
        base, edit, ten = [read_sweep(p, meta, f) for p in args.captures[i:i+3]]
        control = edit/base / (marker(f, -5.5)/marker(f, -2.5))
        for limits in (PHASE, HIGH):
            use = band(f, limits)
            print(f"Run {1+i//3} marker, {limits} Hz: {phase_error(f[use], control[use]):.3f} deg RMS")
        runs.append(ten/base)
    with args.out.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["train", "test", "type", "order", "train_cutoff_Hz",
                         "test_magnitude_RMS_dB", "test_phase_RMS_deg"])
        writer.writerows(compare(f, runs))


if __name__ == "__main__":
    main()
