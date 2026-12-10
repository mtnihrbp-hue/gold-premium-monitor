"""The pulse's pattern record (caluclator/patterns.RECORD, FLAG_RECORD = (14, 19, 45); SP_D_HANDOFF.md 37.4),
remeasured on the cleaned 18K series, the rules unchanged.

37.4 ran rd_patterns.py and rd_patterns_control.py on a pickle built by production's own collector:
collector.tgju.fetch_daily_candles("geram18") paged from the start (asc), INVALID candles out (validation.data.
classify_daily_candle), the first copy of each date kept, days before the run day (2026-10-16). This script:

1. fetches the same history the same way (tgju direct, read only), cached to research/data/rd_dm/tgju_prod_18k.json;
2. compares its closes with the two research fetches (tgju_more.json, tgju_history.json) on every common label;
3. OLD: the series as 37.4 built it, cut before 2026-10-16 -> must reproduce RECORD;
4. CLEANED: the same fetch with rd_dm_tgju_dates.corrected (fillers out, true dates), the same cut;
5. prints RECORD's form per pattern: (reached first, counted, the control's rate in 100), and both eras.

    python research/rd_dm_pattern_record.py [--refetch]
"""
import json
import os
import sys
from collections import defaultdict
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
DATA = os.path.join(HERE, "data")
CACHE = os.path.join(DATA, "rd_dm", "tgju_prod_18k.json")
RUN_DAY = date(2026, 10, 16)
sys.stdout.reconfigure(encoding="utf-8")

import rd_patterns as P                       # noqa: E402
from rd_patterns_control import hit          # noqa: E402
import rd_dm_tgju_dates as T                 # noqa: E402

RECORD = {"FLAG": (14, 19, 45), "RANGE BREAKOUT": (30, 39, 70), "RANGE BREAKDOWN": (12, 22, 44),
          "DOUBLE BOTTOM": (19, 24, 69), "DOUBLE TOP": (3, 12, 33), "RISING WEDGE": (2, 41, 8),
          "FALLING WEDGE": (4, 17, 39)}       # src/caluclator/patterns.py, as printed in production


def fetch():
    import requests
    _get = requests.get

    def get(*a, **k):                         # tgju directly, not through Windows' proxy setting
        s = requests.Session()
        s.trust_env = False
        return s.get(*a, **k)
    requests.get = get
    from collector.tgju import fetch_daily_candles
    out, start = [], 0
    while True:
        rows = fetch_daily_candles("geram18", 1000, start=start, order="asc")
        out += rows
        if len(rows) < 1000:
            break
        start += 1000
    requests.get = _get
    tmp = CACHE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f)
    os.replace(tmp, CACHE)
    return out


def as_37_4(candles, cut):
    """37.4's own construction: INVALID out, the first copy of a date kept, days before the cut."""
    from validation.data import classify_daily_candle
    seen = {}
    for c in candles:
        dd = date.fromisoformat(c["date"])
        if dd >= cut or classify_daily_candle(c) == "INVALID" or dd in seen:
            continue
        seen[dd] = c
    return seen


def series(seen):
    days = sorted(seen)
    return (days, np.array([float(seen[x]["high"]) for x in days]), np.array([float(seen[x]["low"]) for x in days]),
            np.array([float(seen[x]["close"]) for x in days]))


def kind_key(kind):
    k = kind.upper()
    for tail in (" (UP)", " (DOWN)"):
        k = k.replace(tail, "")
    return k.strip()


def record(d, h, l, c):
    """rd_patterns_control.main's loop, unchanged, returning {kind: {era: [(own, ctrl)]}}."""
    sw = P.zigzag(c)
    rngs = P.ranges(c)
    events = P.breaks(c, rngs) + P.ema_tests(h, l, c) + P.swing_patterns(c, sw)
    days = {era: [i for i in range(len(c) - P.TARGET_DAYS) if d[i].year >= 2014 and P.era_of(d[i]) == era]
            for era in ("2014-2020", "2021-2026")}
    rows = defaultdict(lambda: defaultdict(list))
    for (k, kind, level, target, stop, _) in events:
        if target is None or stop is None or d[k].year < 2014 or k + P.TARGET_DAYS >= len(c):
            continue
        up = target > c[k]
        t_pct, s_pct = abs(target / c[k] - 1), abs(stop / c[k] - 1)
        if not up:
            own = any(c[j] <= target for j in range(k + 1, k + P.TARGET_DAYS + 1)
                      if not any(c[x] >= stop for x in range(k + 1, j + 1)))
            ctrl = np.mean([not hit(c, i, s_pct, t_pct) and any(c[j] <= c[i] * (1 - t_pct) for j in range(i + 1, i + P.TARGET_DAYS + 1))
                            for i in days[P.era_of(d[k])][::5]])
        else:
            own = hit(c, k, t_pct, s_pct)
            ctrl = np.mean([hit(c, i, t_pct, s_pct) for i in days[P.era_of(d[k])][::5]])
        rows[kind][P.era_of(d[k])].append((bool(own), float(ctrl), d[k]))
    return rows


