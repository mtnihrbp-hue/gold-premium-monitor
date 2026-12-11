"""Q0 on the full verified record (RD_ORDERFLOW.md 6.6, item 2): the tick rule against the quote rule, every session
whose trades and book both passed verification (rd_of_condense_raw.py -> research/data/rd_of/quote_{ins}.json).

Per fund, overall and by year:
- the share of volume both rules sign alike (volume-weighted, over the trades both rules sign);
- the correlation over sessions of the daily delta share, (buy - sell) / (buy + sell), quote rule against tick rule.
  The registered bar: 0.7. Under it the tick-rule delta would have been a weak stand-in;
- the quote rule's footing: the share of volume signed inside the spread (by the tick rule), the share whose second
  also held a book change (the order inside that second unknown), and the share signed alike with the book of the
  trade's own second instead (the sensitivity).

-> research/data/rd_of/q0_full.txt
    python research/rd_of_q0_full.py
"""
import json
import os
import statistics as st
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OF = os.path.join(HERE, "data", "rd_of")
FUNDS = {"34144395039913458": "Ayyar", "46700660505281786": "Tala"}
sys.stdout.reconfigure(encoding="utf-8")
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def share(b, s):
    return (b - s) / (b + s) if b + s > 0 else None


def summarize(label, recs):
    q = [share(r["day"][7], r["day"][8]) for r in recs]
    t = [share(*r["tick"]) for r in recs]
    pairs = [(a, b) for a, b in zip(q, t) if a is not None and b is not None]
    corr = float(np.corrcoef(*zip(*pairs))[0, 1]) if len(pairs) > 2 else float("nan")
    vol = sum(r["day"][4] for r in recs)
    agree = [r["agree"] for r in recs if r["agree"] is not None]
    w_agree = sum(r["agree"] * r["day"][4] for r in recs if r["agree"] is not None) / \
        sum(r["day"][4] for r in recs if r["agree"] is not None)
    inside = sum(r["day"][9] for r in recs) / vol
    same = sum(r["same_second"] * r["day"][4] for r in recs) / vol
    agree_same = sum(r["agree_same"] * r["day"][4] for r in recs) / vol
    sign_same = sum(1 for a, b in pairs if (a > 0) == (b > 0)) / len(pairs)
    out(f"   {label:6s} {len(recs):5d} sessions | alike {w_agree:6.1%} (median session {st.median(agree):6.1%}) | "
        f"delta corr {corr:+.3f}, same sign {sign_same:5.1%} | inside {inside:5.1%} | book changed in the "
        f"second {same:5.1%} | alike with that second's book {agree_same:6.1%}")
    return corr


def main():
    verdicts = {}
    for ins, name in FUNDS.items():
        with open(os.path.join(OF, f"quote_{ins}.json"), encoding="utf-8") as f:
            days = json.load(f)["days"]
        recs = [days[k] for k in sorted(days) if days[k]["day"][4] > 0]
        keys = [k for k in sorted(days) if days[k]["day"][4] > 0]
        out(f"\n{name}: {len(recs)} verified sessions, {keys[0]} to {keys[-1]}")
        c = summarize("all", recs)
        by = defaultdict(list)
        for k, r in zip(keys, recs):
            by[k[:4]].append(r)
        for y in sorted(by):
            summarize(y, by[y])
        verdicts[name] = c
        out(f"   Q0, {name}: delta share correlation {c:+.3f} -> "
            f"{'the tick rule could have stood in (0.7 or more)' if c >= 0.7 else 'the tick rule is a WEAK stand-in (under 0.7)'}")
    with open(os.path.join(OF, "q0_full.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
