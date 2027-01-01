"""NIGHT's NEXT 3 DAYS block, as registered in RD_PREDICTION.md section 9 (b60218b, before any run): N1 the current range,
N2 a speed-scaled range, N3 the dollar over the same three days, N4a/N4b two inputs known at 21:00. Research only.

Inputs (research/data/, git-ignored): rd_dm/tgju_prod_corrected.json (production's fetch, true dates, to 2026-12-31),
calm_forecasts_b.json (calm sigma to 2026-10-29), rd_dm/panel_prod.json (world18 on the same dates),
rd_dm/nightly_forecasts.csv (production's record, the main session's read).

    python research/rd_dm_next3.py   -> research/data/rd_dm/next3.txt
"""
import bisect
import csv
import json
import math
import os
import random
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
Q_LOW, Q_HIGH, FRIDAY = -1.11, 1.89, 4
TRAIN_END, TEST_END, REC_START = date(2023, 12, 31), date(2026, 10, 29), date(2026, 11, 10)
WS, RV_FLOOR = (0, 0.25, 0.5, 0.75, 1), 0.2
LINES = []


def out(s=""):
    LINES.append(s)
    print(s)


def nights_after(day, n):
    while n:
        day += timedelta(days=1)
        if day.weekday() != FRIDAY:
            n -= 1
    return day


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(p * len(v))))]


def boot(items, stat, B=5000, L=10, seed=1):
    random.seed(seed)
    res = []
    for _ in range(B):
        v = []
        while len(v) < len(items):
            i = random.randrange(max(1, len(items) - L))
            v.extend(items[i:i + L])
        res.append(stat(v[:len(items)]))
    return sorted(res)


prod = json.load(open(os.path.join(D, "rd_dm", "tgju_prod_corrected.json"), encoding="utf-8"))
calm = json.load(open(os.path.join(D, "calm_forecasts_b.json"), encoding="utf-8"))
g = [r for r in prod["geram18"] if r.get("close")]
ds = [date.fromisoformat(r["date"]) for r in g]
cl = [r["close"] for r in g]
usd_rows = [r for r in prod["price_dollar_rl"] if r.get("close")]
ud, uv = [date.fromisoformat(r["date"]) for r in usd_rows], [r["close"] for r in usd_rows]
panel = {r["date"]: r for r in json.load(open(os.path.join(D, "rd_dm", "panel_prod.json"), encoding="utf-8"))["rows"]}


def usd_on(d):
    k = bisect.bisect_right(ud, d) - 1
    return uv[k] if k >= 0 else None


# one row per base day from 2018: everything known at the base, and the outcome
base = []
for i in range(6, len(g)):
    d = ds[i]
    if d.year < 2018:
        continue
    due = nights_after(d, 3)
    if due > ds[-1]:
        break
    j = bisect.bisect_right(ds, due) - 1
    if j <= i:
        continue
    x = (calm.get(g[i].get("date_tgju", g[i]["date"])) or {}).get("X")
    s = math.exp(x) if x is not None else None
    rets = [math.log(cl[k] / cl[k - 1]) for k in range(i - 4, i + 1)]
    rv5 = math.sqrt(sum(r * r for r in rets) / 5)
    lr = math.log(cl[j] / cl[i])
    u0, u3, ue = usd_on(d), usd_on(ds[i - 3]), usd_on(ds[j])
    p0, p3 = panel.get(g[i]["date"]) or {}, panel.get(g[i - 3]["date"]) or {}
    catch = None
    if p0.get("world18") and p3.get("world18"):
        catch = math.log(p0["world18"] / p3["world18"]) - math.log(cl[i] / cl[i - 3])
    base.append(dict(d=d, lr=lr, s=s, rv5=rv5, usd3=math.log(u0 / u3) if u0 and u3 else None,
                     usd_same=math.log(ue / u0) if ue and u0 else None, catch=catch))
hist = [b for b in base if b["s"] and b["d"] <= TEST_END]
train = [b for b in hist if b["d"] <= TRAIN_END]
test = [b for b in hist if b["d"] > TRAIN_END]
out("NIGHT's NEXT 3 DAYS block (RD_PREDICTION.md 9, registered b60218b)")
out(f"bases with a calm sigma: train {len(train)} ({train[0]['d']} to {train[-1]['d']}), test {len(test)} "
    f"({test[0]['d']} to {test[-1]['d']})")


