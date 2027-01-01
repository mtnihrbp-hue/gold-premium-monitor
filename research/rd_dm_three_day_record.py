"""NIGHT's 3-day line against its own record (owner's approval, 2027-01-01; SP_D_HANDOFF.md 130.20): "60% to close higher;
90% to close above X" (src/analysis/nightly.py CHANCE_HIGHER, CHANCE_ABOVE_FLOOR, Q_LOW = -1.11), and the funds' week line
(WEEK_RECORD). Research only: no constant, claim or freeze is touched.

Inputs (research/data/, git-ignored):
- rd_dm/nightly_forecasts.csv       all rows of production's nightly_forecasts to 2026-12-31 (the main session's read)
- rd_dm/tgju_prod_corrected.json    production's tgju fetch on true dates, refetched 2027-01-01 to 2026-12-31
                                    (rd_dm_prod_series.py --refetch); 18K and the dollar
- tgju_history.json                 tgju's labels as printed (the source of "59.6% of 2,317 days")
- calm_forecasts_b.json             the calm model's daily volatility (X = log sigma) to 2026-10-29, keyed by tgju's label
- rd_fund_week_classes.daily_flows  the gold funds' individuals' flows (seed, to 2026-10-17) for the zones

    python research/rd_dm_three_day_record.py   -> research/data/rd_dm/three_day_record.txt
"""
import bisect
import csv
import json
import math
import os
import random
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["DATABASE_URL"] = "postgresql://x@127.0.0.1:1/x"      # rd_fund_week_classes: no database, the seed alone
sys.path.insert(0, HERE)
import rd_dm_tgju_dates as td  # noqa: E402
import rd_fund_week_classes as fw  # noqa: E402

D = os.path.join(HERE, "data")
Q_LOW, P_HIGHER, P_FLOOR = -1.11, 0.60, 0.90
FRIDAY = 4
LINES = []


def out(s=""):
    LINES.append(s)
    print(s)


def binom_cdf(k, n, p):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))


def nights_after(day, n):                       # nightly.trading_nights_after: Friday does not count
    while n:
        day += timedelta(days=1)
        if day.weekday() != FRIDAY:
            n -= 1
    return day


# ---------------------------------------------------------------- the record
rec = []
for r in csv.DictReader(open(os.path.join(D, "rd_dm", "nightly_forecasts.csv"), encoding="utf-8")):
    f = json.loads(r["forecast"])
    o = json.loads(r["outcome"]) if r["outcome"] else None
    rec.append(dict(day=date.fromisoformat(r["local_date"]), kind=r["forecaster"], base=float(r["base_price"]),
                    due=date.fromisoformat(r["due_date"]), f=f, o=o))
three = [x for x in rec if x["kind"] == "three_day" and x["o"]]
funds = [x for x in rec if x["kind"] == "funds_week" and x["o"]]

# ---------------------------------------------------------------- the history
calm = json.load(open(os.path.join(D, "calm_forecasts_b.json"), encoding="utf-8"))
prod = json.load(open(os.path.join(D, "rd_dm", "tgju_prod_corrected.json"), encoding="utf-8"))
g18 = [r for r in prod["geram18"] if r.get("close")]
usd = {r["date"]: r["close"] for r in prod["price_dollar_rl"] if r.get("close")}
old = sorted((r for r in json.load(open(os.path.join(D, "tgju_history.json"), encoding="utf-8"))["geram18"] if r.get("close")),
             key=lambda r: r["date"])
OLD_LAST = old[-1]["date"]


def sig_of(row):
    x = (calm.get(row.get("date_tgju", row["date"])) or {}).get("X")
    return math.exp(x) if x is not None else None


