"""Q0: the tick rule checked against the quote rule (RD_ORDERFLOW.md section 3, H2, registered in 466052d).

On 40 sessions of each fund (every 50th session from 2019), TSETMC's full trades and its book (top five levels, every
change, to the second). The quote rule: a trade at or above the best ask is a buy, at or below the best bid a sell,
inside them the tick rule; the book as it stood at the end of the last second before the trade's (sensitivity: the
end of the trade's own second). Reported: the share of volume both rules sign alike; the correlation over the sample
days of the daily delta shares (quote rule, full-form tick rule, and the summarized form's tick rule of
rd_of_fetch_trades.py). Under 0.7 the tick-rule delta is a weak stand-in.

Each session's comparison is kept in research/data/rd_of/q0.json (resumable); the raw files are not kept.

    python research/rd_of_q0_quote_rule.py
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_common as cm  # noqa: E402
import rd_of_fetch_trades as ft  # noqa: E402
import rd_of_trades as tr  # noqa: E402

PATH = os.path.join(cm.OF, "q0.json")


def book_timeline(rows):
    """[(second, bid, ask)]: the best bid and ask at the end of each second with a change."""
    state, out = {}, []
    for x in sorted(rows, key=lambda x: (x["hEven"], x["refID"])):
        state[x["number"]] = (x["pMeDem"], x["pMeOf"])
        bid, ask = state.get(1, (0.0, 0.0))
        t = x["hEven"]
        if out and out[-1][0] == t:
            out[-1] = (t, bid, ask)
        else:
            out.append((t, bid, ask))
    return out


def compare(trades, book):
    trades = sorted((x for x in trades if not x.get("canceled")), key=lambda x: x["nTran"])
    tl = book_timeline(book)
    secs = np.array([t for t, _, _ in tl])
    res = {"vol": 0.0, "tick": [0.0, 0.0], "q_before": [0.0, 0.0], "q_same": [0.0, 0.0], "agree": 0.0, "both": 0.0,
           "at_ask": 0.0, "at_bid": 0.0, "inside": 0.0, "noquote": 0.0}
    sign, ref = 0, None
    for x in trades:
        p, q, t = float(x["pTran"]), float(x["qTitTran"]), x["hEven"]
        if ref is not None and p != ref:
            sign = 1 if p > ref else -1
        ref = p
        res["vol"] += q
        if sign > 0:
            res["tick"][0] += q
        elif sign < 0:
            res["tick"][1] += q
        for key, k in (("q_before", np.searchsorted(secs, t, side="left") - 1), ("q_same", np.searchsorted(secs, t, side="right") - 1)):
            if k < 0:
                if key == "q_before":
                    res["noquote"] += q
                continue
            _, bid, ask = tl[k]
            if ask > 0 and p >= ask:
                s = 1
                if key == "q_before":
                    res["at_ask"] += q
            elif bid > 0 and p <= bid:
                s = -1
                if key == "q_before":
                    res["at_bid"] += q
            else:
                s = sign
                if key == "q_before":
                    res["inside"] += q
            if s > 0:
                res[key][0] += q
            elif s < 0:
                res[key][1] += q
            if key == "q_before" and s != 0 and sign != 0:
                res["both"] += q
                res["agree"] += q * (s == sign)
    return res


def main():
    data = json.load(open(PATH, encoding="utf-8")) if os.path.exists(PATH) else {}
    for ins, name in tr.FUNDS.items():
        days = [x for x in ft.session_days(ins) if x >= 20190101]
        sample = days[::50][:40]
        for day in sample:
            key = f"{ins}:{day}"
            if key in data:
                continue
            t = ft.get(f"Trade/GetTradeHistory/{ins}/{day}/false")
            b = ft.get(f"BestLimits/{ins}/{day}")
            if not t or not b:
                cm.out(f"  {name} {day}: not read")
                continue
            data[key] = compare(t.get("tradeHistory") or [], b.get("bestLimitsHistory") or [])
            ft.save(data, PATH)
            time.sleep(0.6)
        cm.out(f"{name}: {sum(1 for k in data if k.startswith(ins))} sample sessions compared")
    summ = {ins: dict(tr.sessions(ins)) for ins in tr.FUNDS}
    from datetime import date
    for ins, name in tr.FUNDS.items():
        rows = []
        for key, r in data.items():
            if not key.startswith(ins) or r["vol"] <= 0:
                continue
            dd = key.split(":")[1]
            x = date(int(dd[:4]), int(dd[4:6]), int(dd[6:]))
            share = lambda bs: (bs[0] - bs[1]) / (bs[0] + bs[1]) if bs[0] + bs[1] > 0 else np.nan
            s = summ[ins].get(x)
            rows.append((x, share(r["q_before"]), share(r["q_same"]), share(r["tick"]),
                         share((s["buy"], s["sell"])) if s else np.nan, r["agree"] / r["both"] if r["both"] else np.nan,
                         r["at_ask"] / r["vol"], r["at_bid"] / r["vol"], r["inside"] / r["vol"]))
        A = np.array([r[1:] for r in rows], float)
        cr = lambda i, j: np.corrcoef(A[np.isfinite(A[:, i]) & np.isfinite(A[:, j]), i], A[np.isfinite(A[:, i]) & np.isfinite(A[:, j]), j])[0, 1]
        cm.out(f"\n{name}: {len(rows)} sessions, {min(r[0] for r in rows)} to {max(r[0] for r in rows)}")
        cm.out(f"   volume at or above the best ask {np.nanmean(A[:, 5]):.0%}, at or below the best bid {np.nanmean(A[:, 6]):.0%}, "
               f"inside {np.nanmean(A[:, 7]):.0%}")
        cm.out(f"   the tick rule signs the volume as the quote rule does: {np.nanmean(A[:, 4]):.0%} (mean over sessions)")
        cm.out(f"   daily delta share, correlation over the sessions: quote rule against the full tick rule {cr(0, 2):+.2f}, "
               f"against the summarized tick rule (the study's) {cr(0, 3):+.2f}; full against summarized tick {cr(2, 3):+.2f}; "
               f"quote before against quote same second {cr(0, 1):+.2f}")
        v = cr(0, 3)
        cm.out(f"   Q0 verdict, {name}: {'the tick-rule delta stands in' if v >= 0.7 else 'a WEAK stand-in (under 0.7)'}")


if __name__ == "__main__":
    main()
