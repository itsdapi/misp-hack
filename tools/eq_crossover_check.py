"""Necessary amplitude bounds for the EQ77 two-branch hypothesis, offline only.

Input for each run, in order: stock B0, restored slot 0 before gain restoration,
restored gain, restored ten ordinary slots. Use the same reference for both runs.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools.eq_tail_compare import inverse_butter, read_sweep

CANDIDATES = [(2, 4000), (3, 3260), (3, 3270), (3, 3280), (3, 4000)]
TOLERANCES = [0, .25, .5, .75, 1.0]


def treble_bounds(stock, before_gain, after_gain, ten, transfer, tolerance_db):
    """Lower and upper bounds on the same treble magnitude in linear units.

    The common treble signal is T. Two woofer signals W and V may differ.
    before_gain = |T + gW|, after_gain = |T + W|
    stock = |T + HV|, ten = |T + V|
    Subtract g times the second complex signal from the first, and H times
    the fourth from the third. The triangle inequality gives the bounds.
    """
    if not 0 <= tolerance_db < 17.7:
        raise ValueError("tolerance must keep the gain ratio below one")
    factor = 10**(tolerance_db/20)
    g = 10**(-17.7/20)
    # Each recording and the nominal gain change have independent error bounds.
    # The expression is monotone in the gain ratio; test both endpoints.
    lower = np.maximum(0, np.minimum.reduce([
        (before_gain/factor - ratio*after_gain*factor)/(1-ratio)
        for ratio in (g/factor, g*factor)
    ]))
    denom = abs(1-transfer)
    with np.errstate(divide="ignore"):
        upper = np.where(denom == 0, np.inf,
                         factor*(stock + abs(transfer)*ten)/denom)
    return lower, upper


def conflict_db(lower, upper):
    """Positive if the candidate fails the necessary condition."""
    return 20*np.log10(np.maximum(1, lower/upper))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("captures", type=Path, nargs=8,
                        help="B0, check/reopen, gain, ten for each of two runs")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    meta = json.loads(args.reference.read_text())
    f = 35*2**(np.arange(797)/96)
    f = f[(f >= 2500) & (f <= 5500)]
    focus = (f >= 4200) & (f <= 5100)
    hp = inverse_butter(f, 45, 3, True)
    rows = []
    for run in range(2):
        files = args.captures[4*run:4*run+4]
        mags = [abs(read_sweep(path, meta, f)) for path in files]
        if not np.all(np.isfinite(mags)) or np.min(mags) <= 0:
            raise ValueError("missing sweep energy")
        for order, hz in CANDIDATES:
            h = 1/(hp*inverse_butter(f, hz, order, False))
            for tol in TOLERANCES:
                low, high = treble_bounds(*mags, h, tol)
                gaps = conflict_db(low, high)
                rows.extend((run+1, order, hz, tol, round(freq, 4), l, u, gap)
                            for freq, l, u, gap in zip(f, low/mags[0], high/mags[0], gaps))
                if tol in (0, .5, 1):
                    print(f"Run {run+1}, LP{order} {hz} Hz, ±{tol} dB: "
                          f"{np.count_nonzero(gaps[focus]>0)}/{focus.sum()} conflicts "
                          f"at 4200–5100 Hz, median gap {np.median(gaps[focus]):.2f} dB")
    with args.out.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["run", "LP_order", "LP_Hz", "tolerance_dB", "frequency_Hz",
                         "treble_min_over_B0", "treble_max_over_B0", "conflict_dB"])
        writer.writerows(rows)


if __name__ == "__main__":
    main()