def inside(rows, lo, hi, sig=lambda b: b["s"]):
    z = [b["lr"] / (sig(b) * math.sqrt(3)) for b in rows]
    return (100 * sum(lo < v < hi for v in z) / len(z), 100 * sum(v <= lo for v in z) / len(z),
            100 * sum(v >= hi for v in z) / len(z), len(z))


# ---------------------------------------------------------------- N1
out("\nN1. The current range, z edges -1.11 / +1.89 on the calm sigma (inside / below the floor / above the high, n)")
for name, rows in (("train 2018-2023", train), ("test 2024-2026-10", test), ("all", hist)):
    a = inside(rows, Q_LOW, Q_HIGH)
    out(f"   {name:18s} {a[0]:5.1f}% / {a[1]:4.1f}% / {a[2]:4.1f}%  ({a[3]})")
yr = defaultdict(list)
for b in hist:
    yr[b["d"].year].append(b)
out("   by year: " + "  ".join(f"{y} {inside(v, Q_LOW, Q_HIGH)[0]:.0f}% ({inside(v, Q_LOW, Q_HIGH)[1]:.0f}/"
                               f"{inside(v, Q_LOW, Q_HIGH)[2]:.0f})" for y, v in sorted(yr.items())))
wf_in = wf_n = 0
for y in sorted(yr):
    tr = [b["lr"] / (b["s"] * math.sqrt(3)) for b in hist if b["d"].year < y]
    if len(tr) < 200:
        continue
    lo, hi = q(tr, 0.10), q(tr, 0.90)
    a = inside(yr[y], lo, hi)
    wf_in += a[0] * a[3] / 100
    wf_n += a[3]
out(f"   walk-forward (each year's 10%/90% z-quantiles from the earlier years): inside {100 * wf_in / wf_n:.1f}% of {wf_n}")
zt = [b["lr"] / (b["s"] * math.sqrt(3)) for b in train]
out(f"   train quantiles of z: 10% {q(zt, .10):+.2f}, 90% {q(zt, .90):+.2f} (production's edges -1.11 / +1.89)")
rec = []
for r in csv.DictReader(open(os.path.join(D, "rd_dm", "nightly_forecasts.csv"), encoding="utf-8")):
    if r["forecaster"] == "three_day" and r["outcome"]:
        f, o = json.loads(r["forecast"]), json.loads(r["outcome"])
        rec.append(dict(d=date.fromisoformat(r["local_date"]), base=float(r["base_price"]), f=f, o=o))
ins = sum(x["f"]["floor"] < x["o"]["price"] < x["f"]["high"] for x in rec)
above = sum(x["o"]["price"] >= x["f"]["high"] for x in rec)
out(f"   the record's 49 nights, stored floor and high: inside {ins} of {len(rec)}, below the floor "
    f"{sum(x['o']['price'] <= x['f']['floor'] for x in rec)}, above the high {above}")

# ---------------------------------------------------------------- N2
out("\nN2. The range scaled to the market's speed (rv5 over the calm sigma)")
speed = lambda b: max(b["rv5"], RV_FLOOR * b["s"]) / b["s"]
cuts = [q([speed(b) for b in train], k / 5) for k in (1, 2, 3, 4)]
fifth = lambda b: bisect.bisect_right(cuts, speed(b))
out("   train quintile cuts of rv/sigma: " + ", ".join(f"{c:.6f}" for c in cuts))


def sig_w(w):
    return lambda b: b["s"] ** (1 - w) * (max(b["rv5"], RV_FLOOR * b["s"])) ** w


choice = []
for w in WS:
    sw = sig_w(w)
    z = [b["lr"] / (sw(b) * math.sqrt(3)) for b in train]
    lo, hi = q(z, .10), q(z, .90)
    cov = [inside([b for b in train if fifth(b) == k], lo, hi, sw)[0] for k in range(5)]
    gap = max(abs(c - 80) for c in cov)
    choice.append((gap, w, lo, hi))
    out(f"   train w {w:4}: edges {lo:+.2f} / {hi:+.2f}; inside by fifth (calm to fast) "
        + " ".join(f"{c:.1f}" for c in cov) + f"; largest gap {gap:.1f}")
