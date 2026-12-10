"""Track C: can a mid-day message tell what 18K does in the next 3 hours? As registered in RD_PREDICTION.md (5b01d6a).

Reads the cache written by rd_pr_neon.py (research/data/rd_pr/) and the phone's 15-minute readings; writes the
report to research/data/rd_pr/three_hour.txt and the windows to windows.json. No network.

  python research/rd_pr_three_hour.py [--shifts N]
"""
import bisect
import json
import math
import os
import random
import statistics as st
import sys
import warnings
from collections import defaultdict
from datetime import date, datetime, timedelta

import numpy as np
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from platforms import PRODUCT_PLATFORMS  # noqa: E402  (one definition of the gram platforms)

D = os.path.join(HERE, "data", "rd_pr")
TEH = timedelta(hours=3, minutes=30)
WARM_END = date(2026, 9, 1)
PERIODS = (("P1", date(2026, 9, 1), date(2026, 10, 16)), ("P2", date(2026, 10, 16), date(2026, 11, 16)),
           ("P3", date(2026, 11, 16), date(2026, 12, 11)))
Z80 = 1.2816
LINES = []


def out(*a):
    s = " ".join(str(x) for x in a)
    LINES.append(s)
    print(s)


def load(name):
    with open(os.path.join(D, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def P(s):
    return datetime.fromisoformat(s)


def period(d):
    for name, a, b in PERIODS:
        if a <= d < b:
            return name
    return None


# ---------------------------------------------------------------- readings and windows
def readings():
    snaps = [r for r in load("snapshots") if r["collection_mode"] != "user"]
    prices = defaultdict(dict)
    for p in load("platforms"):
        if p["platform_name"] not in PRODUCT_PLATFORMS and p["price_irr"]:
            prices[p["snapshot_id"]][p["platform_name"]] = p["price_irr"]
    rows = []
    for s in sorted(snaps, key=lambda r: r["timestamp"]):
        px = prices.get(s["id"])
        if not px or not s["fair_price"]:
            continue
        t = P(s["timestamp"])
        rows.append({"t": t, "loc": t + TEH, "px": px, "fair": s["fair_price"], "usd": s["usd_irr"],
                     "xau": s["world_gold_usd"], "med": st.median(px.values())})
    return rows


def pair_change(a, b):
    """18K's log change from reading a to reading b: the median over the gram platforms read at both ends."""
    common = set(a["px"]) & set(b["px"])
    if not common:
        return None
    return math.log(st.median(b["px"][k] for k in common) / st.median(a["px"][k] for k in common))


def partner(rows, times, i, lo, hi, sign):
    """The reading lo..hi minutes after (sign +1) or before (-1) reading i, closest to the middle."""
    best, mid = None, (lo + hi) / 2
    j = bisect.bisect_left(times, rows[i]["t"] + timedelta(minutes=sign * hi if sign < 0 else sign * lo))
    while 0 <= j < len(rows):
        m = sign * (rows[j]["t"] - rows[i]["t"]).total_seconds() / 60
        if (sign > 0 and m > hi) or (sign < 0 and m < lo):
            break
        if lo <= m <= hi and (best is None or abs(m - mid) < abs(best[1] - mid)):
            best = (j, m)
        j += 1
    return best[0] if best else None


def lnratio(a, b):
    return math.log(b / a) if a and b else None


def build_windows(rows):
    times = [r["t"] for r in rows]
    wins = []
    for i, r in enumerate(rows):
        if not 9 <= r["loc"].hour <= 18:
            continue
        j = partner(rows, times, i, 170, 190, +1)
        if j is None:
            continue
        e = rows[j]
        y = pair_change(r, e)
        if y is None:
            continue
        w = {"i": i, "t": r["t"], "end": e["t"], "day": r["loc"].date(), "hour": r["loc"].hour, "y18": y,
             "dfair": math.log(e["fair"] / r["fair"]), "dusd": lnratio(r["usd"], e["usd"]),
             "dxau": lnratio(r["xau"], e["xau"]), "price": r["med"]}
        w["dg"] = y - w["dfair"]
        k = partner(rows, times, i, 170, 190, -1)
        if k is not None:
            b = rows[k]
            w["a1"] = pair_change(b, r)
            w["a2"] = lnratio(b["usd"], r["usd"])
            w["a3"] = lnratio(b["xau"], r["xau"])
            w["a4"] = (math.log(r["fair"] / b["fair"]) - w["a1"]) if w["a1"] is not None else None
        wins.append(w)
    # a5: the discount's rank among the readings of the trailing 30 days
    gs = [(r["t"], math.log(r["med"] / r["fair"])) for r in rows]
    for w in wins:
        t0 = w["t"]
        past = [g for t, g in gs if t0 - timedelta(days=30) <= t < t0]
        if len(past) >= 100:
            g0 = math.log(rows[w["i"]]["med"] / rows[w["i"]]["fair"])
            w["a5"] = sum(g < g0 for g in past) / len(past)
    return wins


# ---------------------------------------------------------------- walk-forward
def weeks():
    d = WARM_END
    while d < PERIODS[-1][2]:
        yield d, d + timedelta(days=7)
        d += timedelta(days=7)


def rank_tf(train_vals, vals):
    s = np.sort(train_vals)
    v = np.asarray(vals, dtype=float)
    return (np.searchsorted(s, v, side="left") + np.searchsorted(s, v, side="right")) / 2 / len(s) - 0.5


def walk(wins, X, y, binary=False):
    """X: n x k array (NaN missing), y: n 0/1. Weekly refits on windows that ended before the week.
    Returns dicts idx -> (p_model, p_base, p_hour)."""
    X = np.asarray(X, dtype=float)
    if X.ndim == 1:
        X = X[:, None]
    y = np.asarray(y, dtype=float)
    ok = np.isfinite(y) & np.isfinite(X).all(axis=1)
    res = {}
    for a, b in weeks():
        tr = [i for i in range(len(wins)) if ok[i] and wins[i]["end"] + TEH < datetime.combine(a, datetime.min.time())]
        te = [i for i in range(len(wins)) if ok[i] and a <= wins[i]["day"] < b]
        if len(tr) < 100 or not te:
            continue
        yt = y[tr]
        base = float(yt.mean())
        hour_n, hour_k = defaultdict(int), defaultdict(int)
        for i in tr:
            hour_n[wins[i]["hour"]] += 1
            hour_k[wins[i]["hour"]] += y[i]
        if binary:
            Ztr, Zte = X[tr] - 0.5, X[te] - 0.5
        else:
            Ztr = np.column_stack([rank_tf(X[tr, c], X[tr, c]) for c in range(X.shape[1])])
            Zte = np.column_stack([rank_tf(X[tr, c], X[te, c]) for c in range(X.shape[1])])
        if yt.min() == yt.max():
            pm = np.full(len(te), base)
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m = LogisticRegression(C=1.0, max_iter=1000).fit(Ztr, yt)
            pm = m.predict_proba(Zte)[:, 1]
        for i, p in zip(te, pm):
            h = wins[i]["hour"]
            res[i] = (float(p), base, (hour_k[h] + 1) / (hour_n[h] + 2))
    return res


def skills(wins, y, res, which=1):
    """Brier skill of the model against the base (which=1) or the hour base (which=2), by period and pooled."""
    cells = {}
    for name, a, b in PERIODS + (("all", PERIODS[0][1], PERIODS[-1][2]),):
        idx = [i for i in res if a <= wins[i]["day"] < b]
        if not idx:
            cells[name] = (None, 0)
            continue
        bm = np.mean([(res[i][0] - y[i]) ** 2 for i in idx])
        bb = np.mean([(res[i][which] - y[i]) ** 2 for i in idx])
        cells[name] = (1 - bm / bb if bb > 0 else None, len(idx))
    return cells


def passes(cells, bar=0.02):
    return sum(1 for n in ("P1", "P2", "P3") if cells[n][0] is not None and cells[n][0] >= bar) >= 2


def day_shift(wins, X, s, days):
    """The input of window (day, hour) replaced by that of (day + s days in the list, same hour); NaN if none."""
    key = {(w["day"], w["hour"]): i for i, w in enumerate(wins)}
    pos = {d: k for k, d in enumerate(days)}
    X = np.asarray(X, dtype=float)
    Y = np.full_like(X, np.nan)
    for i, w in enumerate(wins):
        j = key.get((days[(pos[w["day"]] + s) % len(days)], w["hour"]))
        if j is not None:
            Y[i] = X[j]
    return Y


def boot_se(wins, y, res, n=500, seed=11):
    rng = random.Random(seed)
    by_day = defaultdict(list)
    for i in res:
        by_day[wins[i]["day"]].append(i)
    days = sorted(by_day)
    vals = []
    for _ in range(n):
        idx = [i for _ in days for i in by_day[days[rng.randrange(len(days))]]]
        bm = np.mean([(res[i][0] - y[i]) ** 2 for i in idx])
        bb = np.mean([(res[i][1] - y[i]) ** 2 for i in idx])
        vals.append(1 - bm / bb)
    return float(np.std(vals)), len(days)


def fmt(cells):
    return "  ".join(f"{k} {v[0] * 100:+.1f}% (n {v[1]})" if v[0] is not None else f"{k} -" for k, v in cells.items())


def independent(wins):
    """One window per day and slot (origins at 09, 12, 15, 18): the first origin in that hour."""
    seen, keep = set(), []
    for i, w in enumerate(wins):
        if w["hour"] in (9, 12, 15, 18) and (w["day"], w["hour"]) not in seen:
            seen.add((w["day"], w["hour"]))
            keep.append(i)
    return keep


# ---------------------------------------------------------------- the runs
def c1(rows, wins):
    out("== C1. Windows")
    ind = independent(wins)
    out(f"readings used {len(rows)}; windows (hourly origins 09-18 Tehran) {len(wins)}; independent {len(ind)} "
        f"on {len({wins[i]['day'] for i in ind})} days")
    for name, a, b in (("warm-up", date(2026, 8, 4), WARM_END),) + PERIODS:
        n = sum(1 for w in wins if a <= w["day"] < b)
        m = sum(1 for i in ind if a <= wins[i]["day"] < b)
        ties = sum(1 for w in wins if a <= w["day"] < b and w["y18"] == 0)
        fri = sum(1 for i in ind if a <= wins[i]["day"] < b and wins[i]["day"].weekday() == 4)
        out(f"  {name:8s} windows {n:5d}  independent {m:4d} (Fridays {fri})  ties {ties} ({100 * ties / max(n, 1):.0f}%)")


def c2a(wins, shifts):
    out("\n== C2a. The 3-hour direction of 18K (rule: +2% Brier skill vs M0 in 2 of 3 periods; luck < 5%)")
    y = np.array([1.0 if w["y18"] > 0 else 0.0 for w in wins])
    days = sorted({w["day"] for w in wins})
    shifts = min(shifts, len(days) - 1)
    out(f"day shifts used: {shifts} (every shift the {len(days)} days allow)")
    out(f"up share: {y.mean() * 100:.1f}% of {len(y)}")
    names = {"a1": "18K's last 3h", "a2": "dollar's last 3h", "a3": "world gold's last 3h",
             "a4": "catch-up (fair minus 18K, last 3h)", "a5": "discount's 30-day rank"}
    cols = list(names)
    X = np.array([[w.get(c) if w.get(c) is not None else np.nan for c in cols] for w in wins], dtype=float)
    tests = [(c, names[c], X[:, k]) for k, c in enumerate(cols)] + [("a6", "a1-a5 together", X)]
    summary = {}
    for code, label, x in tests:
        res = walk(wins, x, y)
        cells = skills(wins, y, res)
        hcells = skills(wins, y, res, which=2)
        obs = cells["all"][0]
        beat = 0
        for s in range(1, shifts + 1):
            sh = s % len(days) or 1
            r2 = walk(wins, day_shift(wins, x, sh, days), y)
            c2 = skills(wins, y, r2)["all"][0]
            beat += c2 is not None and obs is not None and c2 >= obs
        luck = beat / shifts
        se, nd = boot_se(wins, y, res)
        need = nd * (2 * se / 0.02) ** 2
        ok = passes(cells) and luck < 0.05
        summary[code] = (ok, cells, luck)
        out(f"{code} {label}: {fmt(cells)}  luck {luck * 100:.0f}%  -> {'SEPARATES' if ok else 'describes only'}")
        out(f"    vs the hour base: {fmt(hcells)};  pooled skill SE {se * 100:.1f} pts on {nd} test days; "
            f"days for +2% at 2 SE: {need:.0f} (~{need / 7:.0f} weeks)")
    return summary


def c2b(rows, wins):
    out("\n== C2b. A 3-hour 80% range (pass: coverage 75-85% in each period)")
    times = [r["t"] for r in rows]
    hourly = []
    for i in range(len(rows) - 1):
        m = (rows[i + 1]["t"] - rows[i]["t"]).total_seconds() / 60
        if 50 <= m <= 70:
            c = pair_change(rows[i], rows[i + 1])
            if c is not None:
                hourly.append((rows[i + 1]["t"], c))
    ht = [t for t, _ in hourly]
    res = []
    for w in wins:
        if period(w["day"]) is None:
            continue
        lo = bisect.bisect_left(ht, w["t"] - timedelta(days=5))
        hi = bisect.bisect_left(ht, w["t"])
        ch = [c for _, c in hourly[lo:hi]]
        past3 = [v["y18"] for v in wins if w["t"] - timedelta(days=20) <= v["end"] < w["t"]]
        if len(ch) < 20 or len(past3) < 50:
            continue
        sig = float(np.std(ch, ddof=1))
        half = Z80 * sig * math.sqrt(3)
        q10, q90 = np.percentile(past3, [10, 90])
        res.append({"p": period(w["day"]), "sig": sig, "in_s": abs(w["y18"]) <= half, "in_e": q10 <= w["y18"] <= q90,
                    "w_s": 2 * half, "w_e": q90 - q10, "price": w["price"]})
    cut = np.percentile([r["sig"] for r in res], 200 / 3)
    for band, k, wk in (("sigma band", "in_s", "w_s"), ("empirical band", "in_e", "w_e")):
        cells, okp = [], 0
        for name, _, _ in PERIODS:
            rr = [r for r in res if r["p"] == name]
            cov = 100 * np.mean([r[k] for r in rr])
            okp += 75 <= cov <= 85
            cells.append(f"{name} {cov:.0f}% (n {len(rr)})")
        top = [r for r in res if r["sig"] >= cut]
        wid = np.median([r[wk] for r in res])
        tom = np.median([r[wk] * r["price"] / 10 for r in res])
        out(f"{band}: {'  '.join(cells)}  top third of sigma {100 * np.mean([r[k] for r in top]):.0f}% (n {len(top)})"
            f"  median width {wid * 100:.2f}% = {tom:,.0f} tomans  -> {'HOLDS' if okp == 3 else 'does not hold'}")
    # cross-check: the phone's WallGold, 15-minute steps, every hour
    node = sorted((P(r["observed_at"]), (r["bid"] + r["ask"]) / 2) for r in load("node")
                  if r["source"] == "wallgold" and r["bid"] and r["ask"])
    nt = [t for t, _ in node]
    steps = [(node[k + 1][0], math.log(node[k + 1][1] / node[k][1])) for k in range(len(node) - 1)
             if 10 <= (node[k + 1][0] - node[k][0]).total_seconds() / 60 <= 20]
    stt = [t for t, _ in steps]
    hit, n = 0, 0
    for k, (t, v) in enumerate(node):
        j = bisect.bisect_left(nt, t + timedelta(minutes=170))
        if j >= len(node) or (node[j][0] - t).total_seconds() / 60 > 190:
            continue
        lo, hi = bisect.bisect_left(stt, t - timedelta(days=5)), bisect.bisect_left(stt, t)
        ch = [c for _, c in steps[lo:hi]]
        if len(ch) < 200:
            continue
        half = Z80 * float(np.std(ch, ddof=1)) * math.sqrt(12)
        hit += abs(math.log(node[j][1] / v)) <= half
        n += 1
    out(f"cross-check, the phone's WallGold every 15 min, all hours, 11-08 to 12-10: coverage {100 * hit / max(n, 1):.0f}% "
        f"(n {n}, overlapping)")


def c2c(wins):
    out("\n== C2c. Which leg moves 18K over 3 hours (independent windows; share = cov(leg, total) / var(total))")
    ind = independent(wins)
    for name, a, b in (("all", date(2026, 8, 4), PERIODS[-1][2]),) + PERIODS:
        rr = [wins[i] for i in ind if a <= wins[i]["day"] < b and None not in (wins[i]["dusd"], wins[i]["dxau"])]
        tot = np.array([w["y18"] for w in rr])
        legs = {"dollar": [w["dusd"] for w in rr], "world gold": [w["dxau"] for w in rr],
                "discount": [w["dg"] for w in rr],
                "residual": [w["dfair"] - w["dusd"] - w["dxau"] for w in rr]}
        v = np.var(tot)
        sh = "  ".join(f"{k} {100 * np.cov(np.array(x), tot, bias=True)[0, 1] / v:+.0f}%" for k, x in legs.items())
        out(f"  {name:4s} n {len(rr):4d}  sd of 18K's 3h move {np.std(tot) * 100:.2f}%   {sh}")
    for slot in (9, 12, 15, 18):
        rr = [wins[i] for i in ind if wins[i]["hour"] == slot and None not in (wins[i]["dusd"], wins[i]["dxau"])]
        tot = np.array([w["y18"] for w in rr])
        v = np.var(tot)
        out(f"  origin {slot:02d}:00 n {len(rr):3d}  sd {np.std(tot) * 100:.2f}%  dollar "
            f"{100 * np.cov([w['dusd'] for w in rr], tot, bias=True)[0, 1] / v:+.0f}%  world gold "
            f"{100 * np.cov([w['dxau'] for w in rr], tot, bias=True)[0, 1] / v:+.0f}%  discount "
            f"{100 * np.cov([w['dg'] for w in rr], tot, bias=True)[0, 1] / v:+.0f}%")


def c3(wins, shifts):
    out("\n== C3. The stored news against the next 3 hours")
    news = load("news")
    stamps = defaultdict(list)
    for r in news:
        t = P(r["created_at"]) if r["created_at"] else P(r["timestamp"])
        if r["impact"] == "HIGH":
            stamps["high"].append(t)
        if r["relevance"] == "RELEVANT":
            stamps["rel"].append(t)
        if r["expected_usd_direction"] == "RISING":
            stamps["up"].append(t)
    for k in stamps:
        stamps[k].sort()

    def count(k, t):
        s = stamps[k]
        return bisect.bisect_right(s, t) - bisect.bisect_right(s, t - timedelta(hours=3))

    test = [w for w in wins if period(w["day"]) and w["dusd"] is not None]
    for w in test:
        for k in ("high", "rel", "up"):
            w["n_" + k] = count(k, w["t"])
    for name, _, _ in PERIODS:
        rr = [w for w in test if period(w["day"]) == name]
        out(f"  {name}: windows {len(rr)}, mean items in the 3h before: HIGH {np.mean([w['n_high'] for w in rr]):.1f}, "
            f"RELEVANT {np.mean([w['n_rel'] for w in rr]):.1f}, RISING {np.mean([w['n_up'] for w in rr]):.1f}")
    days = sorted({w["day"] for w in test})
    shifts = min(shifts, len(days) - 1)
    out(f"day shifts used: {shifts} of the {len(days)} test days")
    out("Size (Spearman of the count with |move| next 3h; pass: luck < 5% over day shifts, same sign in P1-P3):")
    for k in ("high", "rel"):
        for leg, f in (("18K", lambda w: abs(w["y18"])), ("dollar", lambda w: abs(w["dusd"]))):
            x = np.array([w["n_" + k] for w in test], dtype=float)
            s = np.array([f(w) for w in test])
            rho = spearmanr(x, s)[0]
            per = []
            for name, _, _ in PERIODS:
                m = np.array([period(w["day"]) == name for w in test])
                per.append(spearmanr(x[m], s[m])[0])
            beat = 0
            for sh in range(1, shifts + 1):
                xs = day_shift(test, x, sh % len(days) or 1, days)
                m = np.isfinite(xs)
                beat += abs(spearmanr(xs[m], s[m])[0]) >= abs(rho)
            luck = beat / shifts
            same = all(np.sign(p) == np.sign(rho) for p in per)
            out(f"  N_{k} vs {leg}: rho {rho:+.3f}  by period " + " ".join(f"{p:+.3f}" for p in per)
                + f"  luck {100 * luck:.0f}%  -> {'SEPARATES' if luck < 0.05 and same else 'describes only'}")
    out("Direction (N_up > 0, the rule of section 1):")
    for leg, key in (("18K", "y18"), ("dollar", "dusd")):
        # the walk needs the warm-up windows for training: rebuild on all windows with counts
        allw = [w for w in wins if w["dusd"] is not None]
        for w in allw:
            if "n_up" not in w:
                w["n_up"] = count("up", w["t"])
        ya = np.array([1.0 if w[key] > 0 else 0.0 for w in allw])
        xa = np.array([1.0 if w["n_up"] > 0 else 0.0 for w in allw])
        res = walk(allw, xa, ya, binary=True)
        cells = skills(allw, ya, res)
        da = sorted({w["day"] for w in allw})
        beat, ns = 0, min(shifts, len(da) - 1)
        for sh in range(1, ns + 1):
            r2 = walk(allw, day_shift(allw, xa, sh % len(da) or 1, da), ya, binary=True)
            c2 = skills(allw, ya, r2)["all"][0]
            beat += c2 is not None and c2 >= cells["all"][0]
        luck = beat / ns
        upr = ya[xa == 1].mean() * 100 if (xa == 1).any() else float("nan")
        dnr = ya[xa == 0].mean() * 100
        out(f"  RISING labels -> {leg} higher: after a label {upr:.0f}% (n {int((xa == 1).sum())}), without {dnr:.0f}% "
            f"(n {int((xa == 0).sum())});  {fmt(cells)}  luck {100 * luck:.0f}%  -> "
            f"{'SEPARATES' if passes(cells) and luck < 0.05 else 'describes only'}")


def main():
    shifts = int(sys.argv[sys.argv.index("--shifts") + 1]) if "--shifts" in sys.argv else 500
    rows = readings()
    wins = build_windows(rows)
    out(f"Track C, run {datetime.utcnow():%Y-%m-%d %H:%M} UTC; day shifts {shifts}")
    c1(rows, wins)
    c2a(wins, shifts)
    c2b(rows, wins)
    c2c(wins)
    c3(wins, shifts)
    with open(os.path.join(D, "three_hour.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
