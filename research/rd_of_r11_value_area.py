"""R11: section 11's value-area edges re-tested on the span it did not use (RD_ORDERFLOW.md section 3, registered in
466052d). rd_volume_profile.py's rules unchanged (copied: that script runs at import): all gold funds' value spread
over 18K's daily range, 120 days, 1% bins; a support holds when 18K never closes 2% below it within 20 days, against a
level with no history 0-2% under the price; resistance the mirror. October used 2019-06 to 2026-10; here 2017-12 to
2019-05, and October's spans again with the same code as a check that the copy reproduces them.

    python research/rd_of_r11_value_area.py
"""
import os
import sys
from collections import defaultdict
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_common as cm  # noqa: E402

T = cm.load_json("tgju_history.json")
F = cm.load_json("tsetmc_gold_funds.json")
rows = T["geram18"]
d = [date.fromisoformat(r["date"]) for r in rows]
c = np.array([float(r["close"]) for r in rows])
h = np.array([float(r["high"]) for r in rows])
l = np.array([float(r["low"]) for r in rows])
n = len(c)
value = defaultdict(float)
for code, f in F.items():
    if f["symbol"] == "سافرون":
        continue
    for p in f["prices"]:
        value[p["date"]] += p["value"]
v = np.array([value.get(x.strftime("%Y%m%d"), 0.0) for x in d])
H, LOOK, STEP = 20, 120, np.log1p(0.01)


def profile(i):
    lo, hi = np.log(l[i - LOOK + 1:i + 1].min()), np.log(h[i - LOOK + 1:i + 1].max())
    edges = np.arange(lo, hi + STEP, STEP)
    mass = np.zeros(len(edges) - 1)
    for j in range(i - LOOK + 1, i + 1):
        if v[j] <= 0:
            continue
        a, b = np.log(min(l[j], c[j])), np.log(max(h[j], c[j]))
        ka, kb = max(0, np.searchsorted(edges, a) - 1), min(len(mass) - 1, np.searchsorted(edges, b) - 1)
        mass[ka:kb + 1] += v[j] / (kb - ka + 1)
    return np.exp((edges[:-1] + edges[1:]) / 2), mass


def levels(i):
    mids, mass = profile(i)
    if mass.sum() <= 0:
        return {}
    poc = int(np.argmax(mass))
    area, lo_k, hi_k = mass[poc], poc, poc
    while area < 0.7 * mass.sum():
        down = mass[lo_k - 1] if lo_k > 0 else -1
        up = mass[hi_k + 1] if hi_k < len(mass) - 1 else -1
        if up >= down:
            hi_k += 1
            area += mass[hi_k]
        else:
            lo_k -= 1
            area += mass[lo_k]
    hvn = [mids[k] for k in range(len(mass)) if mass[k] >= 1.5 * mass.mean()
           and (k == 0 or mass[k] >= mass[k - 1]) and (k == len(mass) - 1 or mass[k] >= mass[k + 1])]
    return {"poc": mids[poc], "val": mids[lo_k], "vah": mids[hi_k], "hvn": hvn}


def span(label, lo, hi, rng):
    sup, res, base_s, base_r = defaultdict(list), defaultdict(list), [], []
    for i in range(LOOK, n - H):
        if not (lo <= d[i] <= hi) or v[i - LOOK + 1:i + 1].sum() <= 0:
            continue
        lv = levels(i)
        cands = [("POC", lv["poc"]), ("value area low", lv["val"]), ("value area high", lv["vah"])] + [("HVN", x) for x in lv["hvn"]]
        for name, x in cands:
            gap = (c[i] / x - 1) * 100
            if 0 <= gap <= 2:
                sup[name].append(bool((c[i + 1:i + H + 1] > x * 0.98).all()))
            if -2 <= gap < 0:
                res[name].append(bool((c[i + 1:i + H + 1] < x * 1.02).all()))
        base_s.append(bool((c[i + 1:i + H + 1] > c[i] / (1 + rng.uniform(0, 0.02)) * 0.98).all()))
        base_r.append(bool((c[i + 1:i + H + 1] < c[i] * (1 + rng.uniform(0, 0.02)) * 1.02).all()))
    cm.out(f"\n{label}: {len(base_s)} days; a level with no history held as support {np.mean(base_s) * 100:.0f}%, "
           f"as resistance {np.mean(base_r) * 100:.0f}%")
    edges = {}
    for name in ("POC", "value area low", "value area high", "HVN"):
        s, r = sup.get(name, []), res.get(name, [])
        es = np.mean(s) * 100 - np.mean(base_s) * 100 if s else np.nan
        er = np.mean(r) * 100 - np.mean(base_r) * 100 if r else np.nan
        edges[name] = (es, er, len(s), len(r))
        cm.out(f"   {name:16} support: {len(s):4} days, edge {es:+4.0f} pp | resistance: {len(r):4} days, edge {er:+4.0f} pp")
    return edges


def main():
    cm.out(f"tgju {d[0]} to {d[-1]}; the funds' value from {min(k for k in value if value[k] > 0)}")
    span("CHECK, October's first span 2019-06 to 2023-12 (October: VAL +6 / +7, VAH +11 / -11, POC -19 / -2)",
         date(2019, 6, 1), date(2023, 12, 31), np.random.default_rng(7))
    e = span("UNSEEN, 2017-12 to 2019-05", date(2017, 12, 1), date(2019, 5, 31), np.random.default_rng(7))
    es, er, ns, nr = e["value area low"]
    ok_s, ok_r = es >= 5, er >= 5
    cm.out(f"\nR11 verdict (value area low, +5 pp or more): support {es:+.0f} pp on {ns} days -> "
           f"{'replicates' if ok_s else 'does not replicate'}; resistance {er:+.0f} pp on {nr} days -> "
           f"{'replicates' if ok_r else 'does not replicate'}")


if __name__ == "__main__":
    main()
