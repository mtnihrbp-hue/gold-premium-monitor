"""The five-day inflow lead, before its pre-registration (RD_ORDERFLOW.md 6.10): how often would the registered test
pass on a window of the length it will be judged on, if the past repeated? Measured on the record, not assumed.

The definitions are SP-D 15's, `rd_smart_money.py` at 0721fd2, copied unchanged:
- inflow  = the 19 gold funds' individuals' net buying, (buy_I_Value - sell_I_Value) / total value, summed over funds;
- inflow5 = the same over the last 5 fund sessions, value-weighted;
- outcome = 18K from the close one 18K trading day after the signal to 5 days after that (%);
- test    = rank correlation of inflow5 with the outcome after 18K's own last 1, 5 and 20 days (ranks, residualised),
            luck = the share of 500 circular shifts (60 sessions from each end) whose |partial| reaches it.
18K: research's one series (production's fetch, true dates, fillers dropped: tgju_prod_corrected.json).

Reports: the full 2019 on figure (it should be the +0.12, luck 4% of RD_DATA_MAP 2.1), then every window of 125, 250
and 500 fund sessions (about 26, 52 and 104 weeks) starting each 20 sessions from 2019: the share with partial > 0,
the share passing partial > 0 AND luck <= 5%, and the partials' spread.

-> research/data/rd_dm/inflow5_power.txt
    python research/rd_dm_inflow5_power.py
"""
import json
import os
import sys
from collections import defaultdict
from datetime import date

import numpy as np
from scipy.stats import rankdata

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
sys.stdout.reconfigure(encoding="utf-8")
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def build():
    F = json.load(open(os.path.join(DATA, "tsetmc_gold_funds.json"), encoding="utf-8"))
    T = json.load(open(os.path.join(DATA, "rd_dm", "tgju_prod_corrected.json"), encoding="utf-8"))["geram18"]
    gd = [date.fromisoformat(r["date"]) for r in T]
    gc = np.array([float(r["close"]) for r in T])
    gix = {d: i for i, d in enumerate(gd)}
    day = defaultdict(lambda: defaultdict(float))
    for fund in F.values():
        for f in fund["flows"]:
            s = str(f["recDate"])
            k = date(int(s[:4]), int(s[4:6]), int(s[6:]))
            for key in ("buy_I_Value", "sell_I_Value", "buy_N_Value", "sell_N_Value"):
                day[k][key] += float(f.get(key) or 0)
    days = sorted(k for k in day if k in gix and day[k]["buy_I_Value"] + day[k]["buy_N_Value"] > 0)
    total = np.array([day[k]["buy_I_Value"] + day[k]["buy_N_Value"] for k in days])
    inflow = np.array([day[k]["buy_I_Value"] - day[k]["sell_I_Value"] for k in days]) / total * 100
    n = len(days)
    inflow5 = np.array([np.nansum((inflow * total)[max(0, i - 4):i + 1]) / total[max(0, i - 4):i + 1].sum()
                        for i in range(n)])
    g = np.array([gix[k] for k in days])
    fwd = np.full(n, np.nan)
    past = {k: np.full(n, np.nan) for k in (1, 5, 20)}
    for j, i in enumerate(g):
        if i + 1 + 5 < len(gc):
            fwd[j] = (gc[i + 1 + 5] / gc[i + 1] - 1) * 100
        for k in past:
            if i >= k:
                past[k][j] = (gc[i] / gc[i - k] - 1) * 100
    return days, inflow5, fwd, past


def residual(y, xs):
    X = np.column_stack([np.ones(len(y))] + xs)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta


def test(s, r, ctrl_raw, rng, shifts=500):
    m = len(s)
    rs, rr = rankdata(s) / m, rankdata(r) / m
    ctrl = [rankdata(x) / m for x in ctrl_raw]
    partial = np.corrcoef(residual(rs, ctrl), residual(rr, ctrl))[0, 1]
    res_r = residual(rr, ctrl)
    null = []
    for _ in range(shifts):
        idx = (np.arange(m) + rng.integers(min(60, m // 4), m - min(60, m // 4))) % m
        null.append(np.corrcoef(residual(rs[idx], ctrl), res_r)[0, 1])
    return partial, float(np.mean(np.abs(null) >= abs(partial)))


def main():
    days, s, r, past = build()
    ok = np.isfinite(s) & np.isfinite(r) & np.isfinite(past[1]) & np.isfinite(past[5]) & np.isfinite(past[20]) \
        & np.array([k >= date(2019, 1, 1) for k in days])
    idx = np.where(ok)[0]
    out(f"inflow5 at 5 days, 18K on production's fetch (true dates): {len(idx)} fund sessions, "
        f"{days[idx[0]]} to {days[idx[-1]]}")
    rng = np.random.default_rng(11)
    p, luck = test(s[idx], r[idx], [past[k][idx] for k in (1, 5, 20)], rng)
    out(f"   full span: after 18K's own moves {p:+.3f}, luck {luck:.1%}")
    for lab, a, b in (("2019-2022", date(2019, 1, 1), date(2022, 12, 31)), ("2023-2026", date(2023, 1, 1), date(2027, 1, 1))):
        j = [i for i in idx if a <= days[i] <= b]
        p, luck = test(s[j], r[j], [past[k][j] for k in (1, 5, 20)], rng)
        out(f"   {lab}: {p:+.3f}, luck {luck:.1%} ({len(j)} sessions)")
    out("\nWindows of the length the forward test would be judged on (starts every 20 sessions, 2019 on):")
    for w in (125, 250, 500):
        res = []
        for st in range(0, len(idx) - w + 1, 20):
            j = idx[st:st + w]
            res.append(test(s[j], r[j], [past[k][j] for k in (1, 5, 20)], rng, shifts=200))
        ps = np.array([x[0] for x in res])
        passed = np.mean([(x[0] > 0 and x[1] <= 0.05) for x in res])
        out(f"   {w:3d} sessions (~{w // 5} weeks): {len(res)} windows; partial > 0 in {np.mean(ps > 0):.0%}; "
            f"passing (partial > 0 and luck <= 5%) {passed:.0%}; partial 10th/50th/90th "
            f"{np.percentile(ps, 10):+.2f} / {np.median(ps):+.2f} / {np.percentile(ps, 90):+.2f}")
    with open(os.path.join(DATA, "rd_dm", "inflow5_power.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