def outcomes(rows, h=3, mode="rows", need_sigma=True):
    """Per base row from 2018: (day, log return, z against the calm sigma or None). mode "rows": h rows ahead (the
    printed figure's construction); "nights": the close on or before the forecast's due date (h nights, Friday out)."""
    ds = [date.fromisoformat(r["date"]) for r in rows]
    res = []
    for i, r in enumerate(rows):
        d = ds[i]
        if d.year < 2018:
            continue
        if mode == "rows":
            if i + h >= len(rows):
                break
            j = i + h
        else:
            due = nights_after(d, h)
            if due > ds[-1]:
                break
            j = bisect.bisect_right(ds, due) - 1
            if j <= i:
                continue
        s = sig_of(r)
        if need_sigma and s is None:
            continue
        lr = math.log(rows[j]["close"] / r["close"])
        res.append((d, lr, lr / (s * math.sqrt(3)) if s else None, (ds[j] - d).days, j - i))
    return res


def rate(res, f=lambda x: True, floor=False):
    v = [x for x in res if f(x)]
    if not v:
        return 0, float("nan")
    hit = sum((x[2] > Q_LOW) if floor else (x[1] > 0) for x in v)
    return len(v), 100 * hit / len(v)


out("NIGHT's 3-day line against its record, and the history behind its two figures")
out(f"record: {len(three)} resolved 3-day forecasts, {three[0]['day']} to {three[-1]['day']}; "
    f"{len(funds)} resolved funds' rows")

# ---- 1. the printed figures, reproduced
out("\n1. The printed figures, recomputed from the source series")
a = outcomes([dict(r, date_tgju=r["date"]) for r in old])
b = outcomes([r for r in g18 if r["date"] <= OLD_LAST])
out(f"   tgju's labels (as printed, tgju_history): higher {rate(a)[1]:.1f}% of {len(a)}, above the floor "
    f"{rate(a, floor=True)[1]:.1f}%")
out(f"   production's fetch on true dates, same span: higher {rate(b)[1]:.1f}% of {len(b)}, above the floor "
    f"{rate(b, floor=True)[1]:.1f}%")

# ---- 1b. what the history measures against what the forecast measures
out("\n1b. Is it the same measurement? History: tgju's daily 18K close, 3 rows ahead. Forecast: the NOW line's 18K at "
    "21:00 (platforms' median x 1.0019), judged on the NOW line 3 nights later (Friday out), or later when a night "
    "had no 21:00 run.")
wd = Counter(date.fromisoformat(r["date"]).weekday() for r in g18 if r["date"] >= "2018")
out("   tgju rows by weekday since 2018 (Mon..Sun): " + " ".join(f"{wd[k]}" for k in range(7)))
span = Counter(x[3] for x in b)
out("   calendar days spanned by '3 rows ahead': " + ", ".join(f"{k}d {v}" for k, v in sorted(span.items())))
rs = Counter((x["due"] - x["day"]).days for x in three)
on = Counter(x["o"]["nights"] for x in three)
out("   the record: due date minus issue date " + ", ".join(f"{k}d {v}" for k, v in sorted(rs.items()))
    + "; nights actually between the two ends " + ", ".join(f"{k}: {v}" for k, v in sorted(on.items())))
for h in (3, 4, 5):
    src = [r for r in g18 if r["date"] <= OLD_LAST]
    r_rows, r_n = outcomes(src, h=h), outcomes(src, h=h, mode="nights")
    out(f"   horizon {h}: {h} rows ahead higher {rate(r_rows)[1]:.1f}% (n {len(r_rows)}), floor held "
        f"{rate(r_rows, floor=True)[1]:.1f}% (the same 3-day edge) | {h} nights, Friday out: higher {rate(r_n)[1]:.1f}% "
        f"(n {len(r_n)}), floor held {rate(r_n, floor=True)[1]:.1f}%")
# the record's own dates on tgju's closes
full = outcomes(g18, need_sigma=False, mode="nights")
by_day = {x[0]: x for x in full}
ds18 = {date.fromisoformat(r["date"]): r["close"] for r in g18}
pairs, agree, tg_hi, now_hi, gap = 0, 0, 0, 0, []
for x in three:
    t = by_day.get(x["day"])
    if x["day"] in ds18:
        gap.append(100 * math.log(x["base"] / ds18[x["day"]]))
    if not t:
        continue
    pairs += 1
    tg_hi += t[1] > 0
    now_hi += x["o"]["higher"]
    agree += (t[1] > 0) == x["o"]["higher"]
