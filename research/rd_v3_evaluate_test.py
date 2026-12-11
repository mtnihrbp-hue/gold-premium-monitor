"""Tests of rd_v3_evaluate.py on ledgers whose answer is known, and the dry run on v2's real lines.

1. A synthetic 18K series (true dates after 2025-08, so corrected() leaves it as is): volatility regimes and a few
   sharp falls, 950 trading rows from 2027-01-02, Fridays closed.
2. Three synthetic v3 ledgers, one line per row, judged as of 2029-06-01 (after both judgement dates):
   - PASS: X close to the realised volatility, H noisier; R3 high before falls, low otherwise; M0 the window's rate.
     Expected: V3-E1 PASS, V3-R3 PASS.
   - FAIL: X noisier than H; R3 = M0 plus noise. Expected: both FAIL.
   - LUCK: X as PASS; M0 badly placed (0.40) and R3 a constant near the realised rate. R3's Brier skill is large, but
     every shift of a constant scores the same. Expected: V3-E1 PASS, V3-R3 FAIL on luck with skill >= +2%.
   The same PASS ledger as of 2027-06-01 must print "too early" for both marks.
3. v2's 33 real lines (origin/forward-ledger, data/shadow_ledger_v2.jsonl) as of today: "too early, N of M lines".

    python research/rd_v3_evaluate_test.py
"""
import json
import math
import os
import subprocess
import sys
import tempfile
from datetime import date, timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_v3_evaluate as V    # noqa: E402


def series(rng):
    days, d = [], date(2027, 1, 2)
    while len(days) < 950:
        if d.weekday() != 4:
            days.append(d)
        d += timedelta(days=1)
    c, closes = 3.0e8, []
    for i in range(len(days)):
        sig = 0.006 if (i // 70) % 2 == 0 else 0.02
        ret = rng.normal(0, sig)
        if i % 160 == 120:
            ret -= 0.0                               # falls arrive as runs below
        if 120 <= i % 160 < 128:
            ret -= 0.02                              # an 8-day slide of about 15%
        c *= math.exp(ret)
        closes.append(c)
    return days, closes


def write_json(obj, suffix):
    f = tempfile.NamedTemporaryFile("w", suffix=suffix, delete=False, encoding="utf-8")
    if suffix == ".jsonl":
        f.write("\n".join(json.dumps(x) for x in obj) + "\n")
    else:
        json.dump(obj, f)
    f.close()
    return f.name


def ledger(kind, days, closes, rng):
    y1, y3, _ = V.outcomes(closes)
    rate = np.mean([v for v in y3 if v is not None])
    lines = []
    for i, d in enumerate(days[:-45]):
        t1 = y1[i] if y1[i] is not None else math.log(0.01)
        t3 = y3[i] if y3[i] is not None else 0
        if kind == "FAIL":
            X, H = t1 + rng.normal(0, 0.30), t1 + rng.normal(0, 0.10)
        else:
            X, H = t1 + rng.normal(0, 0.05), t1 + rng.normal(0, 0.30)
        if kind == "PASS":
            R3, M0 = (0.7 if t3 else 0.05) + rng.normal(0, 0.02), rate
        elif kind == "FAIL":
            R3, M0 = rate + rng.normal(0, 0.02), rate
        else:
            R3, M0 = rate, 0.40                      # a constant: its skill is the level's, never the timing's
        lines.append({"version": 3, "date": d.isoformat(), "g18": closes[i], "calm_daily_vol": math.exp(X),
                      "calm_har_daily_vol": math.exp(H), "calm_persist_daily_vol": math.exp(H),
                      "R3": float(np.clip(R3, 0, 1)), "M0": float(M0), "position": "hold gold",
                      "bands": {"vol": [X - 0.3, X + 0.3], "move": [-0.1, 0.1]},
                      "e8": {"state": "gold", "action": "hold", "entry": None}, "late": i % 50 == 7})
    return lines


def main():
    rng = np.random.default_rng(20261212)
    days, closes = series(rng)
    tg = write_json({"geram18": [{"date": d.isoformat(), "open": c, "high": c * 1.001, "low": c * 0.999, "close": c}
                                 for d, c in zip(days, closes)]}, ".json")
    expect = {"PASS": ("PASS", "PASS"), "FAIL": ("FAIL", "FAIL"), "LUCK": ("PASS", "FAIL")}
    ok = True
    for kind, (e1, r3) in expect.items():
        print(f"\n=== synthetic {kind}")
        path = write_json(ledger(kind, days, closes, rng), ".jsonl")
        res = V.evaluate(path, tg, date(2029, 6, 1))
        got = (res["V3-E1"]["status"], res["V3-R3"]["status"])
        good = got == (e1, r3)
        if kind == "LUCK":
            good = good and res["V3-R3"]["skill"] >= V.BAR_R3 and res["V3-R3"]["luck"] > V.LUCK
        print(f"--> expected {e1}/{r3}, got {got[0]}/{got[1]}: {'OK' if good else 'WRONG'}")
        ok &= good
        if kind == "PASS":
            print("\n=== synthetic PASS, as of 2027-06-01")
            res = V.evaluate(path, tg, date(2027, 6, 1))
            good = all(res[m]["status"] == "too early" for m in ("V3-E1", "V3-R3"))
            print(f"--> expected too early for both: {'OK' if good else 'WRONG'}")
            ok &= good
    print("\n=== v2's real lines, a dry run as of today")
    v2 = subprocess.run(["git", "show", "origin/forward-ledger:data/shadow_ledger_v2.jsonl"], capture_output=True,
                        text=True, encoding="utf-8", cwd=HERE).stdout
    path = write_json([json.loads(x) for x in v2.splitlines() if x.strip()], ".jsonl")
    res = V.evaluate(path, os.path.join(HERE, "data", "rd_dm", "tgju_prod_raw.json"), date.today())
    good = all(res[m]["status"] == "too early" for m in ("V3-E1", "V3-R3"))
    print(f"--> expected too early for both: {'OK' if good else 'WRONG'}")
    ok &= good
    print("\nALL OK" if ok else "\nFAILURES")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
