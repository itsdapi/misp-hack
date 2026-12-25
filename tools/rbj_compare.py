#!/usr/bin/env python3
"""Compare a measured sweep delta CSV against RBJ biquad models."""
from __future__ import annotations

import csv
import math
import sys


def rbj_db(kind: str, f: float, fs: float, f0: float, gain: float, q: float) -> float:
    w0 = 2.0 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    q = max(q, 1e-4)
    A = 10.0 ** (gain / 40.0)
    alpha = sw / (2.0 * q)
    if kind in ("hs_s", "ls_s"):
        # Q field carries the RBJ shelf slope S, not Q.
        s = max(q, 1e-4)
        rad = max((A + 1.0 / A) * (1.0 / s - 1.0) + 2.0, 1e-6)
        alpha = sw * 0.5 * math.sqrt(rad)
        kind = "hs" if kind == "hs_s" else "ls"
    if kind == "peak":
        b0, b1, b2 = 1 + alpha * A, -2 * cw, 1 - alpha * A
        a0, a1, a2 = 1 + alpha / A, -2 * cw, 1 - alpha / A
    elif kind == "hp":
        b0, b1, b2 = (1 + cw) / 2, -(1 + cw), (1 + cw) / 2
        a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
    elif kind == "lp":
        b0, b1, b2 = (1 - cw) / 2, 1 - cw, (1 - cw) / 2
        a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
    elif kind == "hs":
        k = 2 * math.sqrt(A) * alpha
        b0 = A * ((A + 1) + (A - 1) * cw + k)
        b1 = -2 * A * ((A - 1) + (A + 1) * cw)
        b2 = A * ((A + 1) + (A - 1) * cw - k)
        a0 = (A + 1) - (A - 1) * cw + k
        a1 = 2 * ((A - 1) - (A + 1) * cw)
        a2 = (A + 1) - (A - 1) * cw - k
    elif kind == "ls":
        k = 2 * math.sqrt(A) * alpha
        b0 = A * ((A + 1) - (A - 1) * cw + k)
        b1 = 2 * A * ((A - 1) - (A + 1) * cw)
        b2 = A * ((A + 1) - (A - 1) * cw - k)
        a0 = (A + 1) + (A - 1) * cw + k
        a1 = -2 * ((A - 1) + (A + 1) * cw)
        a2 = (A + 1) + (A - 1) * cw - k
    else:
        raise ValueError(kind)
    w = 2 * math.pi * f / fs
    z1 = complex(math.cos(w), -math.sin(w))
    z2 = z1 * z1
    h = (b0 + b1 * z1 + b2 * z2) / (a0 + a1 * z1 + a2 * z2)
    return 20.0 * math.log10(max(abs(h), 1e-12))


def load(path: str):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [(float(r["freq_hz"]), float(r["delta_smooth_db"])) for r in rows]


def main() -> int:
    if len(sys.argv) < 7:
        raise SystemExit("usage: rbj_compare.py csv kind f0 gain q fs [fmin fmax]")
    path, kind = sys.argv[1], sys.argv[2]
    f0, gain, q, fs = map(float, sys.argv[3:7])
    fmin = float(sys.argv[7]) if len(sys.argv) > 7 else 30.0
    fmax = float(sys.argv[8]) if len(sys.argv) > 8 else 2500.0
    rows = [(f, d) for f, d in load(path) if fmin <= f <= fmax]
    print(f"{path}: {kind} f0={f0:g} gain={gain:g} q={q:g} fs={fs:g} ({fmin:g}-{fmax:g} Hz)")
    print("   f(Hz)  meas   model   diff")
    errs = []
    for f, d in rows:
        m = rbj_db(kind, f, fs, f0, gain, q)
        errs.append(d - m)
        if any(abs(math.log(f / t)) < 0.04 for t in
               (50, 100, 160, 250, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500,
                4000, 6300, 8000, 10000, 12500, 16000)):
            print(f"{f:8.1f} {d:+6.2f} {m:+7.2f} {d - m:+7.2f}")
    rms = math.sqrt(sum(e * e for e in errs) / max(1, len(errs)))
    print(f"RMS error: {rms:.2f} dB over {len(errs)} points")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
