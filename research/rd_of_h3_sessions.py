"""H3: AMD and session liquidity on world gold (RD_ORDERFLOW.md section 3, registered in 466052d before this run).

Dukascopy XAU/USD 15-minute bars (rd_of_fetch_world.py). Sessions in fixed UTC: Asia 00:00-07:00, London 07:00-13:00,
New York 13:00-20:00. A London sweep up: London's high above Asia's high and London's last price back below it; down,
the mirror; both, left out. AMD reads a sweep up as New York down, a sweep down as New York up.

H3a: the hit rate of the predicted direction of New York's move (its last price against London's), against every
day's share moving that way (same half); luck from 2,000 circular shifts of the signal; the halves 2014-07 to 2019 and
2020 on. H3b: the signal of UTC day D against 18K's next tgju row, 3 days higher and above the floor, from D's close,
by the Brier rule.

    python research/rd_of_h3_sessions.py
"""
import os
import sys
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_common as cm  # noqa: E402

ASIA, LONDON, NY = (0, 420), (420, 780), (780, 1200)
SPLIT = date(2020, 1, 1)


def sessions():
    X = cm.load_json(os.path.join("rd_of", "xau_15m.json"))
    rows = []
    for k in sorted(X):
        bars = X[k]
        if not bars:
            continue
        part = lambda a, b: [x for x in bars if a <= x[0] < b]
        A, L, N = part(*ASIA), part(*LONDON), part(*NY)
        if len(A) < 16 or len(L) < 16 or len(N) < 16:          # 4 hours of bars in each at least
            continue
        ah, al = max(x[2] for x in A), min(x[3] for x in A)
        lh, ll, lc = max(x[2] for x in L), min(x[3] for x in L), L[-1][4]
        nc = N[-1][4]
        up = lh > ah and lc < ah
        dn = ll < al and lc > al
        sig = 0 if up == dn else (-1 if up else 1)
        # the same on closes only, and on closes shuffled inside the day (occurrence against chance)
        closes = np.array([x[4] for x in bars if x[0] < NY[0]])
        rows.append({"date": date.fromisoformat(k), "signal": sig, "ny": np.log(nc / lc), "both": up and dn,
                     "closes": closes, "nA": sum(1 for x in bars if x[0] < ASIA[1])})
    return rows


def occurrence(rows, rng, shuffles=20):
    def sweep(px, na):
        a, l_ = px[:na], px[na:]
        if not len(a) or not len(l_):
            return 0
        up = l_.max() > a.max() and l_[-1] < a.max()
        dn = l_.min() < a.min() and l_[-1] > a.min()
        return int(up != dn)
    real = shuf = 0
    for r in rows:
        px, na = r["closes"], r["nA"]
        real += sweep(px, na)
        ret = np.diff(np.log(px))
        for _ in range(shuffles):
            sp = px[0] * np.exp(np.concatenate([[0], np.cumsum(rng.permutation(ret))]))
            shuf += sweep(sp, na) / shuffles
    return 100 * real / len(rows), 100 * shuf / len(rows)


