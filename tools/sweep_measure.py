#!/usr/bin/env python3
"""Generate a log sweep and analyze differential acoustic EQ measurements.

The script uses only the Python standard library so it works with the same
Python interpreter as the rest of tools/ (no numpy/scipy needed).

Typical workflow:
  1. Generate a sweep WAV and metadata JSON:
       python tools/sweep_measure.py gen --out builds/sweep/sweep.wav
  2. Record the speaker with a microphone while playing that WAV, once with
     the test band flat (baseline) and once per EQ type/parameter set.
  3. Compare a test recording against the baseline recording:
       python tools/sweep_measure.py compare \
           --meta builds/sweep/sweep.json \
           --baseline builds/sweep/base.wav \
           --test builds/sweep/type2_q2.wav \
           --out builds/sweep/type2_q2.csv \
           --svg builds/sweep/type2_q2.svg

The comparison is a magnitude ratio, so room response and microphone
calibration cancel out as long as both recordings use the same position,
volume and playback/recording settings. The script extracts the sweep envelope
in short windows; it does not require sample-accurate synchronization.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
import wave


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def lin_to_db(x: float) -> float:
    return 20.0 * math.log10(max(x, 1e-12))


def read_wav(path: str):
    with wave.open(path, "rb") as w:
        nch = w.getnchannels()
        width = w.getsampwidth()
        fs = w.getframerate()
        nframes = w.getnframes()
        raw = w.readframes(nframes)
    if width == 1:
        vals = [(b - 128) / 128.0 for b in raw]
    elif width == 2:
        vals = [v / 32768.0 for v in struct.unpack("<%dh" % (len(raw) // 2), raw)]
    elif width == 3:
        vals = []
        for i in range(0, len(raw), 3):
            v = raw[i] | (raw[i + 1] << 8) | (raw[i + 2] << 16)
            if v & 0x800000:
                v -= 0x1000000
            vals.append(v / 8388608.0)
    elif width == 4:
        vals = [v / 2147483648.0 for v in struct.unpack("<%di" % (len(raw) // 4), raw)]
    else:
        raise ValueError(f"unsupported WAV sample width: {width}")
    channels = [vals[c::nch] for c in range(nch)]
    return fs, nch, width, channels


def write_wav(path: str, fs: int, channels: list[list[float]], bits: int = 16):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    nch = len(channels)
    nframes = len(channels[0])
    width = (bits + 7) // 8
    out = bytearray()
    if bits == 16:
        for i in range(nframes):
            for c in range(nch):
                v = max(-1.0, min(1.0, channels[c][i]))
                out += struct.pack("<h", int(round(v * 32767.0)))
    elif bits == 24:
        for i in range(nframes):
            for c in range(nch):
                v = max(-1.0, min(1.0, channels[c][i]))
                iv = int(round(v * 8388607.0))
                if iv < 0:
                    iv += 0x1000000
                out += bytes((iv & 0xFF, (iv >> 8) & 0xFF, (iv >> 16) & 0xFF))
    elif bits == 32:
        for i in range(nframes):
            for c in range(nch):
                v = max(-1.0, min(1.0, channels[c][i]))
                out += struct.pack("<i", int(round(v * 2147483647.0)))
    else:
        raise ValueError("bits must be 16, 24 or 32")
    with wave.open(path, "wb") as w:
        w.setnchannels(nch)
        w.setsampwidth(width)
        w.setframerate(fs)
        w.writeframes(bytes(out))


def apply_rbj_high_shelf(x: list[float], fs: int, f0: float, gain_db: float,
                         q: float) -> list[float]:
    """Apply an RBJ high-shelf to a signal (used as a playback de-emphasis)."""
    w0 = 2.0 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / (2.0 * max(q, 1e-4))
    A = 10.0 ** (gain_db / 40.0)
    k = 2.0 * math.sqrt(A) * alpha
    b0 = A * ((A + 1) + (A - 1) * cw + k)
    b1 = -2 * A * ((A - 1) + (A + 1) * cw)
    b2 = A * ((A + 1) + (A - 1) * cw - k)
    a0 = (A + 1) - (A - 1) * cw + k
    a1 = 2 * ((A - 1) - (A + 1) * cw)
    a2 = (A + 1) - (A - 1) * cw - k
    b0, b1, b2 = b0 / a0, b1 / a0, b2 / a0
    a1, a2 = a1 / a0, a2 / a0
    w1 = w2 = 0.0
    out = []
    for v in x:
        y = b0 * v + w1
        w1 = b1 * v - a1 * y + w2
        w2 = b2 * v - a2 * y
        out.append(y)
    return out


def generate_sweep(fs: int, f1: float, f2: float, dur: float,
                   lead: float, tail: float, amp_db: float,
                   fade: float = 0.01, shape: dict | None = None):
    nlead = int(round(lead * fs))
    ndur = int(round(dur * fs))
    ntail = int(round(tail * fs))
    n = nlead + ndur + ntail
    x = [0.0] * n
    amp = db_to_lin(amp_db)
    ratio = f2 / f1
    k = math.log(ratio)
    phase_k = 2.0 * math.pi * f1 * dur / k
    nfade = max(1, int(round(fade * fs)))
    for i in range(ndur):
        t = i / fs
        r = ratio ** (t / dur)
        phase = phase_k * (r - 1.0)
        v = amp * math.sin(phase)
        if i < nfade:
            v *= 0.5 - 0.5 * math.cos(math.pi * i / nfade)
        if i >= ndur - nfade:
            v *= 0.5 - 0.5 * math.cos(math.pi * (ndur - 1 - i) / nfade)
        x[nlead + i] = v
    if shape:
        if shape.get("type") != "hs":
            raise ValueError(f"unsupported sweep shape: {shape}")
        x = apply_rbj_high_shelf(x, fs, float(shape["f0"]),
                                 float(shape["gain_db"]), float(shape.get("q", 0.707)))
    return x, nlead, ndur, ntail


def choose_channel(channels: list[list[float]]) -> tuple[int, list[float]]:
    rms = []
    for c in channels:
        rms.append(math.sqrt(sum(v * v for v in c) / max(1, len(c))))
    idx = max(range(len(rms)), key=lambda i: rms[i])
    return idx, channels[idx]


def short_rms(x: list[float], block: int, hop: int):
    out = []
    n = len(x)
    for start in range(0, n - block + 1, hop):
        s = 0.0
        for v in x[start:start + block]:
            s += v * v
        out.append((start, math.sqrt(s / block)))
    return out


def detect_onset(x: list[float], fs: int, manual: float | None = None) -> int:
    if manual is not None:
        return max(0, int(round(manual * fs)))
    block = max(1, int(round(0.02 * fs)))
    hop = max(1, int(round(0.005 * fs)))
    rms = short_rms(x, block, hop)
    if not rms:
        return 0
    vals = sorted(v for _, v in rms)
    noise = vals[max(0, min(len(vals) - 1, len(vals) // 10))]
    peak = max(v for _, v in rms)
    if peak <= 0:
        return 0
    threshold = max(noise * 8.0, peak * 0.02)
    need = 4
    run = 0
    for i, (start, v) in enumerate(rms):
        if v > threshold:
            run += 1
            if run >= need:
                return max(0, start - (need - 1) * hop)
        else:
            run = 0
    # Fallback: first block above threshold.
    for start, v in rms:
        if v > threshold:
            return start
    return 0


def detect_onset_xcorr(x: list[float], fs_rec: int, meta: dict, manual: float | None = None) -> int:
    """Find the sweep start by cross-correlating with the generated sweep.

    This is much more robust than an energy threshold when the speaker's bass
    response is far below its treble response (as on the Sound Party).
    """
    if manual is not None:
        return max(0, int(round(manual * fs_rec)))
    try:
        import numpy as np
    except Exception:
        return detect_onset(x, fs_rec, None)
    meta_fs = int(meta["fs"])
    ref, nlead, ndur, _ = generate_sweep(
        meta_fs, float(meta["f1"]), float(meta["f2"]), float(meta["dur"]),
        float(meta.get("lead", 1.0)), float(meta.get("tail", 1.0)),
        float(meta.get("amp_db", -12.0)), float(meta.get("fade_s", 0.01)),
        meta.get("shape"))
    ref = np.asarray(ref[nlead:nlead + ndur], dtype=np.float64)
    if meta_fs != fs_rec:
        new_len = int(round(len(ref) * fs_rec / meta_fs))
        ref = np.interp(np.linspace(0, len(ref) - 1, new_len), np.arange(len(ref)), ref)
    rec = np.asarray(x, dtype=np.float64)
    n = 1
    while n < len(rec) + len(ref):
        n *= 2
    X = np.fft.rfft(rec, n)
    R = np.fft.rfft(ref, n)
    cc = np.fft.irfft(X * np.conj(R), n)
    idx = int(np.argmax(np.abs(cc)))
    if idx > n // 2:
        idx -= n
    if idx < 0:
        return 0
    return min(idx, len(x))


def load_cal(path: str):
    """Load a mic calibration curve (freq_hz, dB[, phase]) as (freq, db) pairs."""
    pts = []
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            parts = [p for p in line.replace(",", " ").replace("\t", " ").split() if p]
            if len(parts) < 2:
                continue
            try:
                fr = float(parts[0])
                db = float(parts[1])
            except ValueError:
                continue
            if fr > 0 and math.isfinite(fr) and math.isfinite(db):
                pts.append((fr, db))
    if not pts:
        raise ValueError(f"no numeric calibration points in {path}")
    pts.sort()
    return pts


def cal_db_at(cal, freq: float) -> float:
    if not cal:
        return 0.0
    if freq <= cal[0][0]:
        return cal[0][1]
    if freq >= cal[-1][0]:
        return cal[-1][1]
    lo, hi = 0, len(cal) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if cal[mid][0] <= freq:
            lo = mid
        else:
            hi = mid
    f0, d0 = cal[lo]
    f1, d1 = cal[hi]
    t = (math.log(freq) - math.log(f0)) / (math.log(f1) - math.log(f0))
    return d0 + (d1 - d0) * t


def windowed_amplitude(x: list[float], center: float, win_len: int):
    half = win_len // 2
    lo = int(round(center)) - half
    hi = lo + win_len
    if hi <= 0 or lo >= len(x):
        return 0.0
    lo = max(0, lo)
    hi = min(len(x), hi)
    n = hi - lo
    if n < 8:
        return 0.0
    s = 0.0
    wsum = 0.0
    for j in range(n):
        w = 0.5 - 0.5 * math.cos(2.0 * math.pi * j / (n - 1))
        v = x[lo + j]
        s += w * v * v
        wsum += w
    # For a sinusoid, weighted mean square = A^2/2.
    return math.sqrt(2.0 * s / max(wsum, 1e-12))


def response_curve(rec_path: str, meta: dict, fmin: float | None = None,
                   fmax: float | None = None, onset_s: float | None = None,
                   channel: int | None = None, points_per_octave: int = 12,
                   cal=None):
    try:
        import numpy as np  # noqa: F401
        return response_curve_fft(rec_path, meta, fmin, fmax, onset_s, channel,
                                  points_per_octave, cal)
    except ImportError:
        return response_curve_envelope(rec_path, meta, fmin, fmax, onset_s, channel,
                                       points_per_octave, cal)


def response_curve_fft(rec_path: str, meta: dict, fmin: float | None = None,
                       fmax: float | None = None, onset_s: float | None = None,
                       channel: int | None = None, points_per_octave: int = 12,
                       cal=None):
    rows, onsets = response_curve_fft_multi(
        [rec_path], meta, fmin, fmax, onset_s, channel, points_per_octave, cal)
    return rows, onsets[0]


def response_curve_fft_multi(rec_paths, meta: dict, fmin: float | None = None,
                             fmax: float | None = None, onset_s: float | None = None,
                             channel: int | None = None,
                             points_per_octave: int = 12, cal=None):
    """Average several recordings coherently after onset alignment.

    Noise is uncorrelated with the sweep, so averaging the aligned complex
    impulse responses before taking the magnitude lowers the noise floor
    instead of biasing the level upward (as averaging magnitudes in dB does).
    """
    import numpy as np
    if isinstance(rec_paths, str):
        rec_paths = [rec_paths]
    if not rec_paths:
        raise ValueError("no recordings supplied")
    recs = []
    refs = {}
    for rec_path in rec_paths:
        fs_rec, nch, width, channels = read_wav(rec_path)
        if channel is None:
            ch, x = choose_channel(channels)
        else:
            ch = max(0, min(nch - 1, channel))
            x = channels[ch]
        peak = max((abs(v) for v in x), default=0.0)
        if peak >= 0.999:
            print(f"WARNING: {rec_path} appears to clip (peak {peak:.3f})",
                  file=sys.stderr)
        if fs_rec not in refs:
            meta_fs = int(meta["fs"])
            ref, nlead, ndur, _ = generate_sweep(
                meta_fs, float(meta["f1"]), float(meta["f2"]), float(meta["dur"]),
                float(meta.get("lead", 1.0)), float(meta.get("tail", 1.0)),
                float(meta.get("amp_db", -12.0)), float(meta.get("fade_s", 0.01)),
                meta.get("shape"))
            ref = np.asarray(ref[nlead:nlead + ndur], dtype=np.float64)
            if meta_fs != fs_rec:
                new_len = int(round(len(ref) * fs_rec / meta_fs))
                ref = np.interp(np.linspace(0, len(ref) - 1, new_len),
                                np.arange(len(ref)), ref)
            refs[fs_rec] = ref
        recs.append((rec_path, fs_rec, ch, peak, x, refs[fs_rec]))

    max_len = max(len(x) for _, _, _, _, x, _ in recs)
    max_ref = max(len(ref) for *_, ref in recs)
    nfft = 1
    while nfft < max_len + max_ref:
        nfft *= 2
    ref_idx = nfft // 4
    accum = np.zeros(nfft, dtype=np.float64)
    onsets = []
    first_fs = recs[0][1]
    for rec_path, fs_rec, ch, peak, x, ref in recs:
        rec = np.asarray(x, dtype=np.float64)
        rec = rec - np.mean(rec)
        X = np.fft.rfft(ref, nfft)
        Y = np.fft.rfft(rec, nfft)
        reg = 1e-6 * float(np.mean(np.abs(X) ** 2))
        H = Y * np.conj(X) / (np.abs(X) ** 2 + reg)
        h = np.fft.irfft(H, nfft)
        search_len = min(nfft, len(rec) + len(ref))
        mag = np.abs(h)
        idx = int(np.argmax(mag[:search_len]))
        frac = 0.0
        if 0 < idx < search_len - 1:
            ym, y0, yp = mag[idx - 1], mag[idx], mag[idx + 1]
            den = ym - 2.0 * y0 + yp
            if abs(den) > 1e-15:
                frac = 0.5 * (ym - yp) / den
                frac = max(-0.5, min(0.5, frac))
        onset_time = (idx + frac) / fs_rec
        if onset_s is not None:
            onset_time = float(onset_s)
            idx = int(round(onset_time * fs_rec))
            frac = 0.0
        onsets.append(onset_time)
        # Align each impulse peak to the same sample before averaging,
        # including the fractional sample offset to avoid HF cancellation.
        delta = ref_idx - (idx + frac)
        k = np.arange(len(H))
        H_aligned = H * np.exp(-2j * np.pi * k * delta / nfft)
        accum += np.fft.irfft(H_aligned, nfft)
        print(f"{os.path.basename(rec_path)}: ch={ch} fs={fs_rec} "
              f"onset={onset_time:.4f}s peak={peak:.3f}")
    h_avg = accum / len(recs)
    # Gate the direct impulse response to remove most room reflections.
    gate_pre = int(round(0.001 * first_fs))
    gate_post = int(round(0.012 * first_fs))
    start = max(0, ref_idx - gate_pre)
    end = min(len(h_avg), ref_idx + gate_post)
    h_g = np.zeros_like(h_avg)
    if end > start:
        L = end - start
        seg = h_avg[start:end].copy()
        fade = max(1, min(L // 4, int(round(0.001 * first_fs))))
        win = np.ones(L)
        win[:fade] = 0.5 - 0.5 * np.cos(np.pi * np.arange(fade) / fade)
        win[-fade:] = 0.5 - 0.5 * np.cos(np.pi * np.arange(fade - 1, -1, -1) / fade)
        h_g[start:end] = seg * win
    Hg = np.fft.rfft(h_g, nfft)
    freqs_fft = np.fft.rfftfreq(nfft, 1.0 / first_fs)
    mag_db = 20.0 * np.log10(np.abs(Hg) + 1e-12)
    f1 = float(meta["f1"])
    f2 = float(meta["f2"])
    fmin = float(fmin if fmin is not None else max(f1, 30.0))
    fmax = float(fmax if fmax is not None else min(f2, 18000.0))
    npts = int(math.floor(math.log2(fmax / fmin) * points_per_octave)) + 1
    freqs = [fmin * 2.0 ** (i / points_per_octave) for i in range(npts)]
    rows = []
    lf = np.log(np.maximum(freqs_fft[1:], 1e-9))
    for f in freqs:
        db = float(np.interp(math.log(f), lf, mag_db[1:]))
        rows.append((f, db - cal_db_at(cal, f)))
    if len(recs) > 1:
        print(f"averaged {len(recs)} recordings: points={len(rows)} (fft gate)")
    else:
        print(f"{os.path.basename(rec_paths[0])}: points={len(rows)} (fft gate)")
    return rows, onsets


def response_curve_envelope(rec_path: str, meta: dict, fmin: float | None = None,
                            fmax: float | None = None, onset_s: float | None = None,
                            channel: int | None = None, points_per_octave: int = 12,
                            cal=None):
    fs_rec, nch, width, channels = read_wav(rec_path)
    if channel is None:
        ch, x = choose_channel(channels)
    else:
        ch = max(0, min(nch - 1, channel))
        x = channels[ch]
    peak = max((abs(v) for v in x), default=0.0)
    if peak >= 0.999:
        print(f"WARNING: {rec_path} appears to clip (peak {peak:.3f})", file=sys.stderr)
    fs = meta["fs"]
    if fs_rec != fs:
        print(f"WARNING: recording sample rate {fs_rec} != sweep sample rate {fs}; "
              f"assuming recording is at {fs_rec} and timing is valid", file=sys.stderr)
    onset = detect_onset_xcorr(x, fs_rec, meta, onset_s)
    onset_time = onset / fs_rec
    f1 = float(meta["f1"])
    f2 = float(meta["f2"])
    dur = float(meta["dur"])
    fmin = float(fmin if fmin is not None else max(f1, 30.0))
    fmax = float(fmax if fmax is not None else min(f2, 18000.0))
    npts = int(math.floor(math.log2(fmax / fmin) * points_per_octave)) + 1
    freqs = [fmin * 2.0 ** (i / points_per_octave) for i in range(npts)]
    rows = []
    ln_ratio = math.log(f2 / f1)
    for f in freqs:
        t = dur * math.log(f / f1) / ln_ratio
        if t < 0.0 or t > dur:
            continue
        win_s = min(max(4.0 / f, 0.03), 0.20)
        win_len = max(16, int(round(win_s * fs_rec)))
        center = onset + t * fs_rec
        amp = windowed_amplitude(x, center, win_len)
        rows.append((f, lin_to_db(amp) - cal_db_at(cal, f)))
    print(f"{os.path.basename(rec_path)}: ch={ch} fs={fs_rec} onset={onset_time:.3f}s "
          f"peak={peak:.3f} points={len(rows)}")
    return rows, onset_time


def smooth_rows(rows, window: int = 5):
    if window <= 1:
        return [db for _, db in rows]
    half = window // 2
    vals = [db for _, db in rows]
    out = []
    for i in range(len(vals)):
        lo = max(0, i - half)
        hi = min(len(vals), i + half + 1)
        seg = vals[lo:hi]
        # Hann-ish triangular weights, symmetric at ends.
        mid = (lo + hi - 1) / 2.0
        wsum = 0.0
        s = 0.0
        for j in range(lo, hi):
            w = 1.0 - abs(j - mid) / (half + 1.0)
            s += vals[j] * w
            wsum += w
        out.append(s / wsum)
    return out


def nearest_row(rows, freq: float):
    return min(rows, key=lambda r: abs(math.log(r[0] / freq)))


def write_svg(path: str, freqs, delta, smooth, title: str):
    w, h = 900, 480
    ml, mr, mt, mb = 70, 20, 40, 55
    pw, ph = w - ml - mr, h - mt - mb
    dmin, dmax = -24.0, 24.0
    def x_of(f):
        return ml + pw * (math.log10(f) - math.log10(freqs[0])) / (math.log10(freqs[-1]) - math.log10(freqs[0]))
    def y_of(d):
        d = max(dmin, min(dmax, d))
        return mt + ph * (dmax - d) / (dmax - dmin)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
             '<rect width="100%" height="100%" fill="#111313"/>',
             f'<text x="{ml}" y="24" fill="#e6e6e6" font-family="sans-serif" font-size="14">{title}</text>',
             f'<text x="{ml-8}" y="{mt-8}" fill="#9aa" font-family="monospace" font-size="11" text-anchor="end">dB</text>']
    for dbv in range(-24, 25, 6):
        y = y_of(dbv)
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+pw}" y2="{y:.1f}" stroke="#303534" stroke-width="1"/>')
        parts.append(f'<text x="{ml-8}" y="{y+4:.1f}" fill="#9aa" font-family="monospace" font-size="11" text-anchor="end">{dbv:+d}</text>')
    for f in [30, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 16000]:
        if f < freqs[0] or f > freqs[-1]:
            continue
        x = x_of(f)
        parts.append(f'<line x1="{x:.1f}" y1="{mt}" x2="{x:.1f}" y2="{mt+ph}" stroke="#303534" stroke-width="1"/>')
        parts.append(f'<text x="{x:.1f}" y="{mt+ph+18}" fill="#9aa" font-family="monospace" font-size="11" text-anchor="middle">{f}</text>')
    parts.append(f'<text x="{ml+pw}" y="{mt+ph+36}" fill="#9aa" font-family="monospace" font-size="11" text-anchor="end">Hz</text>')
    for label, vals, color, width in [("raw", delta, "#91d7a0", 1.2), ("smooth", smooth, "#c77be0", 2.2)]:
        pts = []
        for f, d in zip(freqs, vals):
            pts.append(f"{x_of(f):.1f},{y_of(d):.1f}")
        parts.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="{width}" opacity="0.9"/>')
    parts.append('</svg>')
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def cmd_gen(args):
    shape = None
    if args.shape_hs:
        f0, gain_db, q = args.shape_hs
        shape = {"type": "hs", "f0": f0, "gain_db": gain_db, "q": q}
    x, nlead, ndur, ntail = generate_sweep(
        args.fs, args.f1, args.f2, args.dur, args.lead, args.tail, args.amp_db,
        args.fade, shape)
    chans = [x] if args.mono else [x, x]
    write_wav(args.out, args.fs, chans, args.bits)
    meta = {
        "fs": args.fs, "f1": args.f1, "f2": args.f2, "dur": args.dur,
        "lead": args.lead, "tail": args.tail, "amp_db": args.amp_db,
        "bits": args.bits, "channels": 1 if args.mono else 2,
        "fade_s": args.fade,
    }
    if shape:
        meta["shape"] = shape
    if args.meta is None:
        # Keep compatibility with the existing metadata filename style.
        pass
    meta_path = args.meta or os.path.splitext(args.out)[0] + ".json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"wrote {args.out} ({args.fs} Hz, {args.bits}-bit, "
          f"{'mono' if args.mono else 'stereo'}, {len(x)/args.fs:.2f}s)")
    print(f"wrote {meta_path}")


def load_meta(args):
    if args.meta:
        with open(args.meta, "r", encoding="utf-8") as f:
            return json.load(f)
    for cand in [os.path.splitext(args.test)[0] + ".json",
                 os.path.join(os.path.dirname(os.path.abspath(args.test)), "sweep.json"),
                 "sweep.json"]:
        if os.path.isfile(cand):
            with open(cand, "r", encoding="utf-8") as f:
                return json.load(f)
    raise SystemExit("metadata JSON not found; pass --meta path/to/sweep.json")


def cmd_compare(args):
    meta = load_meta(args)
    cal = load_cal(args.cal) if args.cal else None
    base_rows, _ = response_curve(args.baseline, meta, args.fmin, args.fmax,
                                  args.onset, args.channel, args.points_per_octave, cal)
    test_rows, _ = response_curve(args.test, meta, args.fmin, args.fmax,
                                  args.onset, args.channel, args.points_per_octave, cal)
    # Use the common frequency grid (they are generated identically).
    n = min(len(base_rows), len(test_rows))
    freqs = [base_rows[i][0] for i in range(n)]
    delta = [test_rows[i][1] - base_rows[i][1] for i in range(n)]
    smooth = smooth_rows(list(zip(freqs, delta)), args.smooth)
    lines = ["freq_hz,baseline_db,test_db,delta_db,delta_smooth_db"]
    for i in range(n):
        lines.append(f"{freqs[i]:.3f},{base_rows[i][1]:.3f},{test_rows[i][1]:.3f},"
                     f"{delta[i]:.3f},{smooth[i]:.3f}")
    out_path = args.out or (os.path.splitext(args.test)[0] + "_vs_base.csv")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {out_path}")
    if args.svg:
        title = os.path.basename(args.test) + " - baseline (relative dB)"
        write_svg(args.svg, freqs, delta, smooth, title)
        print(f"wrote {args.svg}")
    # Compact summary at useful frequencies.
    print("\n f(Hz)   delta_dB  smooth_dB")
    for f in [50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800,
              1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000]:
        if f < freqs[0] or f > freqs[-1]:
            continue
        i = min(range(n), key=lambda j: abs(math.log(freqs[j] / f)))
        print(f"{freqs[i]:8.1f} {delta[i]:+9.2f} {smooth[i]:+9.2f}")
    # Extremes on the smoothed curve.
    imax = max(range(n), key=lambda i: smooth[i])
    imin = min(range(n), key=lambda i: smooth[i])
    print(f"\nmax delta: {smooth[imax]:+.2f} dB at {freqs[imax]:.1f} Hz")
    print(f"min delta: {smooth[imin]:+.2f} dB at {freqs[imin]:.1f} Hz")


def cmd_analyze(args):
    meta = load_meta(args)
    cal = load_cal(args.cal) if args.cal else None
    rows, _ = response_curve(args.rec, meta, args.fmin, args.fmax,
                             args.onset, args.channel, args.points_per_octave, cal)
    out_path = args.out or (os.path.splitext(args.rec)[0] + "_response.csv")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("freq_hz,level_db\n")
        for fr, db in rows:
            f.write(f"{fr:.3f},{db:.3f}\n")
    print(f"wrote {out_path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen", help="generate log sweep WAV + metadata JSON")
    g.add_argument("--out", required=True)
    g.add_argument("--meta")
    g.add_argument("--fs", type=int, default=48000)
    g.add_argument("--f1", type=float, default=20.0)
    g.add_argument("--f2", type=float, default=20000.0)
    g.add_argument("--dur", type=float, default=8.0)
    g.add_argument("--lead", type=float, default=1.0)
    g.add_argument("--tail", type=float, default=1.0)
    g.add_argument("--amp-db", type=float, default=-12.0)
    g.add_argument("--fade", type=float, default=0.01)
    g.add_argument("--bits", type=int, default=16, choices=(16, 24, 32))
    g.add_argument("--shape-hs", nargs=3, type=float, metavar=("F0", "GAIN_DB", "Q"),
                   help="optional RBJ high-shelf de-emphasis applied to the sweep (e.g. 10000 -12 0.707)")
    g.add_argument("--mono", action="store_true")
    g.set_defaults(func=cmd_gen)

    c = sub.add_parser("compare", help="compare a test recording with a baseline")
    c.add_argument("--meta", help="sweep metadata JSON (default: search next to --test)")
    c.add_argument("--baseline", required=True)
    c.add_argument("--test", required=True)
    c.add_argument("--out", help="CSV output")
    c.add_argument("--svg", help="optional SVG plot output")
    c.add_argument("--fmin", type=float, default=30.0)
    c.add_argument("--fmax", type=float, default=16000.0)
    c.add_argument("--points-per-octave", type=int, default=12)
    c.add_argument("--smooth", type=int, default=5, help="moving-average points on the log grid")
    c.add_argument("--onset", type=float, help="override detected sweep onset in seconds")
    c.add_argument("--channel", type=int, help="0-based recording channel (default: loudest)")
    c.add_argument("--cal", help="optional mic calibration curve (cancels in baseline/test ratio)")
    c.set_defaults(func=cmd_compare)

    a = sub.add_parser("analyze", help="write absolute envelope curve for one recording")
    a.add_argument("--meta", help="sweep metadata JSON")
    a.add_argument("--rec", required=True)
    a.add_argument("--out")
    a.add_argument("--fmin", type=float, default=30.0)
    a.add_argument("--fmax", type=float, default=16000.0)
    a.add_argument("--points-per-octave", type=int, default=12)
    a.add_argument("--onset", type=float)
    a.add_argument("--channel", type=int)
    a.add_argument("--cal", help="optional mic calibration curve (applied to absolute level)")
    a.set_defaults(func=cmd_analyze)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
