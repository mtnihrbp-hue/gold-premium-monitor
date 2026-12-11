"""Track E, before its registration: the power of the planned direction test on the data that exists, and on forward
windows of a given length (RD_PREDICTION.md section 8, the draft registration).

No input is read. The outcomes are real; the signals are synthetic, planted with a known skill, so nothing here
looks at any candidate's relation with 18K:
- the outcome: 18K higher 3 hours on (T1: production's readings, Track C's windows and rule, `rd_pr_three_hour.py`;
  T2: the phone's WallGold, one price every 15 minutes, windows from every 15-minute origin, 165-195 minutes on);
- a synthetic signal s = d * (y - mean y) + e, e ~ N(0, 1) but autocorrelated within each day as a 3-hour
  lookback input is (AR(1) along the day's windows: rho 0.67 between hourly origins, T1; 0.92 between 15-minute
  origins, T2; a fresh start each day): d set so that the true Brier skill of the forecast from s, against the base
  rate, is +2% (the pass bar), +5% or +10%. Independent noise would overstate the power;
- the planned test run on it: weekly walk-forward logistic on the signal's training rank; Brier skill against the
  training base rate by period; pass = +2% or more in 2 of 3 periods AND luck under 5% from whole-day circular
  shifts of the signal (50 shifts here, against 500 planned: enough to tell under 5% from over it).
- forward: the model fitted on every window up to 2026-12-10, applied to N new days drawn whole (with replacement)
  from the windows on hand; pass = pooled skill +2% or more and luck under 5% (100 whole-day shifts).

-> research/data/rd_te/power.txt
    python research/rd_te_power.py [n simulations, default 100]
"""
import json
import math
import os
import random
import sys
import warnings
from collections import defaultdict
from datetime import date, datetime, timedelta

import numpy as np
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_pr_three_hour as C  # noqa: E402

OUT = os.path.join(HERE, "data", "rd_te")
TEH = timedelta(hours=3, minutes=30)
sys.stdout.reconfigure(encoding="utf-8")
LINES = []


def out(s=""):
    print(s, flush=True)
    LINES.append(s)


# ------------------------------------------------------------------ the outcomes
def t1():
    wins = C.build_windows(C.readings())
    y = np.array([1.0 if w["y18"] > 0 else 0.0 for w in wins])
    periods = C.PERIODS
    return "T1 production's readings (origins 09-18 Tehran, hourly)", wins, y, periods, date(2026, 9, 1)


def t2():
    rows = json.load(open(os.path.join(HERE, "data", "rd_pr", "node.json"), encoding="utf-8"))
    px = sorted((datetime.fromisoformat(r["observed_at"][:19]), float(r["bid"])) for r in rows
                if r["source"] == "wallgold" and r["bid"] not in (None, "None"))
    ts = [t for t, _ in px]
    import bisect
    wins = []
    for i, (t, p) in enumerate(px):
        j = bisect.bisect_left(ts, t + timedelta(minutes=165))
        if j < len(px) and ts[j] <= t + timedelta(minutes=195):
            loc = t + TEH
            wins.append({"t": t, "end": ts[j], "day": loc.date(), "hour": loc.hour, "y": px[j][1] / p - 1})
    y = np.array([1.0 if w["y"] > 0 else 0.0 for w in wins])
    first = wins[0]["day"]
    periods = (("P1", first + timedelta(days=9), first + timedelta(days=17)),
               ("P2", first + timedelta(days=17), first + timedelta(days=25)),
               ("P3", first + timedelta(days=25), first + timedelta(days=34)))
    return "T2 the phone's WallGold (every 15 minutes, all hours)", wins, y, periods, periods[0][1]


# ------------------------------------------------------------------ the test
def rank_tf(train, vals):
    s = np.sort(train)
    return (np.searchsorted(s, vals, "left") + np.searchsorted(s, vals, "right")) / 2 / len(s) - 0.5


