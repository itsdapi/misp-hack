#!/usr/bin/env python3
"""Fit RBJ Q (and optionally gain) to a measured compare CSV."""
from __future__ import annotations

import csv
import math
import sys

from rbj_compare import rbj_db


def load(path: str, fmin: float, fmax: float):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [(float(r["freq_hz"]), float(r["delta_smooth_db"])) for r in rows
            if fmin <= float(r["freq_hz"]) <= fmax]


def rms(rows, kind, f0, gain, q, fs):
    return math.sqrt(sum((d - rbj_db(kind, f, fs, f0, gain, q)) ** 2
                         for f, d in rows) / len(rows))


def main() -> int:
    if len(sys.argv) < 6:
        raise SystemExit("usage: fit_rbj.py csv kind f0 gain fs [fmin fmax]")
    path, kind = sys.argv[1], sys.argv[2]
    f0, gain, fs = map(float, sys.argv[3:6])
    fmin = float(sys.argv[6]) if len(sys.argv) > 6 else 100.0
    fmax = float(sys.argv[7]) if len(sys.argv) > 7 else 1300.0
    rows = load(path, fmin, fmax)
    best = None
    q = 0.05
    while q <= 20.0001:
        e = rms(rows, kind, f0, gain, q, fs)
        if best is None or e < best[0]:
            best = (e, q)
        q += 0.01
    print(f"{path}: {kind} f0={f0:g} gain={gain:g} fs={fs:g} "
          f"range={fmin:g}-{fmax:g} n={len(rows)}")
    print(f"best Q={best[1]:.2f} RMS={best[0]:.2f} dB")
    for qv in (0.5, 0.707, 1.0, 1.5, 2.0):
        print(f"  Q={qv:g}: RMS={rms(rows, kind, f0, gain, qv, fs):.2f} dB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
