"""R25: section 25's AMD and session-liquidity counts in the funds' sessions, re-tested on minute bars rebuilt from the
trades, on the spans October did not see (RD_ORDERFLOW.md section 3, registered in 466052d). rd_amd.py's rules,
unchanged: the first hour's range the accumulation, a break of one side by 0.1% the manipulation, a close beyond the
other side AMD, beyond the same side a continuation; against the same days with their minutes' moves shuffled (20
shuffles; 5 for the sweeps). Sessions with 90 or more minutes.

    python research/rd_of_r25_amd.py
"""
import os
import sys
from collections import defaultdict
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_common as cm  # noqa: E402
import rd_of_trades as tr  # noqa: E402

TOL = 0.001
# section 25: sweeps of yesterday's high 12.6 / 12.6 and of its low 12.8 / 13.2 on Ayyar (the mean of the two sides
# here), "Tala the same"
OCT = {"Ayyar": {"AMD": (1.3, 9.9), "continuation": (42.4, 53.0), "sweep": (12.7, 12.9)},
       "Tala": {"AMD": (2.3, 9.6), "continuation": (41.5, 55.3), "sweep": "about Ayyar's"}}


def classify(px, first_n):
    hi, lo = px[:first_n].max(), px[:first_n].min()
    rest = px[first_n:]
    up = np.flatnonzero(rest > hi * (1 + TOL))
    dn = np.flatnonzero(rest < lo * (1 - TOL))
    close = px[-1]
    if not len(up) and not len(dn):
        return "inside"
    first_up = up[0] if len(up) else 10 ** 9
    first_dn = dn[0] if len(dn) else 10 ** 9
    if first_up < first_dn:
        return "AMD down" if close < lo * (1 - TOL) else "continuation up" if close > hi * (1 + TOL) else "inside"
    return "AMD up" if close > hi * (1 + TOL) else "continuation down" if close < lo * (1 - TOL) else "inside"


def count(sessions, rng):
    real, shuf = defaultdict(int), defaultdict(float)
    sweeps, sweeps_s, prev, days = 0, 0.0, None, 0
    for x, r in sessions:
        bars = [b for b in r["minutes"] if b[2] > 0]
        if len(bars) < 90:
            prev = None
            continue
        px = np.array([b[1] for b in bars], float)
        m0 = (bars[0][0] // 100) * 60 + bars[0][0] % 100
        first_n = sum(1 for b in bars if (b[0] // 100) * 60 + b[0] % 100 < m0 + 60)
        k = classify(px, first_n)
        real[k] += 1
        days += 1
        ret = np.diff(np.log(px))
        for _ in range(20):
            sp = px[0] * np.exp(np.concatenate([[0], np.cumsum(rng.permutation(ret))]))
            shuf[classify(sp, first_n)] += 1 / 20
        if prev is not None:
            hi_p, lo_p = prev
            sweeps += (px.max() > hi_p and px[-1] < hi_p) + (px.min() < lo_p and px[-1] > lo_p)
            for _ in range(5):
                sp = px[0] * np.exp(np.concatenate([[0], np.cumsum(rng.permutation(ret))]))
                sweeps_s += ((sp.max() > hi_p and sp[-1] < hi_p) + (sp.min() < lo_p and sp[-1] > lo_p)) / 5
        prev = (px.max(), px.min())
    if not days:
        return None
    pct = lambda v: 100 * v / days
    return {"days": days, "AMD": (pct(real["AMD up"] + real["AMD down"]), pct(shuf["AMD up"] + shuf["AMD down"])),
            "continuation": (pct(real["continuation up"] + real["continuation down"]),
                             pct(shuf["continuation up"] + shuf["continuation down"])),
            "inside": (pct(real["inside"]), pct(shuf["inside"])), "sweep": (pct(sweeps) / 2, pct(sweeps_s) / 2)}


def main():
    rng = np.random.default_rng(31)
    for ins, name in tr.FUNDS.items():
        ss = tr.sessions(ins)
        spans = {"October's span, rebuilt (2023-10 to 2026-10-04)": [s for s in ss if date(2023, 10, 1) <= s[0] <= date(2026, 10, 4)],
                 "UNSEEN (2018-01 to 2023-09, 2026-10-05 on)": [s for s in ss if date(2018, 1, 1) <= s[0] <= date(2023, 9, 30)
                                                                 or s[0] >= date(2026, 10, 5)]}
        cm.out(f"\n{name}: October's figures, real / shuffled: AMD {OCT[name]['AMD']}, continuation {OCT[name]['continuation']}, "
               f"a sweep of yesterday's high or low (each side) {OCT[name]['sweep']}")
        res = None
        for lab, sub in spans.items():
            res = count(sub, rng)
            if res is None:
                cm.out(f"   {lab}: no session with 90 minutes")
                continue
            cm.out(f"   {lab}: {res['days']} sessions; AMD {res['AMD'][0]:.1f}% / {res['AMD'][1]:.1f}%; continuation "
                   f"{res['continuation'][0]:.1f}% / {res['continuation'][1]:.1f}%; inside the first hour {res['inside'][0]:.1f}% / "
                   f"{res['inside'][1]:.1f}%; sweep (each side) {res['sweep'][0]:.1f}% / {res['sweep'][1]:.1f}%")
        if res:
            a, c_, s = res["AMD"], res["continuation"], res["sweep"]
            cm.out(f"   R25 verdicts, {name}, unseen: AMD at half the shuffled rate or less: {'replicates' if a[0] <= a[1] / 2 else 'does not'};"
                   f" continuation 5 points under shuffled: {'replicates' if c_[0] <= c_[1] - 5 else 'does not'};"
                   f" sweeps within 2 points of shuffled: {'replicates' if abs(s[0] - s[1]) <= 2 else 'does not'}")


if __name__ == "__main__":
    main()
