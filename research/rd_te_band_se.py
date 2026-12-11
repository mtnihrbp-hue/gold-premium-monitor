"""Track E, before registration: how precisely a period's coverage of an 80% band can be measured (RD_PREDICTION.md
section 8). M0's band only (the 10th-90th percentile of the 3-hour changes of the windows that ended in the trailing
20 days for T1, 7 days for T2), whose coverage Track C already published for T1; no candidate band is built.

Reported per period: windows, days, M0's coverage, its day-block bootstrap standard error, and the chance that a band
with a true 80% coverage lands outside 75-85% in that period (normal approximation on that error).

-> research/data/rd_te/band_se.txt
    python research/rd_te_band_se.py
"""
import math
import os
import random
import sys
from collections import defaultdict
from datetime import timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_te_power as P  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def run(label, wins, moves, periods, lookback):
    ends = [w["end"] for w in wins]
    hit = {}
    for i, w in enumerate(wins):
        past = [moves[j] for j in range(len(wins)) if w["t"] - timedelta(days=lookback) <= ends[j] < w["t"]]
        if len(past) >= 50:
            lo, hi = np.percentile(past, [10, 90])
            hit[i] = lo <= moves[i] <= hi
    out(f"\n{label} (M0: trailing {lookback} days)")
    rng = random.Random(11)
    for name, a, b in periods:
        idx = [i for i in hit if a <= wins[i]["day"] < b]
        by = defaultdict(list)
        for i in idx:
            by[wins[i]["day"]].append(hit[i])
        dl = sorted(by)
        cov = np.mean([hit[i] for i in idx])
        bs = []
        for _ in range(2000):
            s = [h for _ in dl for h in by[dl[rng.randrange(len(dl))]]]
            bs.append(np.mean(s))
        se = float(np.std(bs))
        miss = 2 * (1 - 0.5 * (1 + math.erf(0.05 / se / math.sqrt(2))))
        out(f"   {name}: {len(idx)} windows on {len(dl)} days; M0 coverage {cov:.1%}, SE {se * 100:.1f} points; "
            f"a true 80% band falls outside 75-85% with chance {miss:.0%}")


def main():
    label, wins, y, periods, _ = P.t1()
    run(label, wins, [w["y18"] for w in wins], periods, 20)
    label, wins, y, periods, _ = P.t2()
    run(label, wins, [w["y"] for w in wins], periods, 7)
    with open(os.path.join(P.OUT, "band_se.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