gap.sort()
out(f"   on the record's own dates: NOW's 21:00 base against tgju's close that day: median {gap[len(gap) // 2]:+.2f}%, "
    f"range {gap[0]:+.2f} to {gap[-1]:+.2f}% (n {len(gap)})")
out(f"   'higher' judged on tgju's closes over the same dates (3 nights, Friday out): {tg_hi} of {pairs}; on the NOW line: "
    f"{now_hi} of {pairs}; the two agree on {agree} of {pairs}")
by_n = defaultdict(list)
for x in three:
    by_n[x["o"]["nights"]].append(x["o"]["higher"])
out("   the record by nights between the ends: " + "; ".join(f"{k} nights {sum(v)} of {len(v)} higher" for k, v in sorted(by_n.items())))

# ---- 2. is 18 of 49 surprising?
hi = sum(x["o"]["higher"] for x in three)
fl = sum(x["o"]["above_floor"] for x in three)
n = len(three)
out(f"\n2. The record: {hi} of {n} higher ({100 * hi / n:.1f}%), {fl} of {n} above the floor ({100 * fl / n:.1f}%)")
out(f"   naive binomial (ignores the overlap): P(<= {hi} of {n} at 60%) = {binom_cdf(hi, n, P_HIGHER):.5f}")
thirds = []
for k in range(3):
    v = [x["o"]["higher"] for x in three[k::3]]
    thirds.append((sum(v), len(v)))
out("   every third night (no overlap): " + ", ".join(f"{s} of {m} (P<= at 60% {binom_cdf(s, m, P_HIGHER):.3f})"
                                                for s, m in thirds))
# sliding 49-base stretches in history, the same overlapping construction (production's fetch, true dates, 3 nights)
hist = outcomes(g18, need_sigma=False, mode="nights")
hist = [x for x in hist if x[0] < three[0]["day"]]
flags = [x[1] > 0 for x in hist]
cnt = [sum(flags[i:i + n]) for i in range(len(flags) - n + 1)]
worse = sum(c <= hi for c in cnt)
out(f"   history since 2018, every stretch of {n} consecutive bases before {three[0]['day']} ({len(cnt)} stretches, "
    f"overlapping): {worse} had {hi} or fewer higher ({100 * worse / len(cnt):.1f}%); the lowest was {min(cnt)}")
ep, last = [], None
for i, c in enumerate(cnt):
    if c <= hi and (last is None or i - last > n):
        ep.append(hist[i][0])
    if c <= hi:
        last = i
out(f"   separate episodes of such stretches (start dates, a new episode after {n} bases clear): "
    + (", ".join(str(d) for d in ep) if ep else "none"))
# block bootstrap of the stretch count from a 60% world with the history's own dependence (blocks of 10 bases)
random.seed(1)
B, L = 20000, 10
sims = []
for _ in range(B):
    v = []
    while len(v) < n:
        i = random.randrange(len(flags) - L)
        v.extend(flags[i:i + L])
    sims.append(sum(v[:n]))
out(f"   block bootstrap (blocks of {L} bases, seed 1, {B} draws): P(<= {hi} of {n}) = "
    f"{sum(s <= hi for s in sims) / B:.4f}; mean {sum(sims) / B:.1f}")

# ---- 3. does 60% hold across time and market states?
out("\n3. The 60% across time and market states (production's fetch, true dates, 3 nights Friday out, from 2018)")
yr = defaultdict(list)
for x in hist:
    yr[x[0].year].append(x[1] > 0)
out("   by year: " + "  ".join(f"{y} {100 * sum(v) / len(v):.0f}% ({len(v)})" for y, v in sorted(yr.items())))
w250 = [100 * sum(flags[i:i + 250]) / 250 for i in range(0, len(flags) - 250 + 1)]
out(f"   rolling 250 bases: lowest {min(w250):.1f}%, highest {max(w250):.1f}%; share of windows under 55%: "
    f"{100 * sum(w < 55 for w in w250) / len(w250):.0f}%")