def summary(rows):
    out = {}
    for kind, eras in rows.items():
        allr = [x for era in eras.values() for x in era]
        out[kind] = {"all": (sum(x[0] for x in allr), len(allr), round(100 * np.mean([x[1] for x in allr]))),
                     **{era: (sum(x[0] for x in r), len(r), round(100 * np.mean([x[1] for x in r])) if r else None)
                        for era, r in eras.items()}}
    return out


def main():
    candles = fetch() if ("--refetch" in sys.argv or not os.path.exists(CACHE)) else json.load(open(CACHE, encoding="utf-8"))
    print(f"production's fetch of geram18: {len(candles)} rows, {candles[0]['date']} to {candles[-1]['date']}")

    # 2. the two research fetches against production's, on tgju's labels
    more = {r["date"]: r for r in T.load_tgju()["geram18"]}
    hist = json.load(open(os.path.join(DATA, "tgju_history.json"), encoding="utf-8"))
    hist = hist.get("geram18", hist) if isinstance(hist, dict) else hist
    hist = {r["date"]: r for r in hist} if isinstance(hist, list) else hist
    prod = {c["date"]: c for c in candles}
    for name, other in (("tgju_more.json", more), ("tgju_history.json", hist)):
        common = sorted(set(prod) & set(other))
        diff = [x for x in common if abs(float(prod[x]["close"]) - float(other[x]["close"])) > 0.5]
        hl = [x for x in common if any(abs(float(prod[x][k]) - float(other[x][k])) > 0.5 for k in ("high", "low"))]
        print(f"   against {name}: {len(common)} common labels, closes differ on {len(diff)}, highs or lows on {len(hl)}"
              + (f" (first {diff[:3]})" if diff else ""))

    # 3-4. OLD and CLEANED, the same cut
    old = as_37_4(candles, RUN_DAY)
    fixed = {}
    for r in T.corrected("geram18", [dict(v, date=k.isoformat()) for k, v in old.items()]):
        fixed[date.fromisoformat(r["date"])] = r
    dropped = len(old) - len(fixed)
    print(f"OLD: {len(old)} days {min(old)} to {max(old)}; CLEANED: {len(fixed)} days ({dropped} filler rows out), "
          f"{min(fixed)} to {max(fixed)}")
    res = {}
    for name, seen in (("OLD", old), ("CLEANED", fixed)):
        res[name] = summary(record(*series(seen)))
    # 5. side by side
    print("\nRECORD's form (reached first, counted, the control's rate in 100); eras 2014-2020 | 2021-2026")
    kinds = sorted(set(res["OLD"]) | set(res["CLEANED"]), key=kind_key)
    for kind in kinds:
        o, n = res["OLD"].get(kind), res["CLEANED"].get(kind)
        printed = RECORD.get(kind_key(kind))

        def fmt(s):
            if not s:
                return "none"
            eras = " | ".join(f"{s[e][0]}/{s[e][1]} vs {s[e][2]}" if e in s and s[e][1] else "-" for e in ("2014-2020", "2021-2026"))
            return f"{s['all']}  [{eras}]"
        print(f"{kind:<32} printed {str(printed) if printed else '-':<14} OLD {fmt(o):<42} CLEANED {fmt(n)}")
    out = os.path.join(DATA, "rd_dm", "pattern_record.json")
    with open(out + ".tmp", "w") as f:
        json.dump({k: {kk: {e: list(v) for e, v in vv.items()} for kk, vv in s.items()} for k, s in res.items()}, f, default=str)
    os.replace(out + ".tmp", out)


if __name__ == "__main__":
    main()
