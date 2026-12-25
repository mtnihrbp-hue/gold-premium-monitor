"""The rule that tells a closed bourse day from a traded one, checked against the record (SP_D_HANDOFF.md 130.17).

The rule (iran_node/node.py read_session, analysis/nightly.session_state): a day the funds traded has a trade count above
0 in TSETMC's daily closing record of at least one of the funds; a closed day has a count of 0, or no row at all.

Ground truth: the days of src/seed/gold_fund_daily.json, the funds' money flow, which exist for a session and for nothing
else (2017-07-30 to 2026-10-17). TSETMC answers Iranian addresses only, so this runs from an Iranian connection:

    python research/check_session_rule.py [first_day]       default 2024-02-01 (the funds' lists reach back to 2024-01-21)

For each sample (the one fund, the three the phone reads, five, every fund whose list covers the range) it counts the
misses both ways: a session judged closed, and a closed Saturday-to-Wednesday judged traded. Sends and writes nothing.
"""

import json
import os
import re
import sys
import time
from datetime import date, timedelta

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DAILY = "https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{code}/{days}"
HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 12; SM-G973F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Mobile Safari/537.36",
           "Accept": "application/json"}
FUND_DAYS = (5, 6, 0, 1, 2)


def funds():
    with open(os.path.join(HERE, "..", "iran_node", "node.py"), encoding="utf-8") as f:
        return re.findall(r'\("(\d{10,})", "', f.read())


def daily(code, days=900):
    for _ in range(3):
        try:
            r = requests.get(DAILY.format(code=code, days=days), headers=HEADERS, timeout=(5, 30))
            rows = r.json()["closingPriceDaily"]
            return {date(int(str(x["dEven"])[:4]), int(str(x["dEven"])[4:6]), int(str(x["dEven"])[6:])): x.get("zTotTran") or 0
                    for x in rows}
        except Exception:  # noqa: BLE001
            time.sleep(2)
    return None


def judge(sample, lists, day):
    covering = [c for c in sample if min(lists[c]) <= day]
    if not covering:
        return "unknown"
    return "traded" if any((lists[c].get(day) or 0) > 0 for c in covering) else "closed"


def main(first):
    with open(os.path.join(HERE, "..", "src", "seed", "gold_fund_daily.json"), encoding="utf-8") as f:
        seed = json.load(f)
    sessions = {date.fromisoformat(k) for k in seed["days"]}
    last = max(sessions)
    lists = {c: daily(c) for c in funds()}
    lists = {c: v for c, v in lists.items() if v}
    covering = [c for c in lists if min(lists[c]) <= first]
    days = [first + timedelta(k) for k in range((last - first).days + 1)]
    days = [d for d in days if d in sessions or d.weekday() in FUND_DAYS]
    print(f"{len(days)} days from {first} to {last}: {sum(d in sessions for d in days)} sessions, "
          f"{sum(d not in sessions for d in days)} closed Saturday-to-Wednesday days; {len(covering)} funds cover them")
    for name, sample in (("1 fund", covering[:1]), ("the phone's 3", covering[:3]), ("5 funds", covering[:5]), (f"all {len(covering)}", covering)):
        missed_session = [d for d in days if d in sessions and judge(sample, lists, d) != "traded"]
        missed_closed = [d for d in days if d not in sessions and judge(sample, lists, d) == "traded"]
        print(f"{name}: session judged closed {len(missed_session)} {missed_session[:10]}; "
              f"closed day judged traded {len(missed_closed)} {missed_closed[:10]}")
    closed = [d for d in days if d not in sessions]
    zero = sum(any(d in lists[c] for c in covering) for d in closed)
    print(f"closed days with a row of 0 trades in some list: {zero} of {len(closed)}; with no row at all: {len(closed) - zero}")


if __name__ == "__main__":
    main(date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2024, 2, 1))
