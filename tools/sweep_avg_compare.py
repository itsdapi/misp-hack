#!/usr/bin/env python3
"""Compare averaged sweep responses: N baseline recordings vs N test recordings."""
from __future__ import annotations

import argparse
import math
import os
import sys

from sweep_measure import (
    load_cal,
    load_meta,
    response_curve,
    smooth_rows,
    write_svg,
)

SUMMARY_FREQS = [30, 50, 80, 100, 160, 250, 400, 500, 630, 800, 1000, 1250,
                 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000,
                 12500, 16000]


def average_curve(paths, meta, fmin, fmax, points_per_octave, cal):
    """Average magnitude responses in dB (phase is not stable across runs)."""
    curves = []
    for path in paths:
        rows, _ = response_curve(path, meta, fmin, fmax, None, None,
                                 points_per_octave, cal)
        curves.append(rows)
    n = min(len(c) for c in curves)
    freqs = [curves[0][i][0] for i in range(n)]
    avg = [sum(c[i][1] for c in curves) / len(curves) for i in range(n)]
    return freqs, avg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--baseline", nargs="+", required=True)
    ap.add_argument("--test", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cal")
    ap.add_argument("--fmin", type=float, default=30.0)
    ap.add_argument("--fmax", type=float, default=16000.0)
    ap.add_argument("--points-per-octave", type=int, default=12)
    ap.add_argument("--smooth", type=int, default=5)
    ap.add_argument("--svg")
    args = ap.parse_args()

    meta = load_meta(args)
    cal = load_cal(args.cal) if args.cal else None
    freqs, base = average_curve(args.baseline, meta, args.fmin, args.fmax,
                                args.points_per_octave, cal)
    _, test = average_curve(args.test, meta, args.fmin, args.fmax,
                            args.points_per_octave, cal)
    delta = [test[i] - base[i] for i in range(len(freqs))]
    smooth = smooth_rows(list(zip(freqs, delta)), args.smooth)
    lines = ["freq_hz,baseline_db,test_db,delta_db,delta_smooth_db"]
    for i, f in enumerate(freqs):
        lines.append(f"{f:.3f},{base[i]:.3f},{test[i]:.3f},"
                     f"{delta[i]:.3f},{smooth[i]:.3f}")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"wrote {args.out} (baseline n={len(args.baseline)}, test n={len(args.test)})")
    if args.svg:
        title = os.path.basename(args.test[0]) + " avg - baseline avg (relative dB)"
        write_svg(args.svg, freqs, delta, smooth, title)
        print(f"wrote {args.svg}")

    print("\n f(Hz)   delta   smooth    base    test")
    n = len(freqs)
    for target in SUMMARY_FREQS:
        if target < freqs[0] or target > freqs[-1]:
            continue
        i = min(range(n), key=lambda j: abs(math.log(freqs[j] / target)))
        print(f"{freqs[i]:8.1f} {delta[i]:+8.2f} {smooth[i]:+8.2f} "
              f"{base[i]:7.1f} {test[i]:7.1f}")
    imax = max(range(n), key=lambda i: smooth[i])
    imin = min(range(n), key=lambda i: smooth[i])
    print(f"\nmax delta: {smooth[imax]:+.2f} dB at {freqs[imax]:.1f} Hz")
    print(f"min delta: {smooth[imin]:+.2f} dB at {freqs[imin]:.1f} Hz")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
