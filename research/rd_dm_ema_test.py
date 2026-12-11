"""The chart's "20D EMA touch" (caluclator/patterns.shown: the EMA20 test is always marked, "after it the next month
ran a little stronger", SP_D_HANDOFF.md 37.4), remeasured on aligned dates, rules unchanged (rd_patterns.ema_tests).

37.4's printed form (rd_patterns.measure): per era, the median close 20 trading days after the test against the
median of all days of the era: 2014-2020 +1.85% against +1.43% (95), 2021-2026 +4.66% against +3.62% (72).

Three series, as rd_dm_pattern_record.py (RD_ORDERFLOW 6.8):
- OLD: production's fetch as 37.4 built it, cut before 2026-10-16 -> must reproduce 37.4's figures;
- CLEANED: the same with rd_dm_tgju_dates.corrected (fillers out, true dates), the same cut;
- PROD: research's one series (RD_ORDERFLOW 6.9, tgju_prod_corrected.json), to 2026-12-10.

Added, not in 37.4: a fairer control (the uptrend days the test is drawn from, the same rule without the touch),
the share higher, and luck: the share of 5,000 draws of n uptrend days of the era whose median is at least the
tests' median. Output: data/rd_dm/ema_test.txt.

    python research/rd_dm_ema_test.py
"""
import json
import os
import sys
from datetime import date

import numpy as np
import talib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(DATA, "rd_dm", "ema_test.txt")
sys.stdout.reconfigure(encoding="utf-8")

import rd_patterns as P                       # noqa: E402
import rd_dm_pattern_record as R             # noqa: E402
import rd_dm_tgju_dates as T                 # noqa: E402

ERAS = ("2014-2020", "2021-2026")
DRAWS = 5000


def uptrend_days(c):
    e20, e50 = talib.EMA(c, 20), talib.EMA(c, 50)
    return {i for i in range(55, len(c)) if e20[i] > e50[i] and e20[i] > e20[i - 5] and e50[i] > e50[i - 5]}


def measure(d, h, l, c, rng):
    fwd = np.full(len(c), np.nan)
    fwd[:-P.HORIZON] = (c[P.HORIZON:] / c[:-P.HORIZON] - 1) * 100
    tests = [k for (k, *_rest) in P.ema_tests(h, l, c)]
    up = uptrend_days(c)
    rows = {}
    for era in ERAS:
        all_i = [i for i in range(len(c)) if d[i].year >= 2014 and P.era_of(d[i]) == era and np.isfinite(fwd[i])]
        up_i = [i for i in all_i if i in up]
        t_i = [k for k in tests if d[k].year >= 2014 and P.era_of(d[k]) == era and np.isfinite(fwd[k])]
        t, a, u = fwd[t_i], fwd[all_i], fwd[up_i]
        med = np.median(t)
        draws = np.median(rng.choice(u, size=(DRAWS, len(t_i)), replace=True), axis=1)
        rows[era] = {"n": len(t_i), "test": med, "all": np.median(a), "up": np.median(u), "n_up": len(up_i),
                     "higher": np.mean(t > 0) * 100, "higher_all": np.mean(a > 0) * 100,
                     "higher_up": np.mean(u > 0) * 100, "luck": np.mean(draws >= med) * 100}
    return rows


def main():
    rng = np.random.default_rng(20261211)
    candles = json.load(open(R.CACHE, encoding="utf-8"))
    old = R.as_37_4(candles, R.RUN_DAY)
    cleaned = {date.fromisoformat(r["date"]): r
               for r in T.corrected("geram18", [dict(v, date=k.isoformat()) for k, v in old.items()])}
    prod = {date.fromisoformat(r["date"]): r
            for r in json.load(open(os.path.join(DATA, "rd_dm", "tgju_prod_corrected.json"), encoding="utf-8"))["geram18"]}
    lines = [__doc__.strip().splitlines()[0], "",
             "per era: n tests | median next 20d: tests / all days / uptrend days | higher: tests / all / uptrend | luck"]
    for name, seen in (("OLD", old), ("CLEANED", cleaned), ("PROD", prod)):
        days = sorted(seen)
        lines.append(f"{name}: {len(days)} days, {days[0]} to {days[-1]}")
        for era, r in measure(*R.series(seen), rng).items():
            lines.append(f"  {era}: n {r['n']:>3} | {r['test']:+5.2f} / {r['all']:+5.2f} / {r['up']:+5.2f}% "
                         f"(uptrend days {r['n_up']}) | {r['higher']:.0f} / {r['higher_all']:.0f} / {r['higher_up']:.0f}% "
                         f"| {r['luck']:.1f}%")
    text = "\n".join(lines)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
