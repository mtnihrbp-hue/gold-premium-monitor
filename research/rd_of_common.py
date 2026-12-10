"""RD_ORDERFLOW's shared parts: 18K, the calm volatility, the record's outcomes, the fund weeks, the walk-forward
logistic scorer (RD_ORDERFLOW.md section 2). Imported by the rd_of_* studies; prints nothing on import."""
import bisect
import json
import math
import os
import sys
import warnings
from datetime import date, timedelta

import numpy as np
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OF = os.path.join(DATA, "rd_of")
PERIODS = (("P1", date(2018, 1, 1), date(2020, 12, 31)), ("P2", date(2021, 1, 1), date(2023, 12, 31)),
           ("P3", date(2024, 1, 1), date(2026, 12, 31)))
FLOOR = -1.11
TEST_YEARS = range(2018, 2027)


def load_json(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


# RD_TGJU_DATES: tgju's rows on their true dates, fillers dropped (research/rd_dm_tgju_dates.py, RD_DATA_MAP.md).
#   corrected  tgju_more.json's fetch (the first corrected runs, 6.6-6.7)
#   prod       production's own fetch of 18K and the dollar, research's one series from 2026-12-11 (rd_dm_prod_series.py)
#   prod18     production's 18K with tgju_more's dollar (to attribute a move)
# RD_TGJU_UNTIL=YYYY-MM-DD cuts the 18K series there, so two bases compare on one span.
MODE = os.environ.get("RD_TGJU_DATES", "")
CORRECTED = MODE in ("corrected", "prod", "prod18")
TGJU_FILE = {"corrected": "tgju_more_corrected.json", "prod": "tgju_prod_corrected.json",
             "prod18": "tgju_prod18_corrected.json"}.get(MODE)
PANEL_FILE = {"corrected": "panel_corrected.json", "prod": "panel_prod.json", "prod18": "panel_prod18.json"}.get(MODE)
UNTIL = os.environ.get("RD_TGJU_UNTIL")
LABEL = {}     # true date -> tgju's own label, for series keyed by the label (the calm forecasts)


def g18():
    """tgju's geram18 rows: dates, open, high, low, close (numpy), the panel's rows on the same dates."""
    if CORRECTED:
        rows = load_json(os.path.join("rd_dm", TGJU_FILE))["geram18"]
        LABEL.update({date.fromisoformat(r["date"]): r["date_tgju"] for r in rows})
    else:
        rows = load_json("tgju_more.json")["geram18"]
    rows = sorted((r for r in rows if r.get("close") and (not UNTIL or r["date"] <= UNTIL)), key=lambda r: r["date"])
    d = [date.fromisoformat(r["date"]) for r in rows]
    c = np.array([float(r["close"]) for r in rows])
    h = np.array([max(float(r.get("high") or r["close"]), float(r["close"])) for r in rows])
    lo = np.array([min(float(r.get("low") or r["close"]), float(r["close"])) for r in rows])
    o = np.array([float(r.get("open") or r["close"]) for r in rows])
    return d, o, h, lo, c


def calm_sigma(dates):
    calm = load_json("calm_forecasts_b.json")
    out = np.full(len(dates), np.nan)
    for i, x in enumerate(dates):
        key = LABEL.get(x, x.isoformat()) if CORRECTED else x.isoformat()
        v = (calm.get(key) or {}).get("X")
        if v is not None:
            out[i] = math.exp(v)
    return out


def three_day(c, sig, h=3):
    """(higher, above the floor, log move) at t over h rows, NaN where the outcome or sigma is missing."""
    n = len(c)
    higher, above, move = (np.full(n, np.nan) for _ in range(3))
    for i in range(n - h):
        m = math.log(c[i + h] / c[i])
        move[i] = m
        higher[i] = float(m > 0)
        if np.isfinite(sig[i]):
            above[i] = float(m > FLOOR * sig[i] * math.sqrt(h))
    return higher, above, move


def week_outcome(dates, c, sig, day):
    """From `day`'s close over the next 7 calendar days (rd_fund_line_third_session.outcome): lower, the low edge,
    higher; None when incomplete."""
    k = bisect.bisect_right(dates, day) - 1
    if k < 0 or day + timedelta(days=7) > dates[-1] or not np.isfinite(sig[k]):
        return None
    c0 = c[k]
    nxt = [c[j] for j in range(k + 1, len(dates)) if dates[j] <= day + timedelta(days=7)]
    if not nxt:
        return None
    s = sig[k] * math.sqrt(3)
    return {"lower": float(nxt[-1] < c0), "drop": float(min(math.log(v / c0) for v in nxt) <= FLOOR * s),
            "higher": float(nxt[-1] > c0), "move": math.log(nxt[-1] / c0), "end": day + timedelta(days=7)}


def fund_weeks():
    """The record's fund weeks: {"week", "sessions", "power", "zone" (closed), "zone3" (first three sessions)},
    from the seed (src/seed/gold_fund_daily.json, to 2026-10-17); production's later days are not needed, since the
    outcomes end on 2026-10-29."""
    seed = json.load(open(os.path.join(HERE, "..", "src", "seed", "gold_fund_daily.json"), encoding="utf-8"))
    flows = {date.fromisoformat(k): v[:4] for k, v in seed["days"].items()}   # as rd_fund_week_classes: every seed day
    week = lambda d: d - timedelta(days=(d.weekday() - 5) % 7)
    weeks = {}
    for d in sorted(flows):
        weeks.setdefault(week(d), []).append(d)

    def power(days):
        bv, bc, sv, sc = (sum(flows[d][k] for d in days) for k in range(4))
        return (bv / bc) / (sv / sc) if bv and bc and sv and sc else None

    full = [w for w in sorted(weeks) if len(weeks[w]) >= 3 and power(weeks[w])]
    zone = lambda r: None if r is None else 0 if r < 40 else 1 if r < 80 else 2     # SELLERS, BUYERS, CROWDED

    def rank(hist, v):
        h = [x for x in hist if x is not None]
        return 100 * sum(1 for x in h if x < v) / len(h) if len(h) >= 26 and v is not None else None

    out = []
    for i, w in enumerate(full):
        days = weeks[w]
        hist = [power(weeks[x]) for x in full[max(0, i - 52):i]]
        p, p3 = power(days), power(days[:3]) if len(days) >= 4 else None
        out.append({"week": w, "sessions": days, "power": p, "zone": zone(rank(hist, p)),
                    "zone3": zone(rank(hist, p3)) if p3 else None})
    return out


def rank_trailing(values, window, min_n):
    """Each value's percentile (0-100) among the `window` values before it (at least `min_n` finite)."""
    v = np.asarray(values, dtype=float)
    out = np.full(len(v), np.nan)
    for i in range(len(v)):
        if not np.isfinite(v[i]):
            continue
        past = v[max(0, i - window):i]
        past = past[np.isfinite(past)]
        if len(past) >= min_n:
            out[i] = 100.0 * np.mean(past < v[i])
    return out


def walk(dates, ends, X, y, min_train=100, C=1.0, years=TEST_YEARS):
    """Walk-forward by year. dates[i] the item's day, ends[i] the day its outcome closed, X[i] a feature vector (a
    missing feature is NaN, filled with 0 after standardising; a row of all NaN gets no forecast), y[i] 0/1 or NaN.
    Returns (p_model, p_base): dicts item -> probability. The base is the training rate (M0)."""
    X = np.asarray(X, dtype=float)
    if X.ndim == 1:
        X = X[:, None]
    y = np.asarray(y, dtype=float)
    pm, p0 = {}, {}
    for yr in years:
        start, stop = date(yr, 1, 1), date(yr + 1, 1, 1)
        tr = [i for i in range(len(dates)) if ends[i] is not None and ends[i] < start and np.isfinite(y[i])
              and np.isfinite(X[i]).any()]
        te = [i for i in range(len(dates)) if start <= dates[i] < stop and np.isfinite(y[i]) and np.isfinite(X[i]).any()]
        if len(tr) < min_train or not te:
            continue
        A = X[tr]
        mu, sd = np.nanmean(A, axis=0), np.nanstd(A, axis=0)
        mu = np.where(np.isfinite(mu), mu, 0.0)
        sd = np.where((sd > 0) & np.isfinite(sd), sd, 1.0)
        Z = np.nan_to_num((A - mu) / sd)
        yt = y[tr]
        base = float(yt.mean())
        for i in te:
            p0[i] = base
        if yt.min() == yt.max():
            for i in te:
                pm[i] = base
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            clf = LogisticRegression(C=C, max_iter=2000).fit(Z, yt)
        P = clf.predict_proba(np.nan_to_num((X[te] - mu) / sd))[:, 1]
        for i, p in zip(te, P):
            pm[i] = float(p)
    return pm, p0


def skill_by_period(dates, y, pm, pref):
    """[(period, n, Brier model, Brier reference, skill)] on the items both forecast."""
    y = np.asarray(y, dtype=float)
    out = []
    for name, a, b in PERIODS:
        common = [i for i in pm if i in pref and a <= dates[i] <= b and np.isfinite(y[i])]
        if not common:
            out.append((name, 0, np.nan, np.nan, np.nan))
            continue
        bm = np.mean([(pm[i] - y[i]) ** 2 for i in common])
        br = np.mean([(pref[i] - y[i]) ** 2 for i in common])
        out.append((name, len(common), bm, br, 1 - bm / br if br > 0 else np.nan))
    return out


def verdict(cells, bar=0.02, thin=150):
    ok = sum(1 for _, n, _, _, s in cells if np.isfinite(s) and s >= bar)
    tag = "PASS" if ok >= 2 else "describes only"
    thin_p = [p for p, n, *_ in cells if n < thin]
    return tag + (f" (thin: {', '.join(thin_p)})" if thin_p else "")


def fmt_cells(cells):
    return "  ".join(f"{p} {s * 100:+6.1f}% (n {n})" if np.isfinite(s) else f"{p}    -   (n {n})" for p, n, _, _, s in cells)


def reliability(pm, y, edges=None, deciles=True):
    """Stated against seen: deciles of the stated chance (or the given band edges)."""
    keys = sorted(pm)
    p = np.array([pm[i] for i in keys])
    t = np.array([y[i] for i in keys], dtype=float)
    ok = np.isfinite(t)
    p, t = p[ok], t[ok]
    if deciles:
        qs = np.quantile(p, np.linspace(0, 1, 11))
        idx = np.clip(np.searchsorted(qs, p, side="right") - 1, 0, 9)
        groups = [(f"d{k + 1}", idx == k) for k in range(10)]
    else:
        groups = [(f"{a * 100:.0f}-{b * 100:.0f}%", (p >= a) & (p < b)) for a, b in zip(edges[:-1], edges[1:])]
    return [(name, int(m.sum()), float(p[m].mean()) if m.any() else np.nan, float(t[m].mean()) if m.any() else np.nan)
            for name, m in groups]


def partial_corr(s, y, controls, shifts=1000, seed=17, min_n=120):
    """Rank correlation of s with y after the controls (rank-regressed out), and its luck from circular shifts."""
    from scipy.stats import rankdata
    s, y = np.asarray(s, float), np.asarray(y, float)
    ok = np.isfinite(s) & np.isfinite(y)
    for x in controls:
        ok &= np.isfinite(np.asarray(x, float))
    m = int(ok.sum())
    if m < min_n:
        return np.nan, np.nan, m
    Xc = np.column_stack([np.ones(m)] + [rankdata(np.asarray(x, float)[ok]) / m for x in controls])
    res = lambda v: v - Xc @ np.linalg.lstsq(Xc, v, rcond=None)[0]
    a, b = res(rankdata(s[ok]) / m), res(rankdata(y[ok]) / m)
    if a.std() == 0 or b.std() == 0:
        return np.nan, np.nan, m                       # a constant measure (no big prints in 2017-18, say)
    v = float(np.corrcoef(a, b)[0, 1])
    rng = np.random.default_rng(seed)
    null = np.array([np.corrcoef(np.roll(a, rng.integers(30, m - 30)), b)[0, 1] for _ in range(shifts)])
    return v, float(np.mean(np.abs(null) >= abs(v))), m


def out(*a):
    print(*a, flush=True)


sys.stdout.reconfigure(encoding="utf-8")
