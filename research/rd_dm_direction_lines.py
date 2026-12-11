"""Direction's two printed records, remeasured on aligned dates (RD_DATA_MAP 9.4), rules unchanged.

1. LEVELS, `direction.LINE_HELD_PCT` (SP-D section 15, research/rd_chart_accuracy.py, its part 3): a horizontal
   line with no history at a fixed distance from the close of day i, sampled every 3rd trading day from 2014; held
   when every close of the next 10 trading days stays on its side, with TRENDLINE_TOLERANCE (0.5%).
2. WATCH, "After past breaks, 18K's next month was weaker than usual, by 1 to 6 points" (SP-D 35.11): separate
   breaks (the first close under the 50-day simple average after five closes above it), of 18K and of the dollar;
   18K's change over the next 20 trading days against all days, by era 2014-2023 / 2024-2026.

Series:
- OLD: tgju_history.json (tgju's labels, fillers in), as the originals read it, cut before 2026-10-16;
- CLEANED: the same with rd_dm_tgju_dates.corrected (fillers out, true dates), the same cut;
- PROD: research's one series (tgju_prod_corrected.json, RD_ORDERFLOW 6.9), to 2026-12-10.
Output: data/rd_dm/direction_lines.txt.
"""
import json
import os
import sys
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = os.path.join(HERE, "data")
OUT = os.path.join(DATA, "rd_dm", "direction_lines.txt")
CUT = date(2026, 10, 16)
TOL = 0.005                     # caluclator/technical.TRENDLINE_TOLERANCE
DISTS = (1, 2, 3, 5, 8, 10)
PRINTED = {"support": (60, 73, 81, 90, 95, 97), "resistance": (39, 49, 59, 74, 86, 90)}
LINES = []
sys.stdout.reconfigure(encoding="utf-8")

import rd_dm_tgju_dates as T    # noqa: E402


def out(s=""):
    print(s)
    LINES.append(s)


def held_table(c, d):
    n = len(c)
    first = next(i for i in range(n) if d[i] >= date(2014, 1, 1))
    res = {}
    for kind, sign in (("support", 1), ("resistance", -1)):
        row = []
        for dist in DISTS:
            hs = []
            for i in range(first, n - 10 - 1, 3):
                v = c[i] * (1 - sign * dist / 100)      # a support below, a resistance above
                hs.append(all(sign * (c[t] - v * (1 - sign * TOL)) >= 0 for t in range(i + 1, min(n - 1, i + 10) + 1)))
            row.append(round(np.mean(hs) * 100))
        res[kind] = tuple(row)
    return res


def sma(x, k=50):
    out_ = np.full(len(x), np.nan)
    cs = np.cumsum(np.insert(x, 0, 0.0))
    out_[k - 1:] = (cs[k:] - cs[:-k]) / k
    return out_


def breaks(x):
    s = sma(x)
    above = x > s
    return [i for i in range(55, len(x)) if not above[i] and all(above[i - 5:i]) and np.isfinite(s[i])]


def watch(dates, g, usd_by_date):
    n = len(g)
    fwd = np.full(n, np.nan)
    fwd[:-20] = (g[20:] / g[:-20] - 1) * 100
    era = lambda dd: "2014-2023" if dd.year <= 2023 else "2024-2026"
    rows = []
    # the dollar's breaks, on the dollar's own series, mapped to 18K's row of the same or the next date
    ud = sorted(usd_by_date)
    ux = np.array([usd_by_date[k] for k in ud])
    ub = [ud[i] for i in breaks(ux)]
    gi = {dd: i for i, dd in enumerate(dates)}
    for name, idx in (("18K under its 50-day", breaks(g)),
                      ("dollar under its 50-day", [next((gi[x] for x in dates if x >= b), None) for b in ub])):
        for e in ("2014-2023", "2024-2026"):
            ks = [k for k in idx if k is not None and dates[k].year >= 2014 and era(dates[k]) == e and np.isfinite(fwd[k])]
            alld = [i for i in range(n) if dates[i].year >= 2014 and era(dates[i]) == e and np.isfinite(fwd[i])]
            if not ks:
                continue
            rows.append((name, e, len(ks), np.median(fwd[ks]), np.mean(fwd[ks]), np.median(fwd[alld]), np.mean(fwd[alld]),
                         np.mean(fwd[ks] < 0) * 100))
    return rows


def series(kind):
    if kind == "OLD":
        h = json.load(open(os.path.join(DATA, "tgju_history.json"), encoding="utf-8"))
        g = [r for r in h["geram18"] if date.fromisoformat(r["date"]) < CUT]
        u = [r for r in h["price_dollar_rl"] if date.fromisoformat(r["date"]) < CUT]
    elif kind == "CLEANED":
        h = json.load(open(os.path.join(DATA, "tgju_history.json"), encoding="utf-8"))
        g = [r for r in T.corrected("geram18", h["geram18"]) if date.fromisoformat(r["date"]) < CUT]
        u = [r for r in T.corrected("price_dollar_rl", h["price_dollar_rl"]) if date.fromisoformat(r["date"]) < CUT]
    else:
        p = json.load(open(os.path.join(DATA, "rd_dm", "tgju_prod_corrected.json"), encoding="utf-8"))
        g, u = p["geram18"], p["price_dollar_rl"]
    seen = {}
    for r in g:
        seen.setdefault(date.fromisoformat(r["date"]), float(r["close"]))
    useen = {}
    for r in u:
        useen.setdefault(date.fromisoformat(r["date"]), float(r["close"]))
    ds = sorted(seen)
    return ds, np.array([seen[x] for x in ds]), useen


def main():
    out("1. LEVELS: a line at a fixed distance held 10 trading days, in 100; distances " + ", ".join(f"{x}%" for x in DISTS))
    for kind in ("support", "resistance"):
        out(f"   printed {kind:10s} {PRINTED[kind]}")
    wrows = {}
    for name in ("OLD", "CLEANED", "PROD"):
        ds, g, u = series(name)
        tab = held_table(g, ds)
        out(f"   {name:7s} {len(ds)} days {ds[0]} to {ds[-1]}")
        for kind in ("support", "resistance"):
            dl = [a - b for a, b in zip(tab[kind], PRINTED[kind])]
            out(f"      {kind:10s} {tab[kind]}  minus printed {tuple(dl)}")
        wrows[name] = watch(ds, g, u)
    out("\n2. WATCH: separate breaks; 18K's next 20 trading days: breaks' median / mean against all days' median / mean;"
        " share lower after")
    out("   35.11 printed: 18K 2014-2023 28, +0.1 vs +1.8, 50%; 2024-2026 5, +1.0 vs +6.9, 20%;"
        " dollar 2014-2023 35, +0.6 vs +1.8, 46%; 2024-2026 8, +4.4 vs +6.9, 12%")
    for name, rows in wrows.items():
        out(f"   {name}")
        for (b, e, k, md, mn, amd, amn, low) in rows:
            out(f"      {b:24s} {e}: {k:3d} breaks, {md:+5.1f} / {mn:+5.1f} against {amd:+5.1f} / {amn:+5.1f};"
                f" gap {md - amd:+5.1f} (median) {mn - amn:+5.1f} (mean); lower after {low:.0f}%")
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
