"""R3's calibration (forward test v3's fall risk, RD_DATA_MAP 2.3), on aligned data: do its probabilities mean what
they say? Asked by the main session, 2026-12-11, because a revamp may print R3. The rule below is fixed before the run
and committed with it.

R3 (research/rd_fall_risk.py): a ridge logistic (C = 0.3) on "18K 20d", "real dollar vs 5y" and "calm forecast";
y = 1 when 18K's lowest close in the 40 trading days after t+1 is 10% or more below t+1's close.

Data: the aligned rerun's own inputs (data/rd_dm/e8_prod/: panel.json, calm_forecasts_b.json; data/macro.json),
tgju to 2026-10-29. The script first rebuilds R3's walk-forward probabilities and checks them against
e8_prod/fall_risk.json: they must agree to 1e-9, or it stops.

Two sets of forecasts:
- OUT OF SAMPLE: the walk-forward (monthly refit, purged by 41 days, trained from 2015-03, tested from 2018), as
  stored. This is what a reader would be shown.
- IN SAMPLE: one fit on every labelled day from 2015-03, predicting the same days. It shows the model's best case;
  the gap between the two is what the walk-forward costs.

Reported, for each set, over 2018 to the last labelled day and by E-12's periods (P1 2018-19, P2 2020-23, P3 2024-):
1. Reliability bins, fixed: [0, 5), [5, 10), [10, 20), [20, 30), [30, 50), [50, 100] percent. For each: days, the
   mean forecast, the observed rate, and about how many independent 40-day windows the days span.
2. Calibration in the large: the mean forecast minus the observed rate, in points.
3. Calibration slope and intercept: a logistic fit of y on logit(p). Perfect calibration is slope 1, intercept 0.
4. 90% intervals for 2 and 3 by a moving-block bootstrap, blocks of 40 trading days, 2,000 resamples. Days are not
   independent: a 40-day outcome overlaps its neighbours, so a plain interval would be far too narrow.

The reading, fixed:
- CALIBRATED (no evidence against): the slope's 90% interval contains 1 AND the large-scale gap's contains 0.
- OVER-CONFIDENT: the slope's interval lies wholly below 1 (forecasts too extreme). UNDER-CONFIDENT: wholly above 1.
- BIASED HIGH / LOW: the large-scale gap's interval lies wholly above / below 0.
Only the out-of-sample, whole-span verdict bears on printing R3. The periods and the in-sample set are context.

    python research/rd_r3_calibration.py
Output: data/rd_dm/r3_calibration.txt.
"""
import json
import os
import sys
from datetime import date

import numpy as np
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = os.path.join(HERE, "data")
E8 = os.path.join(DATA, "rd_dm", "e8_prod")
OUT = os.path.join(DATA, "rd_dm", "r3_calibration.txt")
BINS = (0.0, 0.05, 0.10, 0.20, 0.30, 0.50, 1.0001)
BLOCK, RESAMPLES = 40, 2000
LINES = []

import rd_fall_risk as FR        # noqa: E402
import rd_windows_read as g4     # noqa: E402


def out(s=""):
    print(s)
    LINES.append(s)


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def slope_intercept(p, y):
    if y.min() == y.max():
        return float("nan"), float("nan")
    m = LogisticRegression(C=1e6, max_iter=2000).fit(logit(p).reshape(-1, 1), y)
    return float(m.coef_[0][0]), float(m.intercept_[0])


def block_boot(p, y, rng):
    n = len(p)
    k = int(np.ceil(n / BLOCK))
    starts = np.arange(0, max(1, n - BLOCK + 1))
    gaps, slopes, inters = [], [], []
    for _ in range(RESAMPLES):
        idx = np.concatenate([np.arange(s, min(n, s + BLOCK)) for s in rng.choice(starts, size=k)])[:n]
        pp, yy = p[idx], y[idx]
        gaps.append((pp.mean() - yy.mean()) * 100)
        s, i = slope_intercept(pp, yy)
        slopes.append(s)
        inters.append(i)
    q = lambda a: tuple(np.nanpercentile(a, [5, 95]))
    return q(gaps), q(slopes), q(inters)


