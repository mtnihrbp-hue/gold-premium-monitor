"""Forward test v3, "by when" (the owner's question, 2026-12-11): for each pass mark proposed for v3, the chance it is
met after L months if the past skill holds, measured on past windows (as L1 was, RD_ORDERFLOW.md 6.10).

The past forecasts are the aligned reruns' out-of-sample forecasts (RD_DATA_MAP.md 2.2; research/data/rd_dm/e8_prod/:
the panel on production's fetch with true dates and the fillers out, cut 2026-10-29), each made from the data before
its day:
- R3, E-5's fall risk: the chance that 18K's lowest close in the 40 trading days after t+1 is 10% or more below t+1's
  close; M0 the training base rate (fall_risk.json). Its outcome closes 41 trading days after t.
- E-1b, the calm model: X, the log of 18K's realised volatility over the 20 trading days from t+2 (calm_forecasts_b.json).
  Its outcome closes 21 trading days after t.

A forward test started on day s and judged L months later (T) is scored on the days from s whose outcome has closed
by T. Every s at the start of a month from 2018-01 to the last that fits before 2026-10-29. The marks:
- M-R3:   R3's Brier skill against M0 of +5% or more (E-5's own bar); +2% reported beside it.
- M-E1a:  the realised volatility inside its 80% interval, X + the 10th and 90th percentiles of the errors
          (actual - X) of the last 750 days whose outcome closed before t (250 at least): coverage within 75-85%.
- M-E1b:  18K's 20-day move (t+1 to t+21) inside the 80% band, the trailing mean 20-day move (the closed ones of
          the last 750 days) +/- 1.2816 * exp(X) * sqrt(20): coverage within 75-85%.
- M-E1c:  E-1's own registered measure on the forward span: X's squared error on the log realised volatility 5% or
          more below H's (the HAR on 18K alone); X against P (persistence) reported beside it.
Reported for L = 1 to 36 months: the windows, the share meeting the mark, and the first L at which it reaches 80%.

-> research/data/rd_dm/v3_power.txt
    python research/rd_v3_power.py
"""
import json
import math
import os
import sys
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_fall_risk as e5  # noqa: E402

