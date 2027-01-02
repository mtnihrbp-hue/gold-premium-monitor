"""RD_PREDICTION.md section 10, before its registration: the size and the power of the three planned tests. No candidate
input is read. The outcomes are 18K's own (3 rows ahead, production's fetch on true dates), to 2026-08-03; the signals
are synthetic or the calendar itself on outcomes shifted away from it.

- range: the harness of tests 1 and 2. B0 (E-12's: the calm volatility x the training days' standardised percentiles)
  against B0 with its volatility multiplied by exp(b v): one input v, one coefficient b >= 0 from a fixed grid, chosen with
  the percentiles on the training days by pinball loss. Planted: v = d (log|z| - mean) + AR(1) noise (rho 0.8), d set so
  that the true gain in pinball loss is 0, 2, 3.5 or 5%.
- calendar: the harness of test 3, a logistic on three 0/1 marks (Muharram and Safar; Esfand; the last days of a Jalali
  month). Planted: the outcomes moved by a random circular shift (so no real calendar effect is seen), then `delta` points
  taken from Muharram-Safar and added to Esfand and to month ends.
Pass = E-12's rule: +2% in 2 of 3 periods, and luck under 5% over circular shifts of the input (50 here, 500 in the test).

    python research/rd_gp_power.py range <gain %> <nsim> | calendar <delta points> <nsim>   (one line to stdout)
"""
import json
import math
import os
import sys
import warnings
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
H, QS, LAST = 3, np.array([0.10, 0.50, 0.90]), "2026-08-03"
PERIODS = (("P1", "2018-01-01", "2020-12-31"), ("P2", "2021-01-01", "2023-12-31"), ("P3", "2024-01-01", LAST))
GRID = np.arange(0, 0.85, 0.1)
MIN_SHIFT = 60


def load():
    """dates, log move over 3 rows, calm sigma x root 3, for every base whose outcome closes by LAST."""
    d = os.path.join(HERE, "data", "rd_dm", "e8_prod")
    rows = [r for r in json.load(open(os.path.join(d, "panel.json"), encoding="utf-8"))["rows"]
            if r.get("g18") and r["date"] <= LAST]
    calm = json.load(open(os.path.join(d, "calm_forecasts_b.json"), encoding="utf-8"))
    keep = [i for i in range(len(rows) - H) if (calm.get(rows[i]["date"]) or {}).get("X") is not None]
    y = np.array([math.log(rows[i + H]["g18"] / rows[i]["g18"]) for i in keep])
    s = np.array([math.exp(calm[rows[i]["date"]]["X"]) * math.sqrt(H) for i in keep])
    return [rows[i]["date"] for i in keep], y, s


def splits(dates):
    res, yrs = [], np.array([int(d[:4]) for d in dates])
    for yr in range(2018, 2027):
        te = np.where(yrs == yr)[0]
        if len(te):
            res.append((np.arange(0, te[0] - H), te))
    return res


def pin(y, q):
    """Mean pinball loss per day over the three percentiles. q: (n, 3)."""
    e = y[:, None] - q
    return np.maximum(QS * e, (QS - 1) * e).mean(axis=1)


def range_losses(y, s, v, sp, cover=False):
    """Daily out-of-sample losses of B0 and of the scaled band, and the b chosen each year."""
    l0, l1, bs, inside = np.full(len(y), np.nan), np.full(len(y), np.nan), [], np.full(len(y), np.nan)
    for tr, te in sp:
        mu, sd = np.nanmean(v[tr]), np.nanstd(v[tr]) or 1.0
        x = np.clip(np.nan_to_num((v - mu) / sd, nan=0.0), -3, 3)          # a missing input gives B0's own width
        best = None
        for b in GRID:
            m = s[tr] * np.exp(b * x[tr])
            q = np.quantile(y[tr] / m, QS)
            loss = pin(y[tr], q * m[:, None]).mean()
            if best is None or loss < best[0] - 1e-15:
                best = (loss, b, q)
            if b == 0:
                l0[te] = pin(y[te], q * s[te][:, None])
        m = s[te] * np.exp(best[1] * x[te])
        Q = best[2] * m[:, None]
        l1[te] = pin(y[te], Q)
        inside[te] = (y[te] >= Q[:, 0]) & (y[te] <= Q[:, 2])
        bs.append(best[1])
    return (l0, l1, bs, inside) if cover else (l0, l1, bs)


def gains(l0, l1, dates):
    d = np.array(dates)
    return [1 - l1[(d >= a) & (d <= b)].mean() / l0[(d >= a) & (d <= b)].mean() for _, a, b in PERIODS]


def pooled(l0, l1):
    ok = np.isfinite(l0)
    return 1 - l1[ok].mean() / l0[ok].mean()


def ar(n, rho, rng):
    e, o = rng.standard_normal(n), np.empty(n)
    o[0] = e[0]
    for i in range(1, n):
        o[i] = rho * o[i - 1] + math.sqrt(1 - rho * rho) * e[i]
    return o


def true_gain(z, d, rng):
    zz = rng.choice(z, 60000)
    u = np.log(np.abs(zz) + 1e-3)
    x = d * (u - u.mean()) + rng.standard_normal(len(u))
    x = np.clip((x - x.mean()) / x.std(), -3, 3)
    base = pin(zz, np.tile(np.quantile(zz, QS), (len(zz), 1))).mean()
    best = min(pin(zz, np.quantile(zz / np.exp(b * x), QS) * np.exp(b * x)[:, None]).mean() for b in GRID)
    return 1 - best / base


