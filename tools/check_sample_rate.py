#!/usr/bin/env python3
"""Compare a measured bell delta against RBJ at candidate sample rates."""
from __future__ import annotations

import csv
import math
import sys

from rbj_compare import rbj_db


def main() -> int:
    if len(sys.argv) < 6:
        raise SystemExit("usage: check_sample_rate.py csv f0 gain q fmin fmax")
    path = sys.argv[1]
    f0, gain, q, fmin, fmax = map(float, sys.argv[2:7])
    with open(path, newline="", encoding="utf-8") as f:
        rows = [(float(r["freq_hz"]), float(r["delta_db"])) for r in csv.DictReader(f)
                if fmin <= float(r["freq_hz"]) <= fmax]
    print(f"{path}: Bell f0={f0:g} gain={gain:g} q={q:g} n={len(rows)}")
    for fs in (48000.0, 44100.0):
        errs = [d - rbj_db("peak", f, fs, f0, gain, q) for f, d in rows]
        rms = math.sqrt(sum(e * e for e in errs) / len(errs))
        bias = sum(errs) / len(errs)
        print(f"  fs={fs:g}: RMS={rms:.2f} dB bias={bias:+.2f} dB")
    print("   f(Hz)  meas   48k    44.1k")
    for f, d in rows:
        if abs(f - f0) / f0 < 0.28:
            print(f"{f:8.1f} {d:+6.2f} {rbj_db('peak', f, 48000, f0, gain, q):+6.2f} "
                  f"{rbj_db('peak', f, 44100, f0, gain, q):+6.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
