"""D3: HistData's one-minute XAU/USD and the dollar index (UDX), checked (RD_DATA_MAP.md section 5).

A. Coverage: per year, minutes, trading days, the longest gap inside a trading week (Sunday 22:00 to Friday 21:00 UTC
   roughly; a gap is reported as measured), and the bars whose high < low or whose close sits outside [low, high].
B. XAU against production's Kitco readings (research/data/rd_pr/observations.json, 2026-08 to 12; Kitco's quote is a
   mid, HistData's a bid): the minute's close at the reading's UTC minute (or the last minute before it, within 5).
C. XAU against tgju's ons (world gold, daily, dated correctly; research/data/tgju_more.json): daily moves, M1's close
   at each hour of the day chosen by the best fit, correlation and median gap.
D. UDX against FRED's broad trade-weighted dollar (DTWEXBGS, daily, noon New York): daily moves of UDX at 17:00 UTC.
   Different baskets (ICE's six currencies vs the Fed's 26), so the check is the moves' correlation, not the level.
E. Consistency with the 15-minute series H3 used (research/data/rd_of/xau_15m_hd.json): M1 condensed the same way.

-> research/data/rd_dm/histdata_check.txt
    python research/rd_dm_histdata_check.py
"""
import csv
import io
import json
import os
import statistics as st
import sys
import zipfile
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rd_of_fetch_histdata import ny_to_utc  # noqa: E402

DATA = os.path.join(HERE, "data")
HD = os.path.join(DATA, "rd_dm", "histdata")
sys.stdout.reconfigure(encoding="utf-8")
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def load(pair):
    """{utc minute datetime: (o, h, l, c)} from every zip of the pair, plus per-file bad bars."""
    bars, bad = {}, 0
    for fn in sorted(os.listdir(os.path.join(HD, pair))):
        if not fn.endswith(".zip"):
            continue
        zf = zipfile.ZipFile(os.path.join(HD, pair, fn))
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        for line in zf.read(name).decode("ascii", "ignore").splitlines():
            p = line.strip().split(";")
            if len(p) < 5:
                continue
            t = ny_to_utc(datetime.strptime(p[0], "%Y%m%d %H%M%S"))
            o, h, lo, c = (float(x) for x in p[1:5])
            if h < lo or not lo <= c <= h or not lo <= o <= h:
                bad += 1
            bars[t] = (o, h, lo, c)
    return bars, bad


def coverage(pair, bars, bad):
    out(f"A. {pair}: {len(bars):,} minutes, {min(bars):%Y-%m-%d %H:%M} to {max(bars):%Y-%m-%d %H:%M} UTC; "
        f"bars with o/c outside [low, high] or high < low: {bad}")
    ts = sorted(bars)
    by = defaultdict(lambda: [0, set(), timedelta(0), None])
    for a, b in zip(ts, ts[1:]):
        g = b - a
        y = by[a.year]
        y[0] += 1
        y[1].add(a.date())
        if g < timedelta(hours=40) and g > y[2]:          # inside a week: the weekend close is ~48 hours
            y[2], y[3] = g, a
    # holes: Tuesday to Thursday (no weekend edge), 00:00-20:59 UTC, outside 24 Dec - 2 Jan; a day "holed" when more
    # than 60 of its 1,260 minutes are absent
    per = defaultdict(int)
    for t in ts:
        if t.weekday() in (1, 2, 3) and t.hour < 21:
            per[t.date()] += 1
    holes = defaultdict(lambda: [0, 0, 0])
    first, last = ts[0].date(), ts[-1].date()
    dd = first
    while dd <= last:
        if dd.weekday() in (1, 2, 3) and not ((dd.month, dd.day) >= (12, 24) or (dd.month, dd.day) <= (1, 2)):
            h = holes[dd.year]
            h[0] += 1
            n = per.get(dd, 0)
            if n == 0:
                h[2] += 1
            elif 1260 - n > 60:
                h[1] += 1
        dd += timedelta(days=1)
    out("   year  minutes  days  longest gap inside a week (start UTC)   Tue-Thu days: holed (>60 of 00-21h missing) / absent")
    for y in sorted(by):
        m, days, g, at = by[y]
        n, holed, absent = holes[y]
        out(f"   {y}  {m:8,d}  {len(days):4d}  {g}  ({at:%Y-%m-%d %H:%M})   {holed}/{n} holed, {absent} absent")
    months = defaultdict(lambda: [0, 0])
    dd = first
    while dd <= last:
        if dd.weekday() in (1, 2, 3) and not ((dd.month, dd.day) >= (12, 24) or (dd.month, dd.day) <= (1, 2)):
            months[dd.strftime("%Y-%m")][0] += 1
            months[dd.strftime("%Y-%m")][1] += 1260 - per.get(dd, 0) > 60
        dd += timedelta(days=1)
    bad = [f"{m} {h}/{n}" for m, (n, h) in sorted(months.items()) if h >= 3]
    out(f"   months with 3+ holed Tue-Thu days: {', '.join(bad) if bad else 'none'}")
    return ts


