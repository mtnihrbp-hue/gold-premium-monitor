"""S1, S2 and S3 of RD_PREDICTION.md section 10, run once each as registered (10.3-10.6) with the choices of 10.11.
The harness is rd_gp_power.py's, unchanged: B0, the scaled band, the splits, the periods, the calendar marks.

    python research/rd_gp_tests.py inputs     builds the inputs; reads no outcome   -> data/rd_gp/inputs.json
    python research/rd_gp_tests.py s1|s2|s3   the test                              -> data/rd_gp/<test>.txt
"""
import bisect
import glob
import gzip
import json
import math
import os
import re
import statistics as st
import sys
import warnings
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_gp_power as P  # noqa: E402

D, GP = os.path.join(HERE, "data"), os.path.join(HERE, "data", "rd_gp")
CHANNELS = ("khabarfouri", "betasahm1", "bourse24ir", "bidarbourse")
SHIFTS, DAY = 500, 86400
LINES = []


def out(s=""):
    print(s, flush=True)
    LINES.append(s)


def cut_ts(d):
    """17:00 on Tehran's own clock, as a UTC stamp: summer time (+4:30) from 1 Farvardin to 30 Shahrivar, to 2022."""
    jy, jm, jd = P.jalali(d)
    summer = d.year <= 2022 and ((jm == 1 and jd >= 2) or 2 <= jm <= 6)
    return int(datetime(d.year, d.month, d.day, 17, tzinfo=timezone.utc).timestamp()) - (16200 if summer else 12600)


def realised(ts, px, a, b, gap, need):
    """Sum of squared log moves between consecutive prices stamped in (a, b], no more than `gap` seconds apart."""
    i, j = bisect.bisect_right(ts, a), bisect.bisect_right(ts, b)
    m = [math.log(px[k] / px[k - 1]) for k in range(i + 1, j) if ts[k] - ts[k - 1] <= gap]
    return sum(x * x for x in m) if j - i >= need and m and any(m) else None


def log_ratio(days, rv, d, age=4):
    """1/2 ln(RV1/RV60) + 1/2 ln(RV5/RV60) over the last valid days up to d; None if the last is over `age` days old."""
    k = bisect.bisect_right(days, d)
    if k < 30 or (d - days[k - 1]).days > age:
        return None
    m60 = float(np.mean(rv[max(0, k - 60):k]))
    one, five = max(rv[k - 1], 0.05 * m60), float(np.mean(rv[k - 5:k]))
    return 0.5 * math.log(one / m60) + 0.5 * math.log(five / m60)


