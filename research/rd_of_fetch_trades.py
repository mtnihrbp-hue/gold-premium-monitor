"""Order flow R&D: every trade of Ayyar and Tala, condensed as it arrives (RD_ORDERFLOW.md, data).

TSETMC's Trade/GetTradeHistory/{ins}/{day}/true (the summarized form: consecutive fills of one order at one price and
second merged; about a quarter of the full form's bytes), for every session TSETMC lists for the fund. TSE trades carry
no aggressor side, so each trade is signed by the tick rule: above the last different price a buy, below it a sell,
at the same price the sign before it. The day's first trades are signed against the previous session's last price.

Kept per session (research/data/rd_of/trades_{ins}.json, git-ignored; resumable):
  day      [open, high, low, close, volume, value, trades, buy volume, sell volume, unsigned volume, first hEven,
            last hEven]
  minutes  [[HHMM, close, volume, buy volume, sell volume], ...]
  ladder   {bin: [buy volume, sell volume]}, bin = round(ln(price) / ln(1.001)): 0.1% price steps
  big      [buy value, sell value] of trades of 10B rial (1B toman) and more

    python research/rd_of_fetch_trades.py [ins ...]
"""
import json
import math
import os
import sys
import time
from collections import defaultdict
from datetime import date, timedelta

import requests

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_stop as stop  # noqa: E402
OUT = os.path.join(HERE, "data", "rd_of")
os.makedirs(OUT, exist_ok=True)
B = "https://cdn.tsetmc.com/api"
S = requests.Session()
S.trust_env = False                     # TSETMC direct
S.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
FUNDS = {"34144395039913458": "Ayyar", "46700660505281786": "Tala"}
BIG = 1e10
LN_STEP = math.log(1.001)
RECENT = int((date.today() - timedelta(days=21)).strftime("%Y%m%d"))   # an empty day after this is not archived yet


def get(path, timeout=120):
    for attempt in range(6):
        try:
            r = S.get(f"{B}/{path}", timeout=(8, timeout))
            if r.status_code == 200:
                return r.json()
            if r.status_code in (400, 404):
                return None
        except Exception:  # noqa: BLE001
            pass
        if stop.nap((1, 1, 2, 3, 5, 0)[attempt]):     # TSETMC's 502s are instant and pass a second later
            return False                               # the stop flag: this day is not recorded
    return False                        # failed: not recorded, asked again on the next run


def save(data, path):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(path + ".tmp", path)                    # a stop mid-write leaves the last checkpoint whole


def session_days(ins):
    j = get(f"ClosingPrice/GetClosingPriceDailyList/{ins}/0") or {}
    return sorted(int(p["dEven"]) for p in j.get("closingPriceDaily", []) if p.get("qTotTran5J", 0) > 0)


def condense(rows, last_price):
    rows = sorted((x for x in rows if not x.get("canceled")), key=lambda x: x["nTran"])
    if not rows:
        return None, last_price
    sign, ref = 0, last_price
    o = rows[0]["pTran"]
    h = lo = o
    vol = val = buy = sell = unsigned = big_b = big_s = 0.0
    minutes, ladder = {}, defaultdict(lambda: [0.0, 0.0])
    for x in rows:
        p, q = float(x["pTran"]), float(x["qTitTran"])
        if ref is not None and p != ref:
            sign = 1 if p > ref else -1
        if ref is None or p != ref:
            ref = p
        h, lo = max(h, p), min(lo, p)
        vol += q
        val += p * q
        m = x["hEven"] // 100
        bar = minutes.setdefault(m, [m, p, 0.0, 0.0, 0.0])
        bar[1] = p
        bar[2] += q
        k = round(math.log(p) / LN_STEP)
        if sign > 0:
            buy += q
            bar[3] += q
            ladder[k][0] += q
            if p * q >= BIG:
                big_b += p * q
        elif sign < 0:
            sell += q
            bar[4] += q
            ladder[k][1] += q
            if p * q >= BIG:
                big_s += p * q
        else:
            unsigned += q
    c = rows[-1]["pTran"]
    rec = {"day": [o, h, lo, c, vol, val, len(rows), buy, sell, unsigned, rows[0]["hEven"], rows[-1]["hEven"]],
           "minutes": [minutes[k] for k in sorted(minutes)], "ladder": {str(k): v for k, v in ladder.items()},
           "big": [big_b, big_s]}
    return rec, c


def main(codes, first=0, last=99999999, part=""):
    t0 = time.time()
    for ins in codes:
        if stop.requested():
            stop.stopped(f"{FUNDS.get(ins, ins)} before its first session")
        path = os.path.join(OUT, f"trades_{ins}{part}.json")
        data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"fund": FUNDS.get(ins, ins), "days": {}}
        days = [x for x in session_days(ins) if first <= x <= last]
        print(f"{FUNDS.get(ins, ins)}: {len(days)} sessions, {len(data['days'])} already", flush=True)
        fetched = 0
        for sweep in range(3):                         # days that failed are asked again, up to two more passes
            last_price, failed = None, 0
            for day in days:
                key = str(day)
                if key in data["days"]:
                    rec = data["days"][key]
                    if rec:
                        last_price = rec["day"][3]
                    continue
                if stop.requested():
                    save(data, path)
                    stop.stopped(f"{FUNDS.get(ins, ins)} {day}")
                j = get(f"Trade/GetTradeHistory/{ins}/{day}/true")
                if stop.requested():                   # the unit in hand is kept only if it was read whole
                    if j not in (False, None):
                        rec, _ = condense((j or {}).get("tradeHistory") or [], last_price)
                        if rec is not None:
                            data["days"][key] = rec
                    save(data, path)
                    stop.stopped(f"{FUNDS.get(ins, ins)} {day}")
                if j is False:
                    failed += 1
                    last_price = None              # the tick rule's first reference is lost across the gap
                    continue
                rows = (j or {}).get("tradeHistory") or []
                rec, last_price = condense(rows, last_price)
                if rec is None and day >= RECENT:
                    continue                # a recent day not archived yet: asked again next run
                data["days"][key] = rec
                fetched += 1
                if fetched % 25 == 0:
                    save(data, path)
                    print(f"  {FUNDS.get(ins, ins)} {day}: {len(data['days'])}/{len(days)}  {time.time() - t0:.0f}s", flush=True)
                stop.nap(0.4)
            save(data, path)
            print(f"{FUNDS.get(ins, ins)}: pass {sweep + 1} done, {len(data['days'])} sessions, {failed} failed", flush=True)
            if not failed:
                break
    print(f"all done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    # python rd_of_fetch_trades.py [ins] [--from YYYYMMDD] [--to YYYYMMDD] [--part _b]: a range in its own file, so two
    # processes can share a fund; a range's first session is signed from its first tick (no earlier price).
    a = sys.argv[1:]
    opt = {k: a[a.index(k) + 1] for k in ("--from", "--to", "--part") if k in a}
    codes = [x for x in a if x.isdigit() and x not in opt.values()] or list(FUNDS)
    main(codes, int(opt.get("--from", 0)), int(opt.get("--to", 99999999)), opt.get("--part", ""))