def walk(wins, x, y, start, stop, min_train=100):
    p, b = np.full(len(y), np.nan), np.full(len(y), np.nan)
    ends = np.array([(w["end"] + TEH).date() for w in wins])
    days = np.array([w["day"] for w in wins])
    a = start
    while a < stop:
        e = a + timedelta(days=7)
        tr = np.where((ends < a) & np.isfinite(x))[0]
        te = np.where((days >= a) & (days < e) & np.isfinite(x))[0]
        if len(tr) >= min_train and len(te):
            yt = y[tr]
            base = yt.mean()
            if yt.min() == yt.max():
                p[te] = base
            else:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    m = LogisticRegression(C=1.0).fit(rank_tf(x[tr], x[tr])[:, None], yt)
                p[te] = m.predict_proba(rank_tf(x[tr], x[te])[:, None])[:, 1]
            b[te] = base
        a = e
    return p, b


def skill(p, b, y, mask):
    m = mask & np.isfinite(p)
    if m.sum() == 0:
        return None
    bb = np.mean((b[m] - y[m]) ** 2)
    return 1 - np.mean((p[m] - y[m]) ** 2) / bb if bb > 0 else None


def shifted(wins, x, s, daylist):
    """x of the window at (day + s days in the list, same hour and minute slot)."""
    key = {(w["day"], w["hour"], w["t"].minute // 15): i for i, w in enumerate(wins)}
    pos = {d: k for k, d in enumerate(daylist)}
    xs = np.full_like(x, np.nan)
    for i, w in enumerate(wins):
        j = key.get((daylist[(pos[w["day"]] + s) % len(daylist)], w["hour"], w["t"].minute // 15))
        if j is not None:
            xs[i] = x[j]
    return xs


RHO = {"T1": 0.67, "T2": 0.92}


def ar_noise(days, rho, rng):
    """N(0, 1) noise, AR(1) with `rho` along consecutive windows of the same day, independent across days."""
    e = rng.standard_normal(len(days))
    out_ = np.empty(len(days))
    for i in range(len(days)):
        if i and days[i] == days[i - 1]:
            out_[i] = rho * out_[i - 1] + math.sqrt(1 - rho * rho) * e[i]
        else:
            out_[i] = e[i]
    return out_


def plant(y, d, rng, days=None, rho=0.0):
    noise = rng.standard_normal(len(y)) if days is None else ar_noise(days, rho, rng)
    return d * (y - y.mean()) + noise


def calibrate(base, target, rng):
    """d giving the planted signal a true Brier skill of `target` (a large sample, the logistic on its rank)."""
    yy = (rng.random(200000) < base).astype(float)
    lo, hi = 0.0, 3.0
    for _ in range(30):
        mid = (lo + hi) / 2
        s = plant(yy, mid, rng)
        r = rank_tf(s, s)[:, None]
        m = LogisticRegression(C=1.0).fit(r, yy)
        sk = 1 - np.mean((m.predict_proba(r)[:, 1] - yy) ** 2) / np.mean((yy.mean() - yy) ** 2)
        lo, hi = (mid, hi) if sk < target else (lo, mid)
    return (lo + hi) / 2


def power_on_hand(label, wins, y, periods, start, d, nsim, rng, rho):
    days = np.array([w["day"] for w in wins])
    stop = periods[-1][2]
    daylist = sorted({w["day"] for w in wins})          # every day, training included, as in Track C
    passes = pass_skill = 0
    cells_all = []
    for _ in range(nsim):
        x = plant(y, d, rng, days, rho)
        p, b = walk(wins, x, y, start, stop)
        cells = [skill(p, b, y, (days >= a) & (days < e)) for _, a, e in periods]
        ok2 = sum(1 for c in cells if c is not None and c >= 0.02) >= 2
        pooled = skill(p, b, y, (days >= start) & (days < stop))
        cells_all.append(cells + [pooled])
        if not ok2:
            continue
        pass_skill += 1
        null = []
        for k in rng.choice(np.arange(1, len(daylist)), size=min(50, len(daylist) - 1), replace=False):
            ps, bs = walk(wins, shifted(wins, x, int(k), daylist), y, start, stop)
            null.append(skill(ps, bs, y, (days >= start) & (days < stop)) or -1)
        if np.mean(np.array(null) >= pooled) < 0.05:
            passes += 1
    A = np.array([[np.nan if v is None else v for v in c] for c in cells_all], float)
    return passes / nsim, pass_skill / nsim, np.nanmedian(A, axis=0)


def power_forward(wins, y, d, ndays, nsim, rng, rho, until=date(2026, 12, 11)):
    """The model fitted on every window before `until`; N forward days drawn whole from the windows on hand."""
    days = np.array([w["day"] for w in wins])
    by_day = defaultdict(list)
    for i, dd in enumerate(days):
        by_day[dd].append(i)
    dl = sorted(by_day)
    res = []
    for _ in range(nsim):
        x = plant(y, d, rng, days, rho)
        tr = np.where(days < until)[0]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = LogisticRegression(C=1.0).fit(rank_tf(x[tr], x[tr])[:, None], y[tr])
        base = y[tr].mean()
        pick = [dl[k] for k in rng.integers(0, len(dl), ndays)]
        # fresh noise for the forward days: a new draw of the same process, not the training windows' signals
        idx = np.array([i for dd in pick for i in by_day[dd]])
        yf = y[idx]
        xf = d * (yf - y.mean()) + ar_noise(days[idx], rho, rng)
        pf = m.predict_proba(rank_tf(x[tr], xf)[:, None])[:, 1]
        bb = np.mean((base - yf) ** 2)
        sk = 1 - np.mean((pf - yf) ** 2) / bb
        # luck: the forward signals shifted by whole drawn days
        sizes = [len(by_day[dd]) for dd in pick]
        starts = np.cumsum([0] + sizes[:-1])
        null = []
        for _k in range(100):
            sh = rng.integers(1, ndays)
            order = [(j + sh) % ndays for j in range(ndays)]
            xs = np.full(len(idx), np.nan)
            for j, o in enumerate(order):
                n_ = min(sizes[j], sizes[o])
                xs[starts[j]:starts[j] + n_] = xf[starts[o]:starts[o] + n_]
            okk = np.isfinite(xs)
            ps = m.predict_proba(rank_tf(x[tr], xs[okk])[:, None])[:, 1]
            null.append(1 - np.mean((ps - yf[okk]) ** 2) / np.mean((base - yf[okk]) ** 2))
        res.append((sk, sk >= 0.02 and np.mean(np.array(null) >= sk) < 0.05))
    return np.mean([r[1] for r in res]), np.median([r[0] for r in res])


def main():
    nsim = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    os.makedirs(OUT, exist_ok=True)
    rng = np.random.default_rng(11)
    for maker in (t1, t2):
        label, wins, y, periods, start = maker()
        rho = RHO[label[:2]]
        days = sorted({w["day"] for w in wins})
        out(f"\n{label}: {len(wins)} windows on {len(days)} days, {days[0]} to {days[-1]}; up {y.mean():.1%}")
        for name, a, e in periods:
            n = sum(1 for w in wins if a <= w["day"] < e)
            out(f"   {name} {a} to {e - timedelta(days=1)}: {n} windows on {len({w['day'] for w in wins if a <= w['day'] < e})} days")
        for target in (0.02, 0.05, 0.10):
            d = calibrate(y.mean(), target, rng)
            pw, pw_skill, med = power_on_hand(label, wins, y, periods, start, d, nsim, rng, rho)
            out(f"   true skill {target:+.0%}: on hand, passes the rule {pw:.0%} (skill bar alone {pw_skill:.0%}); "
                f"median skill P1/P2/P3/pooled " + " / ".join(f"{v * 100:+.1f}%" for v in med))
            for nd in (30, 60, 90, 120):
                fp, fmed = power_forward(wins, y, d, nd, nsim, rng, rho)
                out(f"      forward {nd:3d} days: passes {fp:.0%} (median pooled skill {fmed * 100:+.1f}%)")
    with open(os.path.join(OUT, "power.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