gap, W, LO, HI = min(choice, key=lambda t: (round(t[0], 9), t[1]))
out(f"   CHOSEN on train: w = {W}, edges {LO:+.4f} / {HI:+.4f}")
sw = sig_w(W)
a = inside(test, LO, HI, sw)
cov_t = [inside([b for b in test if fifth(b) == k], LO, HI, sw) for k in range(5)]
z0 = [b["lr"] / (b["s"] * math.sqrt(3)) for b in train]
lo0, hi0 = q(z0, .10), q(z0, .90)
cov0 = [inside([b for b in test if fifth(b) == k], lo0, hi0) for k in range(5)]
out(f"   TEST, chosen: inside {a[0]:.1f}% (below {a[1]:.1f}, above {a[2]:.1f}; n {a[3]}); by fifth "
    + " ".join(f"{c[0]:.1f} ({c[3]})" for c in cov_t))
out(f"   TEST, w = 0 with train edges {lo0:+.2f} / {hi0:+.2f}: inside {inside(test, lo0, hi0)[0]:.1f}%; by fifth "
    + " ".join(f"{c[0]:.1f}" for c in cov0))
p1 = 77 <= a[0] <= 83
p2 = 75 <= cov_t[0][0] <= 85 and 75 <= cov_t[4][0] <= 85
p3 = abs(cov_t[4][0] - 80) < abs(cov0[4][0] - 80)
flags = [1 if LO < b["lr"] / (sw(b) * math.sqrt(3)) < HI else 0 for b in test]
bs = boot(flags, lambda v: 100 * sum(v) / len(v))
fast_flags = [f for f, b in zip(flags, test) if fifth(b) == 4]
bf = boot(fast_flags, lambda v: 100 * sum(v) / len(v)) if fast_flags else [0]
out(f"   block bootstrap 90% band: overall {bs[int(.05 * len(bs))]:.1f}-{bs[int(.95 * len(bs))]:.1f}%, fastest fifth "
    f"{bf[int(.05 * len(bf))]:.1f}-{bf[int(.95 * len(bf))]:.1f}%")
out(f"   PASS MARKS: overall 77-83 {p1}; calmest and fastest fifth 75-85 {p2}; fastest closer to 80 than w=0 {p3} -> "
    f"{'PASSES' if p1 and p2 and p3 else 'FAILS'}")
# described after the run (no choice): production's own edges by the same speed fifths
for name, rows in (("all", hist), ("train", train), ("test", test)):
    out(f"   described, production's edges -1.11 / +1.89 by speed fifth ({name}): " + " ".join(
        f"{inside([b for b in rows if fifth(b) == k], Q_LOW, Q_HIGH)[0]:.1f}" for k in range(5)))
# the record's 49 nights under the chosen rule, with the stored sigma (reported, not used)
g_by = dict(zip(ds, cl))
rec_in, rec_rows = 0, []
for x in rec:
    i = bisect.bisect_right(ds, x["d"] - timedelta(days=1)) - 1     # yesterday's and earlier closes, tonight's NOW
    closes = cl[i - 4:i + 1] + [x["base"]]
    rets = [math.log(closes[k] / closes[k - 1]) for k in range(1, 6)]
    s = x["f"]["sigma"]
    rv = max(math.sqrt(sum(r * r for r in rets) / 5), RV_FLOOR * s)
    sg = s ** (1 - W) * rv ** W
    lo, hi = x["base"] * math.exp(LO * sg * math.sqrt(3)), x["base"] * math.exp(HI * sg * math.sqrt(3))
    ok = lo < x["o"]["price"] < hi
    rec_in += ok
    rec_rows.append((x["d"], x["base"], s, rv / s, lo, hi, ok))
out(f"   the record's 49 nights, chosen rule (stored sigma, NOW as tonight's close): inside {rec_in} of {len(rec)}")
for r in rec_rows:
    if r[0].month == 12:
        out(f"      {r[0]} base {r[1] / 1e7:.2f}M  speed {r[3]:.2f} (fifth {bisect.bisect_right(cuts, r[3]) + 1})  "
            f"range {r[4] / 1e7:.2f}-{r[5] / 1e7:.2f}M  {'in' if r[6] else 'OUT'}")
FAST = cuts[3]
fr = [(x, r) for x, r in zip(rec, rec_rows)]
for label, f in (("fast (speed >= %.2f)" % FAST, lambda r: r[3] >= FAST), ("not fast", lambda r: r[3] < FAST)):
    v = [x for x, r in fr if f(r)]
    out(f"   the record, production's stored floor and high, {label}: inside "
        f"{sum(x['f']['floor'] < x['o']['price'] < x['f']['high'] for x in v)} of {len(v)}")