DM = os.path.join(HERE, "data", "rd_dm", "e8_prod")
sys.stdout.reconfigure(encoding="utf-8")
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def add_months(d, k):
    m = d.month - 1 + k
    return date(d.year + m // 12, m % 12 + 1, 1)


def main():
    rows = json.load(open(os.path.join(DM, "panel.json"), encoding="utf-8"))["rows"]
    dates = [date.fromisoformat(r["date"]) for r in rows]
    n = len(rows)
    y = e5.target(rows)
    fr = json.load(open(os.path.join(DM, "fall_risk.json"), encoding="utf-8"))
    calm = json.load(open(os.path.join(DM, "calm_forecasts_b.json"), encoding="utf-8"))
    g = [r["g18"] for r in rows]

    # per-day scores, each with the index at which its outcome is known
    r3 = {}                                         # i -> (R3, M0, y), known at i + 41
    for i, r in enumerate(rows):
        f = fr.get(r["date"])
        if f and f.get("R3") is not None and f.get("M0") is not None and y[i] is not None:
            r3[i] = (f["R3"], f["M0"], y[i])
    X = {i: calm[r["date"]]["X"] for i, r in enumerate(rows) if r["date"] in calm and calm[r["date"]].get("X") is not None}
    act = {i: calm[r["date"]].get("actual") for i, r in enumerate(rows) if r["date"] in calm}
    mv20 = {i: math.log(g[i + 21] / g[i + 1]) for i in range(n - 21)}
    e1a, e1b = {}, {}                               # i -> hit (0/1), known at i + 21
    err = {i: tuple((calm[rows[i]["date"]][k] - act[i]) ** 2 for k in "XHP") for i in X
           if act.get(i) is not None and all(calm[rows[i]["date"]].get(k) is not None for k in "XHP")
           and dates[i] >= date(2018, 1, 1)}
    for i in sorted(X):
        if i < 750 or act.get(i) is None or i not in mv20:
            continue
        closed = [j for j in range(i - 771, i - 21) if j in X and act.get(j) is not None]
        if len(closed) >= 250:
            errs = np.array([act[j] - X[j] for j in closed])
            lo, hi = np.percentile(errs, [10, 90])
            e1a[i] = 1.0 if X[i] + lo <= act[i] <= X[i] + hi else 0.0
        past = [mv20[j] for j in range(i - 771, i - 21) if j in mv20]
        if len(past) >= 250:
            half = 1.2816 * math.exp(X[i]) * math.sqrt(20)
            m = float(np.mean(past))
            e1b[i] = 1.0 if m - half <= mv20[i] <= m + half else 0.0
    out("Past out-of-sample forecasts, aligned panel (to 2026-10-29):")
    out(f"   R3: {len(r3)} days {dates[min(r3)]} to {dates[max(r3)]}; falls {sum(v[2] for v in r3.values())}")
    out(f"   E-1b interval on realised volatility: {len(e1a)} days, coverage {np.mean(list(e1a.values())):.1%}")
    out(f"   E-1b band on the 20-day move: {len(e1b)} days, coverage {np.mean(list(e1b.values())):.1%}")

    def scored(start, T, keys, lag):
        last = max((k for k, d in enumerate(dates) if d < T), default=-1)
        return [i for i in keys if dates[i] >= start and i + lag <= last]

    def met_r3(idx, bar):
        if not idx:
            return False
        bm = np.mean([(r3[i][0] - r3[i][2]) ** 2 for i in idx])
        bb = np.mean([(r3[i][1] - r3[i][2]) ** 2 for i in idx])
        return bb > 0 and 1 - bm / bb >= bar

    def met_mse(idx, ref, bar=0.05):
        if not idx:
            return False
        ex = np.mean([err[i][0] for i in idx])
        er = np.mean([err[i][ref] for i in idx])
        return er > 0 and 1 - ex / er >= bar

    def met_cov(idx, hits):
        return bool(idx) and 0.75 <= np.mean([hits[i] for i in idx]) <= 0.85

    marks = {
        "M-R3 (R3 Brier skill +5%)": (lambda s, T: met_r3(scored(s, T, r3, 41), 0.05)),
        "   R3 at +2% (reported)": (lambda s, T: met_r3(scored(s, T, r3, 41), 0.02)),
        "M-E1a (realised vol in its 80% interval, 75-85%)": (lambda s, T: met_cov(scored(s, T, e1a, 21), e1a)),
        "M-E1b (20-day move in the 80% band, 75-85%)": (lambda s, T: met_cov(scored(s, T, e1b, 21), e1b)),
        "M-E1c (X's error 5% below H's, E-1's measure)": (lambda s, T: met_mse(scored(s, T, err, 21), 1)),
        "   X's error 5% below P's (reported)": (lambda s, T: met_mse(scored(s, T, err, 21), 2)),
    }
    end = dates[-1]
    out("\nThe chance a forward test started at a month's start meets the mark L months later (past windows):")
    for name, f in marks.items():
        res = {}
        for L in range(1, 37):
            starts = []
            s = date(2018, 1, 1)
            while add_months(s, L) <= end:
                starts.append(s)
                s = add_months(s, 1)
            if not starts:
                continue
            res[L] = (np.mean([f(s, add_months(s, L)) for s in starts]), len(starts))
        first = next((L for L in sorted(res) if res[L][0] >= 0.80), None)
        out(f"\n{name}")
        out("   " + "  ".join(f"{L}m {res[L][0]:.0%} ({res[L][1]})" for L in (3, 6, 9, 12, 18, 24, 30, 36) if L in res))
        out(f"   first L reaching 80%: {f'{first} months' if first else 'none within 36 months'}"
            + (f"; the 12 months after it: " + " ".join(f"{res[L][0]:.0%}" for L in range(first, min(first + 12, 37)) if L in res)
               if first else ""))
    with open(os.path.join(HERE, "data", "rd_dm", "v3_power.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
