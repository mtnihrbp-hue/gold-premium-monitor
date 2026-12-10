"""Track D1a: do the gold funds' prices track 18K? If they do, their tape is years of intraday Iranian gold.

Measured, no verdict rule (a data-quality map, not a test):
1. Daily, 2017/2018 to 2026: the fund's final price (TSETMC's pClosing, research/data/tsetmc_gold_funds.json) against
   tgju's 18K close (tgju_more.json): correlation of daily log changes, the beta, the share of days with the same sign,
   and the same over 5-day sums (to absorb the sessions' different hours). By year.
2. NAV (fipiran's daily NAV return, copied from the main repo's research/data/fipiran_nav.json): the NAV's own daily
   change against 18K's, and the fund's premium to NAV (price index / NAV index, both 1 on the first common day).
3. Hourly, 2026-08-04 on: the fund's last trade at each of production's readings (verified raw trades on disk) against
   the readings' 18K (the gram platforms' median over those read at both ends), for pairs of readings 50-70 and
   170-190 minutes apart inside the fund's session.

  python research/rd_dm_fund_track.py   -> research/data/rd_dm/fund_track.txt
"""
import glob
import gzip
import json
import math
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_common as cm  # noqa: E402
import rd_pr_three_hour as pr  # noqa: E402

FUNDS = {"Ayyar": ("34144395039913458", "11586"), "Tala": ("46700660505281786", "11509")}
NAV = os.path.join(HERE, "data", "rd_dm", "fipiran_nav.json")
LINES = []


def out(*a):
    s = " ".join(str(x) for x in a)
    LINES.append(s)
    print(s)


def stats(x, y):
    x, y = np.asarray(x), np.asarray(y)
    if len(x) < 10:
        return "n<10"
    c = np.corrcoef(x, y)[0, 1]
    beta = np.cov(x, y, bias=True)[0, 1] / np.var(y)
    same = np.mean(np.sign(x) == np.sign(y)) * 100
    return f"corr {c:+.2f}  beta {beta:.2f}  same sign {same:.0f}%  n {len(x)}"


def daily():
    d18, _, _, _, c18 = cm.g18()
    g = {d: c for d, c in zip(d18, c18)}
    funds = cm.load_json("tsetmc_gold_funds.json")
    navs = json.load(open(NAV, encoding="utf-8"))
    for name, (ins, reg) in FUNDS.items():
        px = {date(int(r["date"][:4]), int(r["date"][4:6]), int(r["date"][6:])): r["final"]
              for r in funds[ins]["prices"] if r.get("final")}
        days = sorted(set(px) & set(g))
        out(f"\n== {name}: daily, the fund's final price against tgju's 18K close ({days[0]} to {days[-1]})")
        rows = []
        for a, b in zip(days, days[1:]):
            if (b - a).days <= 4:
                rows.append((b, math.log(px[b] / px[a]), math.log(g[b] / g[a])))
        by = defaultdict(list)
        for r in rows:
            by[r[0].year].append(r)
        for yr in sorted(by):
            rr = by[yr]
            s5x = [sum(r[1] for r in rr[k:k + 5]) for k in range(0, len(rr) - 4, 5)]
            s5y = [sum(r[2] for r in rr[k:k + 5]) for k in range(0, len(rr) - 4, 5)]
            out(f"  {yr}: 1 day {stats([r[1] for r in rr], [r[2] for r in rr])}   |   5 days {stats(s5x, s5y)}")
        allx, ally = [r[1] for r in rows], [r[2] for r in rows]
        out(f"  all: 1 day {stats(allx, ally)}")
        lead = [(rows[k][1], rows[k + 1][2]) for k in range(len(rows) - 1)]
        out(f"  the fund's day against 18K's next day: {stats([a for a, _ in lead], [b for _, b in lead])}")
        # NAV
        items = sorted(navs[reg]["items"], key=lambda r: r["date"])
        nav, idx = {}, 1.0
        for r in items:
            idx *= 1 + (r["daily"] or 0) / 100
            nav[date.fromisoformat(r["date"])] = idx
        common = sorted(set(nav) & set(px) & set(g))
        out(f"  NAV ({common[0]} to {common[-1]}, chained from fipiran's daily returns):")
        nr = [(b, math.log(nav[b] / nav[a]), math.log(g[b] / g[a]), math.log(px[b] / px[a]))
              for a, b in zip(common, common[1:]) if (b - a).days <= 4]
        out(f"    NAV against 18K, 1 day: {stats([r[1] for r in nr], [r[2] for r in nr])}")
        out(f"    price against NAV, 1 day: {stats([r[3] for r in nr], [r[1] for r in nr])}")
        base = common[0]
        prem = {d: (px[d] / px[base]) / nav[d] for d in common}
        for yr in sorted({d.year for d in common}):
            v = [prem[d] for d in common if d.year == yr]
            out(f"    premium index {yr}: min {min(v):.3f}  median {np.median(v):.3f}  max {max(v):.3f}")


def hourly():
    rows = pr.readings()
    for name, (ins, _) in FUNDS.items():
        cache = {}

        def tape(day):
            if day not in cache:
                f = os.path.join(HERE, "data", "rd_of", "raw", ins, day.strftime("%Y%m%d") + "_trades.json.gz")
                if not os.path.exists(f):
                    cache[day] = None
                else:
                    t = json.loads(gzip.open(f).read())["tradeHistory"]
                    live = sorted({x["nTran"]: x for x in t if not x.get("canceled")}.values(),
                                  key=lambda x: x["hEven"])
                    cache[day] = ([x["hEven"] for x in live], [float(x["pTran"]) for x in live])
            return cache[day]

        def price_at(loc):
            tp = tape(loc.date())
            if tp is None:
                return None
            h = loc.hour * 10000 + loc.minute * 100 + loc.second
            import bisect
            k = bisect.bisect_right(tp[0], h) - 1
            return tp[1][k] if k >= 0 else None

        out(f"\n== {name}: hourly, the fund's last trade against the readings' 18K, 2026-08-04 on")
        for lo, hi, label in ((50, 70, "1 hour"), (170, 190, "3 hours")):
            xs, ys, days = [], [], set()
            for i, a in enumerate(rows):
                for j in range(i + 1, min(i + 8, len(rows))):
                    b = rows[j]
                    m = (b["t"] - a["t"]).total_seconds() / 60
                    if not lo <= m <= hi:
                        continue
                    if a["loc"].date() != b["loc"].date():
                        break
                    if not (12 <= a["loc"].hour and (b["loc"].hour < 18)):
                        break
                    pa, pb = price_at(a["loc"]), price_at(b["loc"])
                    y = pr.pair_change(a, b)
                    if pa and pb and y is not None:
                        xs.append(math.log(pb / pa))
                        ys.append(y)
                        days.add(a["loc"].date())
                    break
            out(f"  {label}: {stats(xs, ys)} on {len(days)} sessions")


if __name__ == "__main__":
    daily()
    hourly()
    os.makedirs(os.path.join(HERE, "data", "rd_dm"), exist_ok=True)
    with open(os.path.join(HERE, "data", "rd_dm", "fund_track.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")