def build():
    last = date.fromisoformat(P.LAST)
    allday = [date(2016, 6, 1) + timedelta(days=k) for k in range((last - date(2016, 6, 1)).days + 1)]
    src = {}
    # world gold: 15-minute bars [start minute UTC, o, h, l, c, n], stamped here at their end
    ts, px = [], []
    for d, bars in sorted(json.load(open(os.path.join(D, "rd_of", "xau_15m_hd.json"), encoding="utf-8")).items()):
        if "2016-05" <= d <= P.LAST:
            t0 = int(datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp())
            for b in bars:
                ts.append(t0 + 60 * b[0] + 900)
                px.append(b[4])
    src["gold"] = {d: v for d in allday if (v := realised(ts, px, cut_ts(d) - DAY, cut_ts(d), 7200, 60)) is not None}
    # Tether: hourly bars [start, o, h, l, c, volume] that traded, stamped at their end; the median exchange
    per = []
    for ex in ("wallex", "ramzinex", "tabdeal"):
        raw = json.load(open(os.path.join(D, "rd_dm", f"tether_{ex}_60.json"), encoding="utf-8"))
        bars = sorted((int(b[0]) // 60 * 60 + 3600, float(b[4])) for b in (raw["bars"] if "bars" in raw else raw.values())
                      if float(b[5] or 0) > 0 and float(b[4]) > 0)
        per.append(([t for t, _ in bars], [p for _, p in bars]))
    src["tether"] = {}
    for d in allday:
        if d >= date(2021, 4, 1):
            v = [x for t, p in per if (x := realised(t, p, cut_ts(d) - DAY, cut_ts(d), 10800, 18)) is not None]
            if v:
                src["tether"][d] = st.median(v)
    # the funds: the last price of each 5 minutes of the session before 17:00; mean squared move; the mean of the two
    fund = defaultdict(list)
    for f in glob.glob(os.path.join(D, "rd_of", "quote_*.json")):
        for k, v in json.load(open(f, encoding="utf-8"))["days"].items():
            d = date(int(k[:4]), int(k[4:6]), int(k[6:]))
            if d > last:
                continue
            five = {}
            for m in v["minutes"]:
                if m[0] < 1700:
                    five[(m[0] // 100 * 60 + m[0] % 100) // 5] = m[1]
            p = [five[x] for x in sorted(five)]
            mv = [math.log(b / a) ** 2 for a, b in zip(p, p[1:])]
            if len(mv) >= 6 and any(mv):
                fund[d].append(sum(mv) / len(mv))
    src["funds"] = {d: float(np.mean(v)) for d, v in fund.items()}
    # the posts: text posts by channel and day (24 hours to the cut)
    edges = [cut_ts(d) for d in allday]
    posts = {}
    for ch in CHANNELS:
        seen, c = set(), Counter()
        for f in glob.glob(os.path.join(D, "rd_dm", "telegram", ch, "part_*.jsonl.gz")) + glob.glob(os.path.join(D, "telegram", f"{ch}.jsonl.gz")):
            for line in gzip.open(f, "rt", encoding="utf-8"):
                i, a = re.search(r'"id": "?(\d+)', line), re.search(r'"at": "([\d-]{10}T[\d:]{8})', line)
                if i.group(1) in seen:
                    continue
                seen.add(i.group(1))
                t = int(datetime.fromisoformat(a.group(1)).replace(tzinfo=timezone.utc).timestamp())
                k = bisect.bisect_left(edges, t)                      # the first cut at or after the post
                if k < len(edges) and t > edges[k] - DAY:
                    c[allday[k]] += 1
        posts[ch] = c
    dates = P.load()[0]
    rows = []
    for s in dates:
        d = date.fromisoformat(s)
        r = {"date": s}
        for tag, day in (("", d), ("_old", d - timedelta(days=1))):
            parts = {}
            for name, rv in src.items():
                ks = src_days.setdefault(name, sorted(rv))
                vs = src_vals.setdefault(name, [rv[k] for k in ks])
                x = log_ratio(ks, vs, day)
                if x is not None:
                    parts[name] = x
            r["s1" + tag] = float(np.mean(list(parts.values()))) if parts else None
            if not tag:
                r["sources"] = sorted(parts)
        use = []
        for ch in CHANNELS:
            med = st.median(posts[ch][d - timedelta(days=k)] for k in range(1, 29))
            if med >= 10:
                use.append((posts[ch][d], med))
        r["silent"] = sum(c == 0 for c, _ in use)
        r["channels"] = len(use)
        r["s2"] = float(np.mean([math.log((c + 1) / (m + 1)) for c, m in use])) if use and any(c for c, _ in use) else None
        rows.append(r)
    with open(os.path.join(GP, "inputs.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    out("the inputs, no outcome read: days a year with each source, and the input's spread")
    for yr in range(2016, 2027):
        g = [r for r in rows if r["date"][:4] == str(yr)]
        c = Counter(s for r in g for s in r["sources"])
        q = lambda k: "/".join(f"{x:+.2f}" for x in np.quantile([r[k] for r in g if r[k] is not None] or [0], (.1, .5, .9)))
        out(f"  {yr}: {len(g)} bases | gold {c['gold']}, tether {c['tether']}, funds {c['funds']} | s1 {q('s1')} | channels "
            f"{dict(sorted(Counter(r['channels'] for r in g).items()))}, bases with a silent channel {sum(r['silent'] > 0 for r in g)},"
            f" s2 missing {sum(r['s2'] is None for r in g)} | s2 {q('s2')}")


src_days, src_vals = {}, {}


def luck(f, obs, n):
    ks = np.random.default_rng(1).choice(np.arange(P.MIN_SHIFT, n - P.MIN_SHIFT + 1), SHIFTS, replace=False)
    return float(np.mean(np.array([f(int(k)) for k in ks]) >= obs))


def run_range(name):
    dates, y, s = P.load()
    rows = json.load(open(os.path.join(GP, "inputs.json"), encoding="utf-8"))
    assert [r["date"] for r in rows] == dates
    col = lambda k: np.array([np.nan if r[k] is None else r[k] for r in rows], float)
    v, sp, dd = col(name), P.splits(dates), np.array(dates)
    l0, l1, bs, inside = P.range_losses(y, s, v, sp, cover=True)
    g, pool = P.gains(l0, l1, dates), P.pooled(l0, l1)
    lk = luck(lambda k: P.pooled(*P.range_losses(y, s, np.roll(v, k), sp)[:2]), pool, len(y))
    # both bands' edges, for the widths
    Q0, Q1 = np.full((len(y), 3), np.nan), np.full((len(y), 3), np.nan)
    for (tr, te), b in zip(sp, bs):
        mu, sd = np.nanmean(v[tr]), np.nanstd(v[tr]) or 1.0
        x = np.clip(np.nan_to_num((v - mu) / sd, nan=0.0), -3, 3)
        for Q, c in ((Q0, 0.0), (Q1, b)):
            m = s * np.exp(c * x)
            Q[te] = np.quantile(y[tr] / m[tr], P.QS) * m[te][:, None]
    assert np.allclose(np.nanmean(P.pin(y[np.isfinite(l1)], Q1[np.isfinite(l1)])), np.nanmean(l1))
    in0 = ((y >= Q0[:, 0]) & (y <= Q0[:, 2])).astype(float)
    w0, w1 = (100 * (np.exp(Q[:, 2]) - np.exp(Q[:, 0])) for Q in (Q0, Q1))
    masks = [(p, (dd >= a) & (dd <= b)) for p, a, b in P.PERIODS]
    cov = [inside[m].mean() for _, m in masks]
    out(f"{name.upper()}: bases {len(y)}, scored {int(np.isfinite(l0).sum())}, {dates[0]} to {dates[-1]}")
    for (p, m), a, c in zip(masks, g, cov):
        out(f"  {p}: {int(m.sum())} days, loss {1000 * l1[m].mean():.3f} against B0's {1000 * l0[m].mean():.3f}, gain {100 * a:+.2f}%; "
            f"inside {100 * c:.1f}% (B0 {100 * in0[m].mean():.1f}%); mean width {w1[m].mean():.2f}% (B0 {w0[m].mean():.2f}%)")
    ok = [sum(a >= 0.02 for a in g) >= 2, lk < 0.05, all(0.75 <= c <= 0.85 for c in cov)]
    out(f"  pooled gain {100 * pool:+.2f}%, luck {lk:.1%} over {SHIFTS} shifts; b by year 2018-2026 " + " ".join(f"{b:.1f}" for b in bs))
    out(f"  MARKS: +2% in 2 of 3 {ok[0]}; luck under 5% {ok[1]}; 75-85% inside in each period {ok[2]} -> {'PASSES' if all(ok) else 'FAILS'}")
    out("  reported, not deciding:")
    t = np.isfinite(l0) & np.isfinite(v)
    c1, c4 = np.quantile(v[t], (0.2, 0.8))
    labs = ("calm", "normal", "fast") if name == "s1" else ("quiet", "normal", "busy")
    for lab, m in zip(labs, (t & (v <= c1), t & (v > c1) & (v < c4), t & (v >= c4))):
        out(f"    {lab:6} days ({int(m.sum())}): median width {np.median(w1[m]):.2f}% against B0's {np.median(w0[m]):.2f}%; inside "
            f"{100 * inside[m].mean():.1f}% against {100 * in0[m].mean():.1f}%; 18K's median absolute move {100 * np.median(np.abs(y[m])):.2f}%")
    cuts = np.quantile(v[t], (.2, .4, .6, .8))
    f5 = np.digitize(v, cuts)
    out("    inside by fifth of the input, low to high: " + " ".join(f"{100 * inside[t & (f5 == k)].mean():.1f}" for k in range(5))
        + "; B0 " + " ".join(f"{100 * in0[t & (f5 == k)].mean():.1f}" for k in range(5)))
    if name == "s1":
        lo, l2, b2 = P.range_losses(y, s, col("s1_old"), sp)
        out(f"    every input a day older: pooled gain {100 * P.pooled(lo, l2):+.2f}%, by period "
            + " / ".join(f"{100 * a:+.2f}%" for a in P.gains(lo, l2, dates)))
        for p, m in masks:
            c = Counter("+".join(rows[i]["sources"]) or "none" for i in np.where(m)[0])
            tot = Counter(k for i in np.where(m)[0] for k in rows[i]["sources"])
            out(f"    {p} sources: gold {tot['gold']}, tether {tot['tether']}, funds {tot['funds']} of {int(m.sum())} days; " + ", ".join(
                f"{k} {n} (gain {100 * (1 - l1[w].mean() / l0[w].mean()):+.1f}%)" for k, n in c.most_common()
                if (w := np.array([i for i in np.where(m)[0] if ('+'.join(rows[i]['sources']) or 'none') == k])).size))
    else:
        sil = np.array([r["silent"] > 0 for r in rows])
        for p, m in masks:
            mis, one = m & np.isnan(v), m & sil
            rest = m & ~sil & np.isfinite(v)
            f = lambda q: (f"{int(q.sum())} days, 18K higher {100 * (y[q] > 0).mean():.0f}%, mean move {100 * y[q].mean():+.2f}%, median "
                           f"absolute {100 * np.median(np.abs(y[q])):.2f}%") if q.any() else "0 days"
            out(f"    {p}: missing (all silent, or no channel yet) {f(mis)}; one or more channels silent {f(one)}; the rest {f(rest)}")


def run_s3():
    from sklearn.linear_model import LogisticRegression
    warnings.filterwarnings("ignore")
    dates, y, _ = P.load()
    up, X, sp, dd = (y > 0).astype(float), P.marks(dates), P.splits(dates), np.array(dates)
    l0, l1 = P.cal_skill(X, up, sp, dates)
    g, pool = P.gains(l0, l1, dates), P.pooled(l0, l1)
    lk = luck(lambda k: P.pooled(*P.cal_skill(np.roll(X, k, axis=0), up, sp, dates)), pool, len(y))
    coef = LogisticRegression(C=1.0).fit(X, up).coef_[0]
    names, want = ("Muharram-Safar", "Esfand", "month's end"), (-1, 1, 1)
    out(f"S3: bases {len(y)}, scored {int(np.isfinite(l0).sum())}, {dates[0]} to {dates[-1]}")
    out("  Brier skill against the base rate: " + ", ".join(f"{p} {100 * a:+.2f}%" for (p, _, _), a in zip(P.PERIODS, g))
        + f"; pooled {100 * pool:+.2f}%, luck {lk:.1%} over {SHIFTS} shifts")
    signs = [c * w > 0 for c, w in zip(coef, want)]
    out("  the whole record's coefficients: " + ", ".join(f"{n} {c:+.3f} ({'as registered' if k else 'AGAINST'})" for n, c, k in zip(names, coef, signs)))
    ok = [sum(a >= 0.02 for a in g) >= 2, lk < 0.05, all(signs)]
    out(f"  MARKS: +2% in 2 of 3 {ok[0]}; luck under 5% {ok[1]}; the three signs {ok[2]} -> {'PASSES' if all(ok) else 'FAILS'}")
    out("  reported, not deciding: each mark alone (days, share higher, mean 3-day move; then the unmarked days)")
    yr = np.array([int(d[:4]) for d in dates])
    for k, n in enumerate(names):
        on, off = X[:, k] == 1, X.sum(axis=1) == 0
        out(f"  {n}: all {int(on.sum())} days, {100 * up[on].mean():.1f}% higher, {100 * y[on].mean():+.2f}%; unmarked {int(off.sum())} days, "
            f"{100 * up[off].mean():.1f}%, {100 * y[off].mean():+.2f}%; difference {100 * (y[on].mean() - y[off].mean()):+.2f} points")
        out("    " + "; ".join(f"{a}: {int(m.sum())}, {100 * up[m].mean():.0f}%, {100 * y[m].mean():+.2f}% (rest of the year {100 * up[r].mean():.0f}%, "
                               f"{100 * y[r].mean():+.2f}%)" for a in range(2015, 2027) if (m := on & (yr == a)).any() and (r := ~on & (yr == a)).any()))


if __name__ == "__main__":
    what = sys.argv[1]
    build() if what == "inputs" else run_s3() if what == "s3" else run_range(what)
    with open(os.path.join(GP, f"{what}.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")