def run_range(gain, nsim):
    dates, y, s = load()
    sp, z, rng = splits(dates), y / s, np.random.default_rng(int(gain * 10) + 7)
    d = 0.0
    if gain:
        lo, hi = 0.0, 3.0
        for _ in range(14):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if true_gain(z, mid, np.random.default_rng(1)) < gain / 100 else (lo, mid)
        d = (lo + hi) / 2
    u, n, rule, bar, seen = np.log(np.abs(z) + 1e-3), len(y), 0, 0, []
    for _ in range(nsim):
        v = d * (u - u.mean()) + ar(n, 0.8, rng)
        l0, l1, _ = range_losses(y, s, v, sp)
        seen.append(pooled(l0, l1))
        if sum(g >= 0.02 for g in gains(l0, l1, dates)) >= 2:
            bar += 1
            null = [pooled(*range_losses(y, s, np.roll(v, int(k)), sp)[:2])
                    for k in rng.integers(MIN_SHIFT, n - MIN_SHIFT, 50)]
            rule += np.mean(np.array(null) >= seen[-1]) < 0.05
    print(f"range: true gain {gain:.1f}% | passes the rule {rule / nsim:.0%}, the +2% bar alone {bar / nsim:.0%} "
          f"({nsim} simulations); median pooled gain seen {100 * np.median(seen):+.1f}%; bases {n}, {dates[0]} to {dates[-1]}")


# ------------------------------------------------------------------ the calendar
def jalali(d):
    """Jalali (year, month, day), the 33-year arithmetic calendar (exact for 2010-2030)."""
    gy, days = d.year, (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if d.month > 2 else gy
    n = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + d.day + days[d.month - 1]
    jy = -1595 + 33 * (n // 12053)
    n %= 12053
    jy += 4 * (n // 1461)
    n %= 1461
    if n > 365:
        jy += (n - 1) // 365
        n = (n - 1) % 365
    return (jy, 1 + n // 31, 1 + n % 31) if n < 186 else (jy, 7 + (n - 186) // 30, 1 + (n - 186) % 30)


def hijri_month(d):
    """The lunar month, arithmetic (civil) calendar: within a day or two of Iran's sighted one."""
    jd = d.toordinal() + 1721425
    k = jd - 1948440 + 10632
    n = (k - 1) // 10631
    k = k - 10631 * n + 354
    j = ((10985 - k) // 5316) * ((50 * k) // 17719) + (k // 5670) * ((43 * k) // 15238)
    k = k - ((30 - j) // 15) * ((17719 * j) // 50) - (j // 16) * ((15238 * j) // 43) + 29
    return (24 * k) // 709


def marks(dates):
    X = []
    for t in dates:
        d = date.fromisoformat(t)
        _, jm, jd = jalali(d)
        X.append([hijri_month(d) in (1, 2), jm == 12, jd >= 26])
    return np.array(X, float)


def cal_skill(X, up, sp, dates):
    from sklearn.linear_model import LogisticRegression
    p, b = np.full(len(up), np.nan), np.full(len(up), np.nan)
    for tr, te in sp:
        b[te] = up[tr].mean()
        p[te] = LogisticRegression(C=1.0).fit(X[tr], up[tr]).predict_proba(X[te])[:, 1]
    return (b - up) ** 2, (p - up) ** 2


def run_calendar(delta, nsim):
    warnings.filterwarnings("ignore")
    dates, y, _ = load()
    sp, X, rng = splits(dates), marks(dates), np.random.default_rng(int(delta) + 11)
    n, rule, bar, seen = len(y), 0, 0, []
    for _ in range(nsim):
        up = np.roll((y > 0).astype(float), int(rng.integers(MIN_SHIFT, n - MIN_SHIFT)))
        base = up.mean()
        down, upw = X[:, 0] == 1, (X[:, 0] == 0) & ((X[:, 1] == 1) | (X[:, 2] == 1))
        up[down & (up == 1) & (rng.random(n) < delta / 100 / base)] = 0
        up[upw & (up == 0) & (rng.random(n) < delta / 100 / (1 - base))] = 1
        l0, l1 = cal_skill(X, up, sp, dates)
        seen.append(pooled(l0, l1))
        if sum(g >= 0.02 for g in gains(l0, l1, dates)) >= 2:
            bar += 1
            null = [pooled(*cal_skill(np.roll(X, int(k), axis=0), up, sp, dates)) for k in rng.integers(MIN_SHIFT, n - MIN_SHIFT, 50)]
            rule += np.mean(np.array(null) >= seen[-1]) < 0.05
    print(f"calendar: planted {delta:.0f} points | passes the rule {rule / nsim:.0%}, the +2% bar alone {bar / nsim:.0%} "
          f"({nsim} simulations); median pooled skill seen {100 * np.median(seen):+.1f}%; share of days marked "
          + " / ".join(f"{v:.0%}" for v in X.mean(axis=0)))


if __name__ == "__main__":
    (run_range if sys.argv[1] == "range" else run_calendar)(float(sys.argv[2]), int(sys.argv[3]))
