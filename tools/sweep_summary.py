#!/usr/bin/env python3
"""Print compact level table from a sweep_measure compare CSV."""
from __future__ import annotations

import csv
import sys

DEFAULT_FREQS = [30, 50, 80, 100, 160, 250, 400, 630, 1000, 1250, 1600,
                 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000]


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: sweep_summary.py compare.csv [title]")
    path = sys.argv[1]
    title = sys.argv[2] if len(sys.argv) > 2 else path
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit("empty CSV")
    print(title)
    print(" f(Hz)   delta   smooth    base    test")
    for target in DEFAULT_FREQS:
        row = min(rows, key=lambda r: abs(float(r["freq_hz"]) - target))
        print(f"{float(row['freq_hz']):8.1f} {float(row['delta_db']):+8.2f} "
              f"{float(row['delta_smooth_db']):+8.2f} "
              f"{float(row['baseline_db']):7.1f} {float(row['test_db']):7.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