def close_at(ts, bars, t, within=5):
    i = bisect_right(ts, t) - 1
    if i < 0 or t - ts[i] > timedelta(minutes=within):
        return None
    return bars[ts[i]][3]


def corr(a, b):
    ma, mb = st.mean(a), st.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    return num / (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5


def kitco(ts, bars):
    obs = json.load(open(os.path.join(DATA, "rd_pr", "observations.json"), encoding="utf-8"))
    gaps = []
    for r in obs:
        if r["instrument"] != "XAUUSD" or not r["source"].startswith("kitco"):
            continue
        t = datetime.fromisoformat(r["timestamp"]).replace(second=0, microsecond=0)
        c = close_at(ts, bars, t)
        if c is not None:
            gaps.append((r["price"] - c) / c * 100)
    a = sorted(abs(g) for g in gaps)
    out(f"B. XAU vs Kitco (production's readings): {len(gaps)} matched; Kitco - HistData median {st.median(gaps):+.3f}%,"
        f" |gap| median {st.median(a):.3f}%, 90th {a[int(.9 * len(a))]:.3f}%, max {a[-1]:.3f}%;"
        f" within 0.10%: {sum(1 for g in a if g <= .1) / len(a) * 100:.1f}%")


def ons(ts, bars):
    d = json.load(open(os.path.join(DATA, "tgju_more.json"), encoding="utf-8"))["ons"]
    on = {r["date"]: r["close"] for r in d if r["date"] >= "2017-01-03"}
    days = sorted(on)
    best = None
    for hour in range(0, 24):
        pairs = []
        for a, b in zip(days, days[1:]):
            da, db = datetime.fromisoformat(a), datetime.fromisoformat(b)
            ca, cb = close_at(ts, bars, da + timedelta(hours=hour), 90), close_at(ts, bars, db + timedelta(hours=hour), 90)
            if ca and cb and (db - da).days <= 4:
                pairs.append(((on[b] / on[a] - 1) * 100, (cb / ca - 1) * 100, abs(on[b] / cb - 1) * 100))
        if len(pairs) > 500:
            r = corr([p[0] for p in pairs], [p[1] for p in pairs])
            if best is None or r > best[1]:
                best = (hour, r, len(pairs), st.median(p[2] for p in pairs))
    out(f"C. XAU vs tgju's ons (daily, 2017 on): best fit at {best[0]:02d}:00 UTC, daily moves corr {best[1]:+.3f} on"
        f" {best[2]} days, level gap median {best[3]:.3f}%")


def fred_dollar(ts, bars):
    rows = list(csv.reader(open(os.path.join(DATA, "rd_dm", "fred", "DTWEXBGS.csv"), encoding="utf-8")))[1:]
    fr = {r[0]: float(r[1]) for r in rows if r[1] not in ("", ".")}
    days = sorted(d for d in fr if d >= "2017-01-03")
    pairs = defaultdict(list)
    for a, b in zip(days, days[1:]):
        da, db = datetime.fromisoformat(a), datetime.fromisoformat(b)
        ca, cb = close_at(ts, bars, da + timedelta(hours=17), 60), close_at(ts, bars, db + timedelta(hours=17), 60)
        if ca and cb and (db - da).days <= 4:
            pairs[a[:4]].append(((fr[b] / fr[a] - 1) * 100, (cb / ca - 1) * 100))
    allp = [p for v in pairs.values() for p in v]
    out(f"D. UDX vs FRED DTWEXBGS (daily moves, UDX at 17:00 UTC): corr {corr(*zip(*allp)):+.3f} on {len(allp)} days;"
        f" by year " + ", ".join(f"{y} {corr(*zip(*v)):+.2f}" for y, v in sorted(pairs.items())))


def against_15m(bars):
    hd = json.load(open(os.path.join(DATA, "rd_of", "xau_15m_hd.json"), encoding="utf-8"))
    m15 = {}
    for t, (o, h, lo, c) in bars.items():
        k = (t.date().isoformat(), (t.hour * 60 + t.minute) // 15 * 15)
        b = m15.get(k)
        m15[k] = [h, lo, c, t] if b is None else [max(b[0], h), min(b[1], lo), c if t >= b[3] else b[2], max(b[3], t)]
    n = same = 0
    for day, rows in hd.items():
        if day.startswith("_"):                            # the fetcher's bookkeeping ("_done"), not a day
            continue
        for k, o, h, lo, c, cnt in rows:
            m = m15.get((day, k))
            if m is None:
                continue
            n += 1
            same += abs(m[2] - c) < 1e-6 and abs(m[0] - h) < 1e-6 and abs(m[1] - lo) < 1e-6
    out(f"E. XAU M1 condensed to 15 minutes vs xau_15m_hd.json (H3's): {n:,} common bars, identical {same:,}"
        f" ({same / n * 100:.2f}%)")


def main():
    xb, xbad = load("xauusd")
    xts = coverage("xauusd", xb, xbad)
    ub, ubad = load("udxusd")
    uts = coverage("udxusd", ub, ubad)
    kitco(xts, xb)
    ons(xts, xb)
    fred_dollar(uts, ub)
    against_15m(xb)
    with open(os.path.join(DATA, "rd_dm", "histdata_check.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