def h3a(rows, rng):
    sig = np.array([r["signal"] for r in rows])
    ny = np.array([r["ny"] for r in rows])
    dates = [r["date"] for r in rows]
    half = np.array([x >= SPLIT for x in dates])

    def edge(s):
        hits, exp_ = [], []
        for hv in (False, True):
            m = half == hv
            up_share = np.mean(ny[m & (ny != 0)] > 0)
            k = m & (s != 0) & (ny != 0)
            hits += list(np.sign(ny[k]) == s[k])
            exp_ += [up_share if v > 0 else 1 - up_share for v in s[k]]
        return (np.mean(hits) - np.mean(exp_)) if hits else np.nan, len(hits), np.mean(hits) if hits else np.nan, np.mean(exp_) if exp_ else np.nan

    e, k, hit, base = edge(sig)
    null = np.array([edge(np.roll(sig, rng.integers(20, len(sig) - 20)))[0] for _ in range(2000)])
    luck = np.mean(null >= e)
    cm.out(f"\nH3a: {len(rows)} days ({dates[0]} to {dates[-1]}); London swept Asia's high and came back on "
           f"{np.sum(sig == -1)} days, its low on {np.sum(sig == 1)}, both on {sum(r['both'] for r in rows)} (left out)")
    cm.out(f"   New York in AMD's direction: {hit:.1%} of {k} signal days, against {base:.1%} for any day the same way: "
           f"edge {e * 100:+.1f} pts, luck {luck:.1%}")
    halves = []
    for lab, hv in (("2014-07 to 2019", False), ("2020 on", True)):
        s2 = np.where(half == hv, sig, 0)
        e2, k2, h2, b2 = edge(s2)
        halves.append(e2)
        cm.out(f"   {lab}: {h2:.1%} of {k2} against {b2:.1%}: {e2 * 100:+.1f} pts")
    for lab, v in (("after a sweep of Asia's high (AMD: down)", -1), ("after a sweep of Asia's low (AMD: up)", 1)):
        k_ = (sig == v) & (ny != 0)
        cm.out(f"   {lab}: New York up {np.mean(ny[k_] > 0):.1%} of {int(k_.sum())}, mean {np.mean(ny[k_]) * 100:+.3f}%;"
               f" every day up {np.mean(ny[ny != 0] > 0):.1%}, mean {np.mean(ny) * 100:+.3f}%")
    ok = e >= 0.05 and luck <= 0.05 and all(x >= 0.03 for x in halves)
    cm.out(f"   H3a verdict: {'SEPARATES' if ok else 'describes only'}")
    by_year = {}
    for r in rows:
        by_year.setdefault(r["date"].year, []).append(r)
    cm.out("   by year, the hit rate against the same-direction share: " + "  ".join(
        f"{y}: {np.mean([np.sign(r['ny']) == r['signal'] for r in v if r['signal'] and r['ny']]) * 100:.0f}"
        for y, v in sorted(by_year.items()) if any(r["signal"] and r["ny"] for r in v)))
    return sig, dates


def h3b(sig, dates):
    d, o, h, lo, c = cm.g18()
    n = len(d)
    s = cm.calm_sigma(d)
    higher, above, _ = cm.three_day(c, s)
    nxt = np.array([float(c[i + 1] > c[i]) if i + 1 < n else np.nan for i in range(n)])
    by = dict(zip(dates, sig))
    X = np.array([by.get(x, np.nan) for x in d], float)
    cm.out(f"\nH3b: 18K from the tgju close of the signal's day; {int(np.isfinite(X).sum())} tgju rows with a session "
           f"reading, {int(np.sum(X != 0) - np.sum(~np.isfinite(X)))} with a sweep")
    for yname, y, hh in (("next row up", nxt, 1), ("3 days higher", higher, 3), ("3 days above the floor", above, 3)):
        ends = [d[i + hh] if i + hh < n else None for i in range(n)]
        pm, p0 = cm.walk(d, ends, X, y)
        cells = cm.skill_by_period(d, y, pm, p0)
        k_up, k_dn = (X == 1) & np.isfinite(y), (X == -1) & np.isfinite(y)
        cm.out(f"   {yname:22} {cm.fmt_cells(cells)} -> {cm.verdict(cells)}; after a sweep of the low {np.mean(y[k_up]):.0%} "
               f"({int(k_up.sum())}), of the high {np.mean(y[k_dn]):.0%} ({int(k_dn.sum())}), every row {np.nanmean(y[np.isfinite(X)]):.0%}")


def main():
    rng = np.random.default_rng(23)
    rows = sessions()
    r_, s_ = occurrence(rows, rng)
    cm.out(f"London sweeps of Asia's range, on 15-minute closes: {r_:.1f}% of days, against {s_:.1f}% with the day's "
           f"moves shuffled (20 shuffles)")
    sig, dates = h3a(rows, rng)
    h3b(sig, dates)
    G = cm.load_json(os.path.join("rd_of", "gcf_1h.json")) if os.path.exists(os.path.join(cm.OF, "gcf_1h.json")) else None
    if G:
        from datetime import datetime, timezone
        vol = {"Asia": 0.0, "London": 0.0, "New York": 0.0, "the rest": 0.0}
        for t, *_, v in G:
            if not v:
                continue
            m = datetime.fromtimestamp(t, timezone.utc)
            mm = m.hour * 60 + m.minute
            key = "Asia" if mm < 420 else "London" if mm < 780 else "New York" if mm < 1200 else "the rest"
            vol[key] += v
        tot = sum(vol.values())
        cm.out(f"\nCOMEX GC=F volume by session (Yahoo hourly, {len(G)} bars): " +
               ", ".join(f"{k} {v / tot:.0%}" for k, v in vol.items()))


if __name__ == "__main__":
    main()
