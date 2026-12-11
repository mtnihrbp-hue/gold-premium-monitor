"""The condensed trades of Ayyar and Tala as per-session records sorted by day. Imported by the rd_of_* studies.

Since 6.6 the source is the verified full record signed by the quote rule (rd_of_condense_raw.py,
research/data/rd_of/quote_{ins}.json). The summarized list (rd_of_fetch_trades.py, trades_{ins}*.json) is incomplete
(6.5) and is read only with RD_OF_SOURCE=summary. "uns" is then the volume signed inside the spread (by the tick
rule), not the unsigned volume; no study reads it."""
import json
import math
import os
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OF = os.path.join(HERE, "data", "rd_of")
FUNDS = {"34144395039913458": "Ayyar", "46700660505281786": "Tala"}
LN_STEP = math.log(1.001)


def sessions(ins):
    """[(date, rec)] with rec = {"o","h","l","c","vol","val","n","buy","sell","uns","minutes","ladder","big"}."""
    import glob
    days = {}
    if os.environ.get("RD_OF_SOURCE") == "summary":
        for p in sorted(glob.glob(os.path.join(OF, f"trades_{ins}*.json"))):   # the fetch's parts, one per date range
            days.update({k: v for k, v in json.load(open(p, encoding="utf-8"))["days"].items() if v})
    else:
        with open(os.path.join(OF, f"quote_{ins}.json"), encoding="utf-8") as f:
            days = {k: v for k, v in json.load(f)["days"].items() if v}
    out = []
    for k in sorted(days):
        r = days[k]
        o, h, l, c, vol, val, n, buy, sell, uns = r["day"][:10]
        if vol <= 0:
            continue
        out.append((date(int(k[:4]), int(k[4:6]), int(k[6:])),
                    {"o": o, "h": h, "l": l, "c": c, "vol": vol, "val": val, "n": n, "buy": buy, "sell": sell, "uns": uns,
                     "minutes": r["minutes"], "ladder": {int(b): v for b, v in r["ladder"].items()}, "big": r["big"]}))
    return out


def bin_price(k):
    return math.exp(k * LN_STEP)


def value_area(prices, vols, bin_pct=0.25, share=0.70):
    """rd_fund_intraday.value_area, unchanged: (POC, value-area low, value-area high)."""
    lo, hi = np.log(min(prices)), np.log(max(prices))
    step = np.log1p(bin_pct / 100)
    edges = np.arange(lo, hi + step, step)
    if len(edges) < 2:
        p = prices[0]
        return p, p, p
    k = np.clip(np.searchsorted(edges, np.log(prices)) - 1, 0, len(edges) - 2)
    mass = np.bincount(k, weights=vols, minlength=len(edges) - 1)
    poc = int(np.argmax(mass))
    a = b = poc
    total, got = mass.sum(), mass[poc]
    while got < share * total:
        up = mass[b + 1] if b + 1 < len(mass) else -1
        dn = mass[a - 1] if a > 0 else -1
        if up >= dn:
            b += 1
            got += mass[b]
        else:
            a -= 1
            got += mass[a]
    mid = lambda j: float(np.exp((edges[j] + edges[j + 1]) / 2))
    return mid(poc), mid(a), mid(b)