# trailing 20-base change of 18K: falling / flat / rising, by the history's terciles
ds_list = [date.fromisoformat(r["date"]) for r in g18]
cl = [r["close"] for r in g18]
pos = {d: i for i, d in enumerate(ds_list)}


def trail(d, k=20):
    i = pos.get(d)
    return math.log(cl[i] / cl[i - k]) if i is not None and i >= k else None


tr = [(x, trail(x[0])) for x in hist]
tr = [(x, t) for x, t in tr if t is not None]
qs = sorted(t for _, t in tr)
t1, t2 = qs[len(qs) // 3], qs[2 * len(qs) // 3]
out(f"   by the trailing 20-base change of 18K (terciles {100 * t1:+.1f}% / {100 * t2:+.1f}%):")
for name, f in (("falling", lambda t: t < t1), ("flat", lambda t: t1 <= t < t2), ("rising", lambda t: t >= t2)):
    v = [x[1] > 0 for x, t in tr if f(t)]
    out(f"      {name:8s} {100 * sum(v) / len(v):.1f}% higher ({len(v)})")
rt = [trail(x["day"]) for x in three if trail(x["day"]) is not None]
out(f"   the record's bases by the same measure: " + ", ".join(
    f"{nm} {sum(1 for t in rt if f(t))}" for nm, f in (("falling", lambda t: t < t1), ("flat", lambda t: t1 <= t < t2),
                                                       ("rising", lambda t: t >= t2))) + f" (of {len(rt)})")
# the rial's fall: 18K in dollars, and 18K when the dollar did not rise
ud = sorted(usd)


def usd_on(d):
    k = bisect.bisect_right(ud, d.isoformat()) - 1
    return usd[ud[k]] if k >= 0 else None


inusd, dn, up = [], [], []
for x in hist:
    d0, due = x[0], nights_after(x[0], 3)
    u0, u1 = usd_on(d0), usd_on(due)
    if not u0 or not u1:
        continue
    du = math.log(u1 / u0)
    inusd.append(x[1] - du > 0)
    (dn if du <= 0 else up).append(x[1] > 0)
out(f"   18K in dollars (18K / tgju's dollar) higher: {100 * sum(inusd) / len(inusd):.1f}% ({len(inusd)}); 18K higher "
    f"when the dollar did not rise over the 3 nights: {100 * sum(dn) / len(dn):.1f}% ({len(dn)}), when it rose: "
    f"{100 * sum(up) / len(up):.1f}% ({len(up)})")
# the funds' zone of the last finished fund week (as nightly.funds_view's chance_zone), from the flows seed
flows = fw.daily_flows()
wk = lambda d: d - timedelta(days=(d.weekday() - 5) % 7)
weeks = defaultdict(list)
for d in sorted(flows):
    weeks[wk(d)].append(d)


def power(days):
    bv, bc, sv, sc = (sum(flows[d][k] for d in days) for k in range(4))
    return (bv / bc) / (sv / sc) if bv and bc and sv and sc else None


fullw = [w for w in sorted(weeks) if len(weeks[w]) >= 3 and power(weeks[w])]
zone_of = {}
for i, w in enumerate(fullw):
    h = [power(weeks[x]) for x in fullw[max(0, i - 52):i]]
    if len(h) >= 26:
        r = fw.rank(h, power(weeks[w]))
        zone_of[w] = None if r is None else "SELLERS" if r < 40 else "BUYERS" if r < 80 else "CROWDED"
zw = sorted(zone_of)
byz = defaultdict(list)
for x in hist:
    k = bisect.bisect_left(zw, wk(x[0])) - 1          # the last fund week that ended before this base's week
    if k >= 0 and (wk(x[0]) - zw[k]).days <= 7 and x[0] <= date(2026, 10, 24):
        byz[zone_of[zw[k]]].append(x[1] > 0)
out("   by the last finished fund week's zone: " + "; ".join(
    f"{z} {100 * sum(v) / len(v):.1f}% ({len(v)}, about {len(v) // 3} without overlap)" for z, v in sorted(byz.items())))
zr = defaultdict(list)
for x in three:
    zr[x["f"].get("zone")].append(x["o"]["higher"])
out("   the record by its printed zone: " + "; ".join(f"{z}: {sum(v)} of {len(v)}" for z, v in zr.items()))

# ---- 4. the floor
out(f"\n4. The floor (-1.11 x sigma x root 3): {fl} of {n} held")
br = [x for x in three if not x["o"]["above_floor"]]
out("   breaks: " + ", ".join(f"{x['day']} ({x['o']['change_pct']:+.2f}%, floor {100 * (x['f']['floor'] / x['base'] - 1):+.2f}%)"
                              for x in br))
zz = sorted(math.log(x["o"]["price"] / x["base"]) / (x["f"]["sigma"] * math.sqrt(3)) for x in three)
sd = (sum(z * z for z in zz) / len(zz) - (sum(zz) / len(zz)) ** 2) ** 0.5
out(f"   the record's moves in units of sigma x root 3: sd {sd:.2f}, lowest {zz[0]:.2f}, 10th pct {zz[len(zz) // 10]:.2f}; "
    f"history's sd {(lambda v: (sum(z * z for z in v) / len(v) - (sum(v) / len(v)) ** 2) ** 0.5)([x[2] for x in b]):.2f}")
fflags = [x[2] > Q_LOW for x in b]
fc = [sum(fflags[i:i + n]) for i in range(len(fflags) - n + 1)]
out(f"   history, stretches of {n} bases: {100 * sum(c <= fl for c in fc) / len(fc):.1f}% held {fl} or fewer; "
    f"the lowest held {min(fc)}")
# fast markets: the last 5 days' realized volatility against the calm sigma (calm_forecasts_b's rv5 and X)
fast = []
for x in b:
    row = calm.get(x[0].isoformat()) or {}
    if row.get("rv5") is not None and row.get("X") is not None:
        fast.append((row["rv5"] - row["X"], x[2] > Q_LOW))
fast.sort()
k5 = len(fast) // 5
out("   floor held by the last 5 days' realized volatility over the calm sigma, quintiles (calm to fast): " + ", ".join(
    f"{100 * sum(h for _, h in fast[i * k5:(i + 1) * k5]) / k5:.1f}%" for i in range(5)) + f" (n {k5} each)")

# ---- 5. the funds' week line, by week
out("\n5. The funds' week line, by fund week (several rows share a week; the first row of each week and all rows)")
bw = defaultdict(list)
for x in funds:
    bw[x["f"]["week"]].append(x)
lw = rw = 0
for w, v in sorted(bw.items()):
    f0 = v[0]
    lw += f0["o"]["lower"]
    rw += f0["o"]["reached"]
    out(f"   week {w} {f0['f']['zone']:8s} printed {f0['f']['lower']}% lower, {f0['f']['chance']}% {f0['f']['side']} | "
        f"first row ({f0['day']}): lower {f0['o']['lower']}, reached {f0['o']['reached']} | all {len(v)} rows: lower "
        f"{sum(y['o']['lower'] for y in v)}, reached {sum(y['o']['reached'] for y in v)}")
m = len(bw)
out(f"   first rows: {lw} of {m} lower (printed 46-48%: P(>= {lw}) {1 - binom_cdf(lw - 1, m, 0.47):.2f}, "
    f"P(<= {lw}) {binom_cdf(lw, m, 0.47):.2f}); reached {rw} of {m} (printed 23-30%: P(>= {rw}) at 25% "
    f"{1 - binom_cdf(rw - 1, m, 0.25):.2f})")

with open(os.path.join(D, "rd_dm", "three_day_record.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(LINES) + "\n")