def verdict(gap_ci, slope_ci):
    words = []
    if slope_ci[1] < 1:
        words.append("OVER-CONFIDENT")
    elif slope_ci[0] > 1:
        words.append("UNDER-CONFIDENT")
    if gap_ci[0] > 0:
        words.append("BIASED HIGH")
    elif gap_ci[1] < 0:
        words.append("BIASED LOW")
    return ", ".join(words) if words else "CALIBRATED (no evidence against)"


def report(label, p, y, rng):
    out(f"  {label}: {len(p)} days, about {len(p) // BLOCK} independent windows; mean forecast {p.mean():.1%}, observed {y.mean():.1%}")
    out("     bin          days  windows  mean forecast  observed")
    for a, b in zip(BINS, BINS[1:]):
        m = (p >= a) & (p < b)
        if m.sum():
            out(f"     {a * 100:3.0f}-{min(b, 1) * 100:3.0f}%   {m.sum():6d}  {m.sum() // BLOCK:7d}  {p[m].mean():13.1%}  {y[m].mean():8.1%}")
    s, i = slope_intercept(p, y)
    gap_ci, slope_ci, int_ci = block_boot(p, y, rng)
    gap = (p.mean() - y.mean()) * 100
    out(f"     in the large: {gap:+.1f} points (90% {gap_ci[0]:+.1f} to {gap_ci[1]:+.1f}); slope {s:.2f} "
        f"(90% {slope_ci[0]:.2f} to {slope_ci[1]:.2f}); intercept {i:+.2f} (90% {int_ci[0]:+.2f} to {int_ci[1]:+.2f})")
    out(f"     reading: {verdict(gap_ci, slope_ci)}")


def main():
    rng = np.random.default_rng(20261212)
    rows = json.load(open(os.path.join(E8, "panel.json"), encoding="utf-8"))["rows"]
    macro = json.load(open(os.path.join(DATA, "macro.json"), encoding="utf-8"))
    calm = json.load(open(os.path.join(E8, "calm_forecasts_b.json"), encoding="utf-8"))
    stored = json.load(open(os.path.join(E8, "fall_risk.json"), encoding="utf-8"))
    F = g4.drivers(rows, macro, calm)
    y = FR.target(rows)
    dates = [date.fromisoformat(r["date"]) for r in rows]

    oos = FR.walk(rows, F, y, FR.R3)
    diff = max(abs(oos[i] - stored[rows[i]["date"]]["R3"]) for i in oos)
    out(f"R3's walk-forward rebuilt: {len(oos)} days; largest difference from e8_prod/fall_risk.json {diff:.1e}")
    if diff > 1e-9:
        out("STOP: the rebuild does not match the stored forecasts")
        raise SystemExit(1)

    # in sample: one fit on every labelled day from 2015-03, with the walk-forward's fallback for a missing input
    train = [j for j in range(len(rows)) if y[j] is not None and dates[j] >= FR.TRAIN_FROM]
    test = [i for i in range(len(rows)) if dates[i] >= FR.TEST_FROM and y[i] is not None]
    ins = FR.fit(train, test, F, y, FR.R3, 0.3)
    lacking = [i for i in test if i not in ins]
    for drop in FR.R3:
        if not lacking:
            break
        sub = [k for k in FR.R3 if k != drop]
        cand = [i for i in lacking if F[i][drop] is None and all(F[i][k] is not None for k in sub)]
        if cand:
            ins.update(FR.fit(train, cand, F, y, sub, 0.3))
            lacking = [i for i in test if i not in ins]

    for name, pm in (("OUT OF SAMPLE (walk-forward, as stored)", oos), ("IN SAMPLE (one fit, 2015-03 on)", ins)):
        out(f"\n{name}")
        for label, a, b in (("2018 on", date(2018, 1, 1), date(2100, 1, 1)),) + FR.PERIODS:
            idx = [i for i in sorted(pm) if a <= dates[i] <= b and y[i] is not None]
            if not idx:
                continue
            report(f"{label} ({dates[idx[0]]} to {dates[idx[-1]]})", np.array([pm[i] for i in idx]),
                   np.array([y[i] for i in idx], dtype=float), rng)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