# ---------------------------------------------------------------- the block filled in
out("\nThe block filled in (production's edges; speed from tgju's closes to yesterday and tonight's NOW)")
T_BASE, T_FLOOR = 251_900_000.0, 244_900_000.0          # tonight, 2027-01-01, as the main session gave it (rial)
t_sigma = math.log(T_FLOOR / T_BASE) / (Q_LOW * math.sqrt(3))
i = len(ds) - 1                                          # tgju's last close, 2026-12-31
closes = cl[i - 4:i + 1] + [T_BASE]
t_rv = math.sqrt(sum(math.log(closes[k] / closes[k - 1]) ** 2 for k in range(1, 6)) / 5)
t_speed = max(t_rv, RV_FLOOR * t_sigma) / t_sigma
out(f"   tonight {ds[i] + timedelta(days=1)}: base {T_BASE / 1e7:.2f}M, sigma {t_sigma:.5f} (from the printed floor), "
    f"range {T_FLOOR / 1e7:.2f}-{T_BASE * math.exp(Q_HIGH * t_sigma * math.sqrt(3)) / 1e7:.2f}M, speed {t_speed:.2f} "
    f"({'fast' if t_speed >= FAST else 'not fast'})")
for x, r in fr:
    if x["d"].isoformat() in ("2026-12-05", "2026-12-14", "2026-12-27", "2026-12-28"):
        out(f"   {x['d']}: base {x['base'] / 1e7:.2f}M, stored range {x['f']['floor'] / 1e7:.2f}-{x['f']['high'] / 1e7:.2f}M, "
            f"speed {r[3]:.2f} ({'fast' if r[3] >= FAST else 'not fast'}); ended {x['o']['price'] / 1e7:.2f}M")

# ---------------------------------------------------------------- N3
out("\nN3. The dollar over the same three days (described only)")
for name, rows in (("train", train), ("test", test)):
    up = [b["lr"] > 0 for b in rows if b["usd_same"] is not None and b["usd_same"] > 0]
    dn = [b["lr"] > 0 for b in rows if b["usd_same"] is not None and b["usd_same"] <= 0]
    out(f"   {name}: dollar rose -> 18K higher {100 * sum(up) / len(up):.1f}% ({len(up)}); did not -> "
        f"{100 * sum(dn) / len(dn):.1f}% ({len(dn)})")

# ---------------------------------------------------------------- N4
out("\nN4. Inputs known at 21:00, the chance of a higher close (logistic, one input, fit on train)")
for key, label in (("usd3", "N4a the dollar's last 3 days"), ("catch", "N4b world's move 18K has not followed")):
    tr = [b for b in train if b[key] is not None]
    te = [b for b in test if b[key] is not None]
    xt = np.array([[b[key]] for b in tr])
    mu, sd = xt.mean(), xt.std()
    m = LogisticRegression(C=1.0).fit((xt - mu) / sd, [b["lr"] > 0 for b in tr])
    coef = float(m.coef_[0][0])
    p = m.predict_proba((np.array([[b[key]] for b in te]) - mu) / sd)[:, 1]
    y = np.array([b["lr"] > 0 for b in te], dtype=float)
    m0 = sum(b["lr"] > 0 for b in tr) / len(tr)
    pairs = list(zip(p, y))
    skill = lambda v: 100 * (1 - sum((a - b) ** 2 for a, b in v) / sum((m0 - b) ** 2 for _, b in v))
    sk = skill(pairs)
    bb = boot(pairs, skill)
    lo5 = bb[int(.05 * len(bb))]
    ok = coef > 0 and sk >= 2 and lo5 > 0
    out(f"   {label}: train {len(tr)}, test {len(te)}; coefficient {coef:+.3f} (registered +); M0 {100 * m0:.1f}%; "
        f"test Brier skill {sk:+.2f}%, bootstrap 5th pct {lo5:+.2f}% -> {'PASSES' if ok else 'FAILS'}")
    dec = np.argsort(p)
    for k, part in enumerate(np.array_split(dec, 5)):
        out(f"      fifth {k + 1} of stated: stated {100 * p[part].mean():.1f}%, seen {100 * y[part].mean():.1f}% ({len(part)})")

with open(os.path.join(D, "rd_dm", "next3.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(LINES) + "\n")
