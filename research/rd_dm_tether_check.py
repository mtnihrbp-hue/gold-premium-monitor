"""D2: exchange Tether (Wallex, Ramzinex, Tabdeal), checked (RD_DATA_MAP.md section 4).

Reads research/data/rd_dm/tether_{src}_{60,1}.json (rd_dm_tether.py; toman; t = bar open, UTC) and checks:
A. coverage: first and last bar, bars a year, the share of one-minute bars with no volume, the longest gap;
B. the exchanges against each other on common minutes and hours: the median gap and the correlation of moves;
C. against tgju's daily Tether on its true dates (rd_dm/tgju_prod_corrected.json): the hour of the day whose close
   matches tgju's best, and how well;
D. against tgju's daily dollar on true dates (production's fetch): the correlation of daily moves, and Tether's
   premium over the dollar;
E. against bonbast's dollar as production read it (Neon, research/data/rd_pr/observations.json, 2026-08 on): the
   exchange's close at the reading's minute, the correlation of moves between readings.

    python research/rd_dm_tether_check.py   -> research/data/rd_dm/tether_check.txt
"""
import bisect
import json
import math
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DM = os.path.join(HERE, "data", "rd_dm")
TEHRAN = timedelta(hours=3, minutes=30)
LINES = []
sys.stdout.reconfigure(encoding="utf-8")


def out(s=""):
    LINES.append(s)
    print(s, flush=True)


def load(src, res):
    """Bars with their open time floored to the minute: Ramzinex stamps a few seconds past it."""
    with open(os.path.join(DM, f"tether_{src}_{res}.json")) as f:
        return [[b[0] - b[0] % 60] + b[1:] for b in json.load(f)["bars"]]


def year(t):
    return datetime.fromtimestamp(t, timezone.utc).year


def closes_by_time(bars):
    return {b[0]: b[4] for b in bars}


def tehran_day_hour(t):
    x = datetime.fromtimestamp(t, timezone.utc) + TEHRAN
    return x.date(), x.hour


