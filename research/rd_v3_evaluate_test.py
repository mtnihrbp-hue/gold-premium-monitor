"""Tests of rd_v3_evaluate.py on ledgers whose answer is known, and the dry run on v2's real lines.

1. A synthetic 18K series (true dates after 2025-08, so corrected() leaves it as is): volatility regimes and a few
   sharp falls, 950 trading rows from 2027-01-02, Fridays closed.
2. Synthetic v3 ledgers, one line per row, each line committed at 02:34 UTC the day after its date (on time, as v2's
   lines are) unless stated; judged as of 2029-06-01 (after both judgement dates):
   - PASS: X close to the realised volatility, H noisier; R3 high before falls, low otherwise; M0 the window's rate.
     Every 50th line is committed two days late. Three lines test the rule's edge: one committed at the deadline
     exactly (date + 1, 20:30:00 UTC; on time), one a second after it (late), one with no commit record (late).
     Expected: V3-E1 PASS, V3-R3 PASS, 20 late lines.
   - FAIL: X noisier than H; R3 = M0 plus noise. Expected: both FAIL.
   - LUCK: X as PASS; M0 badly placed (0.40) and R3 a constant near the realised rate. R3's Brier skill is large, but
     every shift of a constant scores the same. Expected: V3-E1 PASS, V3-R3 FAIL on luck with skill >= +2%.
   - LATE: the on-time lines (one in five) carry FAIL's forecasts, the late ones PASS's. Expected: the verdict
     FAIL/FAIL, whatever the late lines show beside it.
   The same PASS ledger as of 2027-06-01 must print "too early" for both marks.
3. v2's 33 real lines and their commit times (origin/forward-ledger, data/shadow_ledger_v2.jsonl, read with git) as
   of today: "too early, N of M lines". The late count is checked against one made another way: from the commit
   subjects ("The forward test's line for DATE, version 2") and their committer times.

    python research/rd_v3_evaluate_test.py
"""
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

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


def utc(d, h, m, s=0):
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=timezone.utc)


def ledger(kind, days, closes, rng):
    y1, y3, _ = V.outcomes(closes)
    rate = np.mean([v for v in y3 if v is not None])
    lines, committed = [], {}
    for i, d in enumerate(days[:-45]):
        t1 = y1[i] if y1[i] is not None else math.log(0.01)
        t3 = y3[i] if y3[i] is not None else 0
        late = (i % 5 != 0) if kind == "LATE" else (i % 50 == 7)
        bad = kind == "FAIL" or (kind == "LATE" and not late)
        if bad:
            X, H = t1 + rng.normal(0, 0.30), t1 + rng.normal(0, 0.10)
            R3, M0 = rate + rng.normal(0, 0.02), rate
        else:
            X, H = t1 + rng.normal(0, 0.05), t1 + rng.normal(0, 0.30)
            if kind == "LUCK":
                R3, M0 = rate, 0.40                  # a constant: its skill is the level's, never the timing's
            else:
                R3, M0 = (0.7 if t3 else 0.05) + rng.normal(0, 0.02), rate
        lines.append({"version": 3, "date": d.isoformat(), "g18": closes[i], "calm_daily_vol": math.exp(X),
                      "calm_har_daily_vol": math.exp(H), "calm_persist_daily_vol": math.exp(H),
                      "R3": float(np.clip(R3, 0, 1)), "M0": float(M0), "position": "hold gold",
                      "bands": {"vol": [X - 0.3, X + 0.3], "move": [-0.1, 0.1]},
                      "e8": {"state": "gold", "action": "hold", "entry": None}})
        committed[d.isoformat()] = (utc(d + timedelta(days=3), 2, 34) if late else utc(d + timedelta(days=1), 2, 34)).isoformat()
        if kind == "PASS" and i == 10:
            committed[d.isoformat()] = utc(d + timedelta(days=1), 20, 30, 1).isoformat()     # a second late
        if kind == "PASS" and i == 11:
            committed[d.isoformat()] = utc(d + timedelta(days=1), 20, 30, 0).isoformat()     # at the deadline: on time
        if kind == "PASS" and i == 12:
            del committed[d.isoformat()]                                                       # no record: late
    return lines, committed


def main():
    rng = np.random.default_rng(20261212)
    days, closes = series(rng)
    tg = write_json({"geram18": [{"date": d.isoformat(), "open": c, "high": c * 1.001, "low": c * 0.999, "close": c}
                                 for d, c in zip(days, closes)]}, ".json")
    ok = True
    good = V.deadline(date(2027, 1, 2)) == utc(date(2027, 1, 3), 20, 30)
    print(f"deadline of 2027-01-02 is 2027-01-03 20:30 UTC: {'OK' if good else 'WRONG'}")
    ok &= good
    expect = {"PASS": ("PASS", "PASS"), "FAIL": ("FAIL", "FAIL"), "LUCK": ("PASS", "FAIL"), "LATE": ("FAIL", "FAIL")}
    for kind, (e1, r3) in expect.items():
        print(f"\n=== synthetic {kind}")
        lines, committed = ledger(kind, days, closes, rng)
        path = write_json(lines, ".jsonl")
        res = V.evaluate(path, committed, tg, date(2029, 6, 1))
        got = (res["V3-E1"]["status"], res["V3-R3"]["status"])
        good = got == (e1, r3)
        if kind == "LUCK":
            good = good and res["V3-R3"]["skill"] >= V.BAR_R3 and res["V3-R3"]["luck"] > V.LUCK
        if kind == "PASS":
            good = good and res["late"] == 20
        print(f"--> expected {e1}/{r3}, got {got[0]}/{got[1]}" + (f", late {res['late']} (expected 20)" if kind == "PASS" else "")
              + f": {'OK' if good else 'WRONG'}")
        ok &= good
        if kind == "PASS":
            print("\n=== synthetic PASS, as of 2027-06-01")
            res = V.evaluate(path, committed, tg, date(2027, 6, 1))
            good = all(res[m]["status"] == "too early" for m in ("V3-E1", "V3-R3"))
            print(f"--> expected too early for both: {'OK' if good else 'WRONG'}")
            ok &= good
    print("\n=== v2's real lines and their commit times, a dry run as of today")
    text, committed = V.ledger_from_git("origin/forward-ledger", "data/shadow_ledger_v2.jsonl")
    res = V.evaluate(text, committed, os.path.join(HERE, "data", "rd_dm", "tgju_prod_raw.json"), date.today())
    log = subprocess.run(["git", "log", "--format=%ct %s", "origin/forward-ledger"], capture_output=True, text=True,
                         encoding="utf-8", cwd=HERE, check=True).stdout
    by_subject = {}
    for row in log.splitlines():
        m = re.match(r"(\d+) The forward test's line for (\d{4}-\d\d-\d\d), version 2", row)
        if m:
            t = datetime.fromtimestamp(int(m.group(1)), timezone.utc)
            by_subject[m.group(2)] = min(t, by_subject.get(m.group(2), t))
    dates_v2 = [x["date"] for x in V.read_ledger(text=text)]
    late_v2 = sum(1 for d in dates_v2 if d not in by_subject or by_subject[d] > V.deadline(date.fromisoformat(d)))
    good = all(res[m]["status"] == "too early" for m in ("V3-E1", "V3-R3")) and res["late"] == late_v2
    print(f"--> expected too early for both, late {late_v2} (from the commit subjects), got late {res['late']}:"
          f" {'OK' if good else 'WRONG'}")
    ok &= good
    print("\nALL OK" if ok else "\nFAILURES")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
