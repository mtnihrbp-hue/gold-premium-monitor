"""The verified raw record (rd_of_fetch_raw.py, checked by rd_of_verify_raw.py) condensed per session, with the delta
signed by the QUOTE rule (RD_ORDERFLOW.md 6.6: the method change from the registered tick rule, made before any H2/H4
result, at the owner's demand for accuracy).

Each trade (cancelled ones left out, de-duplicated by trade number) is signed against the book as it stood at the end of
the last second before the trade's second: at or above the best ask a buy, at or below the best bid a sell, inside the
spread the tick rule. The share of volume whose second also held a book change (so the order of the two inside that
second is unknown) is kept as `same_second`; the share signed at the touch with the book of the trade's own second
instead is kept as `agree_same`. The tick rule's sign is kept beside it, for Q0 on the full record.

Writes research/data/rd_of/quote_{ins}.json: {day: {"day": [o, h, l, c, vol, val, n, buy, sell, inside, first hEven,
last hEven], "tick": [buy, sell], "agree": share of volume both rules sign alike, "same_second": share,
"agree_same": share, "minutes": [[HHMM, close, vol, buy, sell]], "ladder": {bin: [buy, sell]}, "big": [buy, sell]}}
(same layout as rd_of_fetch_trades.py, so rd_of_trades.py reads either). Only sessions whose trades and book both
passed verification (verified.json) are condensed; the tick rule's first reference is the previous session's close only
when that session is the one just before. Resumable; checks the stop flag per session.

    python research/rd_of_condense_raw.py
"""
import gzip
import json
import math
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_fetch_raw as fr  # noqa: E402
import rd_of_stop as stop  # noqa: E402

OF = os.path.join(HERE, "data", "rd_of")
BIG, LN_STEP = 1e10, math.log(1.001)


def load(path, key):
    with gzip.open(path, "rb") as f:
        return json.loads(f.read()).get(key) or []


def timeline(book):
    state, out = {}, []
    for x in sorted(book, key=lambda x: (x["hEven"], x["refID"])):
        state[x["number"]] = (x["pMeDem"], x["pMeOf"])
        bid, ask = state.get(1, (0.0, 0.0))
        if out and out[-1][0] == x["hEven"]:
            out[-1] = (x["hEven"], bid, ask)
        else:
            out.append((x["hEven"], bid, ask))
    return out


def condense(trades, book, prev_close):
    live = sorted({x["nTran"]: x for x in trades if not x.get("canceled")}.values(), key=lambda x: x["nTran"])
    tl = timeline(book)
    secs = np.array([t for t, _, _ in tl])
    changed = set(secs.tolist())
    o = live[0]["pTran"]
    h = lo = o
    vol = val = buy = sell = inside = tb = ts = agree = both = same = agree_same = 0.0
    big_b = big_s = 0.0
    minutes, ladder = {}, defaultdict(lambda: [0.0, 0.0])
    tick, ref = 0, prev_close

    def side(p, k, tick_sign):
        if k < 0:
            return tick_sign, True
        _, bid, ask = tl[k]
        if ask > 0 and p >= ask:
            return 1, False
        if bid > 0 and p <= bid:
            return -1, False
        return tick_sign, True

    for x in live:
        p, q, t = float(x["pTran"]), float(x["qTitTran"]), x["hEven"]
        if ref is not None and p != ref:
            tick = 1 if p > ref else -1
        ref = p
        s, was_inside = side(p, int(np.searchsorted(secs, t, side="left")) - 1, tick)
        s_same, _ = side(p, int(np.searchsorted(secs, t, side="right")) - 1, tick)
        h, lo = max(h, p), min(lo, p)
        vol += q
        val += p * q
        inside += q if was_inside else 0.0
        if t in changed:
            same += q
        agree_same += q * (s == s_same)
        if tick > 0:
            tb += q
        elif tick < 0:
            ts += q
        if s != 0 and tick != 0:
            both += q
            agree += q * (s == tick)
        m = t // 100
        bar = minutes.setdefault(m, [m, p, 0.0, 0.0, 0.0])
        bar[1] = p
        bar[2] += q
        k = round(math.log(p) / LN_STEP)
        if s > 0:
            buy += q
            bar[3] += q
            ladder[k][0] += q
            big_b += p * q if p * q >= BIG else 0.0
        elif s < 0:
            sell += q
            bar[4] += q
            ladder[k][1] += q
            big_s += p * q if p * q >= BIG else 0.0
    c = live[-1]["pTran"]
    return {"day": [o, h, lo, c, vol, val, len(live), buy, sell, inside, live[0]["hEven"], live[-1]["hEven"]],
            "tick": [tb, ts], "agree": agree / both if both else None, "same_second": same / vol,
            "agree_same": agree_same / vol, "minutes": [minutes[k] for k in sorted(minutes)],
            "ladder": {str(k): v for k, v in ladder.items()}, "big": [big_b, big_s]}, c


def main():
    for ins, name in fr.FUNDS.items():
        path = os.path.join(OF, f"quote_{ins}.json")
        data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"fund": name, "days": {}}
        d = os.path.join(fr.RAW, ins)
        ok = verified_sessions(d)
        for key in [k for k in data["days"] if int(k) not in ok]:      # a session condensed before it was verified
            del data["days"][key]
        days = sorted(ok)
        prev, n, last = None, 0, None
        for day in days:
            bf = os.path.join(d, f"{day}_book.json.gz")
            key = str(day)
            if last is not None and not consecutive(d, last, day):   # a session between them not verified: no tick carry
                prev = None
            last = day
            if key in data["days"]:
                prev = data["days"][key]["day"][3]
                continue
            if stop.requested():
                break
            rec, prev = condense(load(os.path.join(d, f"{day}_trades.json.gz"), "tradeHistory"),
                                 load(bf, "bestLimitsHistory"), prev)
            data["days"][key] = rec
            n += 1
            if n % 100 == 0:
                fr_save(data, path)
                print(f"  {name} {day}: {len(data['days'])} sessions", flush=True)
        fr_save(data, path)
        print(f"{name}: {len(data['days'])} sessions condensed", flush=True)
        if stop.requested():
            stop.stopped(f"condense {name}")


def verified_sessions(d):
    """The sessions whose trades AND book both passed rd_of_verify_raw.py (raw/{ins}/verified.json, "ok": true):
    only these are condensed (RD_ORDERFLOW.md 7.3, step 2)."""
    with open(os.path.join(d, "verified.json"), encoding="utf-8") as f:
        v = json.load(f)
    ok = lambda kind: {int(k[:8]) for k, x in v.items() if k.endswith("_" + kind) and x.get("ok")}  # noqa: E731
    return ok("trades") & ok("book")


def consecutive(d, a, b):
    """True when no trades file of any kind (kept, missing-as-.bad) lies between sessions a and b: the previous
    verified session is then the previous traded session, and its close may seed the tick rule."""
    if d not in _TRADE_DAYS:
        _TRADE_DAYS[d] = sorted({int(f[:8]) for f in os.listdir(d) if f[:8].isdigit() and "_trades" in f})
    return not any(a < x < b for x in _TRADE_DAYS[d])


_TRADE_DAYS = {}


def fr_save(data, path):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    main()