def main():
    srcs = ("wallex", "ramzinex", "tabdeal")
    one = {s: load(s, 1) for s in srcs}
    hour = {s: load(s, 60) for s in srcs}

    out("A. COVERAGE (bar open times, UTC)")
    for s in srcs:
        for res, bars in (("60", hour[s]), ("1", one[s])):
            ts = [b[0] for b in bars]
            gaps = np.diff(ts)
            k = int(np.argmax(gaps))
            per = defaultdict(int)
            zero = defaultdict(int)
            for b in bars:
                per[year(b[0])] += 1
                zero[year(b[0])] += (b[5] or 0) == 0
            yrs = "  ".join(f"{y}: {per[y]}" + (f" ({100 * zero[y] / per[y]:.0f}% no volume)" if res == "1" else "")
                            for y in sorted(per))
            out(f"   {s:8} {res:>2}m  {datetime.fromtimestamp(ts[0], timezone.utc):%Y-%m-%d} to "
                f"{datetime.fromtimestamp(ts[-1], timezone.utc):%Y-%m-%d %H:%M}, {len(ts)} bars; longest gap "
                f"{gaps[k] / 3600:.1f} h from {datetime.fromtimestamp(ts[k], timezone.utc):%Y-%m-%d %H:%M}")
            out(f"            {yrs}")

    out("\nB. THE EXCHANGES AGAINST EACH OTHER")
    c1 = {s: closes_by_time(one[s]) for s in srcs}
    ch = {s: closes_by_time(hour[s]) for s in srcs}
    for a, b in (("wallex", "tabdeal"), ("wallex", "ramzinex"), ("tabdeal", "ramzinex")):
        common = sorted(set(c1[a]) & set(c1[b]))
        by = defaultdict(list)
        for t in common:
            by[year(t)].append(abs(math.log(c1[a][t] / c1[b][t])))
        # hourly moves from the one-minute closes at each UTC hour (the hourly bars open at :00 on Wallex, :30 elsewhere)
        hrs = sorted(t for t in common if t % 3600 == 0 and t - 3600 in c1[a] and t - 3600 in c1[b])
        ra = np.array([math.log(c1[a][t] / c1[a][t - 3600]) for t in hrs])
        rb = np.array([math.log(c1[b][t] / c1[b][t - 3600]) for t in hrs])
        hy = defaultdict(list)
        for t, x, y in zip(hrs, ra, rb):
            hy[year(t)].append((x, y))
        cells = "  ".join(f"{y}: {100 * np.median(v):.2f}% ({len(v)})" for y, v in sorted(by.items()))
        out(f"   {a} / {b}, one-minute closes on common minutes, median gap: {cells}")
        cells = "  ".join(f"{y}: {np.corrcoef(np.array(v).T)[0, 1]:+.2f} ({len(v)})" for y, v in sorted(hy.items()) if len(v) > 50)
        out(f"      hourly moves, correlation: {cells}")

    out("\nC. AGAINST tgju's DAILY TETHER, TRUE DATES (tgju_prod_corrected.json; rial / 10)")
    corr = json.load(open(os.path.join(DM, "tgju_prod_corrected.json"), encoding="utf-8"))
    tg = {date.fromisoformat(r["date"]): r["close"] / 10 for r in corr["crypto-tether-irr"] if r.get("close")}
    tgu = {date.fromisoformat(r["date"]): r["close"] / 10 for r in corr["price_dollar_rl"] if r.get("close")}
    for s in srcs:
        at = defaultdict(dict)                    # day -> hour -> close of the bar ending at that hour
        for b in hour[s]:
            d, h = tehran_day_hour(b[0] + 3600)
            at[d][h] = b[4]
        res = []
        for h in range(24):
            for shift in (0, -1, 1):
                gaps = [abs(math.log(at[d + timedelta(days=shift)][h] / v)) for d, v in tg.items()
                        if h in at.get(d + timedelta(days=shift), {})]
                if len(gaps) > 100:
                    res.append((np.median(gaps), h, shift, len(gaps)))
        res.sort()
        best = res[0]
        out(f"   {s:8} best match: the close at {best[1]:02d}:00 Tehran of tgju's day{'' if best[2] == 0 else ' before'}, "
            f"median gap {100 * best[0]:.2f}% on {best[3]} days; next: " +
            ", ".join(f"{h:02d}:00{['', ' day after', ' day before'][sh]} {100 * g:.2f}%" for g, h, sh, _ in res[1:4]))
        h, sh = best[1], best[2]
        by = defaultdict(list)
        for d, v in tg.items():
            e = d + timedelta(days=sh)
            if h in at.get(e, {}):
                by[d.year].append(abs(math.log(at[e][h] / v)))
        out("            by year at that hour: " + "  ".join(f"{y}: {100 * np.median(v):.2f}% ({len(v)})" for y, v in sorted(by.items())))

    out("\nD. AGAINST tgju's DAILY DOLLAR, TRUE DATES (production's fetch); the exchange at 17:00 Tehran")
    for s in srcs:
        at = {}
        for b in hour[s]:
            d, h = tehran_day_hour(b[0] + 3600)
            if h == 17:
                at[d] = b[4]
        days = sorted(d for d in tgu if d in at)
        by = defaultdict(list)
        prem = defaultdict(list)
        for p, d in zip(days, days[1:]):
            if (d - p).days <= 4:
                by[d.year].append((math.log(at[d] / at[p]), math.log(tgu[d] / tgu[p])))
        for d in days:
            prem[d.year].append(at[d] / tgu[d] - 1)
        out(f"   {s:8} daily moves, correlation: " + "  ".join(
            f"{y}: {np.corrcoef(np.array(v).T)[0, 1]:+.2f} ({len(v)})" for y, v in sorted(by.items()) if len(v) > 20))
        out(f"            Tether over the dollar, median: " + "  ".join(
            f"{y}: {100 * np.median(v):+.1f}%" for y, v in sorted(prem.items()) if len(v) > 20))

    out("\nE. AGAINST bonbast's DOLLAR AS PRODUCTION READ IT (Neon observations, USD/IRR bonbast)")
    obs = json.load(open(os.path.join(HERE, "data", "rd_pr", "observations.json"), encoding="utf-8"))
    bb = sorted((datetime.fromisoformat(r["timestamp"]).replace(tzinfo=timezone.utc).timestamp(), r["price"])
                for r in obs if r["instrument"] == "USD/IRR" and r["source"] == "bonbast" and r.get("price"))
    unit = np.median([p for _, p in bb])
    out(f"   {len(bb)} readings, {datetime.fromtimestamp(bb[0][0], timezone.utc):%Y-%m-%d} to "
        f"{datetime.fromtimestamp(bb[-1][0], timezone.utc):%Y-%m-%d}; median price {unit:,.0f}")
    for s in srcs:
        ts = [b[0] for b in one[s]]
        cl = [b[4] for b in one[s]]
        pairs = []
        for t, p in bb:
            k = bisect.bisect_right(ts, t - 60) - 1          # the last bar closed by the reading's minute
            if k >= 0 and t - ts[k] <= 3600:
                pairs.append((t, p, cl[k]))
        ratio = [c / p for _, p, c in pairs]
        mv = [(math.log(b2 / b1), math.log(c2 / c1)) for (t1, b1, c1), (t2, b2, c2) in zip(pairs, pairs[1:])
              if t2 - t1 <= 6 * 3600 and b2 != b1]
        a = np.array(mv)
        out(f"   {s:8} {len(pairs)} readings matched; Tether / bonbast median {np.median(ratio):.4f} "
            f"(10th-90th {np.percentile(ratio, 10):.4f}-{np.percentile(ratio, 90):.4f}); moves between readings "
            f"within 6 h where bonbast moved: correlation {np.corrcoef(a.T)[0, 1]:+.2f} ({len(a)}), same sign "
            f"{100 * np.mean(np.sign(a[:, 0]) == np.sign(a[:, 1])):.0f}%")

    with open(os.path.join(DM, "tether_check.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
