"""Track B: the 3-day line's chance (RD_ORDERFLOW.md section 5, registered in 7535d0b before this run).

B1  the chance of a higher close (3 tgju rows; the next fund week) from new inputs, E-12's rule, deciles
B2  R3 calibrated (Platt, isotonic), E-5's test, the reader's reliability bar, the independent cases
B3  the calm tercile x the dollar's 5 days: the descriptive table with Wilson intervals, and its walk-forward

    python research/rd_of_b_three_day.py [b3-measure-file.json]
The optional file adds Track A's passing daily measure as b3 ({date: value}).
"""
import json
import math
import os
import sys
from datetime import date, timedelta

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_common as cm  # noqa: E402

d, o, h, lo, c = cm.g18()
n = len(d)
sig = cm.calm_sigma(d)
higher, above, move = cm.three_day(c, sig)
panel = {r["date"]: r for r in cm.load_json(os.path.join("rd_dm", "panel_corrected.json") if cm.CORRECTED
                                            else "panel.json")["rows"]}
P = [panel.get(x.isoformat(), {}) for x in d]
usd = np.array([float(p["usd"]) if p.get("usd") else np.nan for p in P])
teth = np.array([float(p["tether"]) if p.get("tether") else np.nan for p in P])
gap = np.array([float(p["gap"]) if p.get("gap") is not None else np.nan for p in P])
ends3 = [d[i + 3] if i + 3 < n else None for i in range(n)]


def dollar_acceleration():
    """E-4's anchor 3 (rd_engine_drift.features): ln(usd_i / usd_i-250) - ln(usd_i / usd_i-749) x 250 / 749."""
    out = np.full(n, np.nan)
    for i in range(750, n):
        a, b, e = usd[i], usd[i - 250], usd[i - 749]
        if np.isfinite(a) and np.isfinite(b) and np.isfinite(e):
            out[i] = math.log(a / b) - math.log(a / e) * 250 / 749
    return out


def closed_zone_by_day(weeks):
    """The latest closed week's zone on each day: closed once its Wednesday and its last session are past."""
    z = np.full(n, np.nan)
    closed = sorted(((max(w["week"] + timedelta(days=4), w["sessions"][-1]), w["zone"]) for w in weeks if w["zone"] is not None))
    k = -1
    for i, x in enumerate(d):
        while k + 1 < len(closed) and closed[k + 1][0] <= x:
            k += 1
        if k >= 0:
            z[i] = closed[k][1]
    return z


def dummies(z):
    return np.column_stack([np.where(np.isfinite(z), (z == 1).astype(float), np.nan),
                            np.where(np.isfinite(z), (z == 2).astype(float), np.nan)])


def show_rel(name, pm, y):
    rel = cm.reliability(pm, y)
    cm.out(f"      {name} deciles, stated/seen (days): " + "  ".join(f"{a * 100:.0f}/{b * 100:.0f} ({k})" for _, k, a, b in rel))
    span = rel[-1][2] - rel[0][2]
    worst = max(abs(a - b) for _, k, a, b in rel if k >= 100) if any(k >= 100 for _, k, *_ in rel) else np.nan
    return span, worst


def b1(extra):
    cm.out("\nB1. THE CHANCE OF A HIGHER CLOSE, walk-forward by year, Brier skill against M0 (E-12's rule: +2% in 2 of 3)")
    weeks = cm.fund_weeks()
    zday = closed_zone_by_day(weeks)
    acc = dollar_acceleration()
    tprem = np.log(teth / usd)
    inputs = {"b1 dollar acceleration": acc[:, None], "b2 closed-week zone": dummies(zday),
              "b4 Tether premium (in D1)": tprem[:, None], "b5 discount depth, gap (in D1)": gap[:, None]}
    if extra is not None:
        inputs["b3 Track A measure"] = extra[:, None]
    inputs["b6 all together"] = np.column_stack(list(inputs.values()))
    results = {}
    cm.out("   3 trading days, higher (base 60%)")
    for name, X in inputs.items():
        pm, p0 = cm.walk(d, ends3, X, higher)
        cells = cm.skill_by_period(d, higher, pm, p0)
        stated = np.array(list(pm.values()))
        cm.out(f"   {name:32} {cm.fmt_cells(cells)}  -> {cm.verdict(cells)}; stated {stated.min() * 100:.0f}-{stated.max() * 100:.0f}%")
        results[("3d", name)] = (cells, pm)
    for name in inputs:
        span, worst = show_rel(name, results[("3d", name)][1], higher)
    # the next fund week, from closed weeks
    items = []
    for w in weeks:
        if w["zone"] is None:
            continue
        day = w["sessions"][-1]
        oc = cm.week_outcome(d, c, sig, day)
        k = max(j for j in range(n) if d[j] <= day)
        items.append((day, oc, k, w["zone"]))
    wd = [x[0] for x in items]
    we = [x[1]["end"] if x[1] else None for x in items]
    wy = np.array([x[1]["higher"] if x[1] else np.nan for x in items])
    ks = [x[2] for x in items]
    wz = np.array([x[3] for x in items], dtype=float)
    winputs = {"b1 dollar acceleration": acc[ks][:, None], "b2 the week's zone": dummies(wz),
               "b4 Tether premium (in D1)": tprem[ks][:, None], "b5 discount depth, gap (in D1)": gap[ks][:, None]}
    if extra is not None:
        winputs["b3 Track A measure"] = extra[ks][:, None]
    winputs["b6 all together"] = np.column_stack(list(winputs.values()))
    cm.out(f"   the next fund week, higher ({len(items)} closed weeks; base {np.nanmean(wy):.0%})")
    for name, X in winputs.items():
        pm, p0 = cm.walk(wd, we, X, wy, min_train=30)
        cells = cm.skill_by_period(wd, wy, pm, p0)
        cm.out(f"   {name:32} {cm.fmt_cells(cells)}  -> {cm.verdict(cells, thin=30)}")
        results[("week", name)] = (cells, pm)
    return results


def b2():
    cm.out("\nB2. R3 CALIBRATED: the chance of a 10% fall within 40 days")
    fr = cm.load_json("fall_risk.json")
    g = np.array([float(P[i]["g18"]) if P[i].get("g18") else np.nan for i in range(n)])
    y = np.full(n, np.nan)
    for i in range(n - 41):
        y[i] = float(np.nanmin(g[i + 2:i + 42]) / g[i + 1] - 1 <= -0.10)
    key = lambda x: cm.LABEL.get(x, x.isoformat()) if cm.CORRECTED else x.isoformat()   # keyed by tgju's label
    r3 = np.array([(fr.get(key(x)) or {}).get("R3", np.nan) or np.nan for x in d], dtype=float)
    m0 = np.array([(fr.get(key(x)) or {}).get("M0", np.nan) or np.nan for x in d], dtype=float)
    for name, a, b in ((("2018-19"), date(2018, 1, 1), date(2019, 12, 31)), ("2020-23", date(2020, 1, 1), date(2023, 12, 31)),
                       ("2024-", date(2024, 1, 1), date(2100, 1, 1))):
        sel = [i for i in range(n) if a <= d[i] <= b and np.isfinite(y[i])]
        cm.out(f"   base rate {name}: {np.mean(y[sel]):.0%} of {len(sel)} days (E-5: 15%, 16%, 13%)")
    ends = [d[i + 41] if i + 41 < n else None for i in range(n)]
    logit = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
    cal = {"raw": {}, "Platt": {}, "isotonic": {}}
    base = {}
    for yr in range(2019, 2027):
        s, e = date(yr, 1, 1), date(yr + 1, 1, 1)
        tr = [i for i in range(n) if ends[i] is not None and ends[i] < s and np.isfinite(r3[i]) and np.isfinite(y[i])]
        te = [i for i in range(n) if s <= d[i] < e and np.isfinite(r3[i]) and np.isfinite(y[i])]
        if len(tr) < 100 or not te:
            continue
        pl = LogisticRegression(C=1e6, max_iter=2000).fit(logit(r3[tr])[:, None], y[tr])
        iso = IsotonicRegression(y_min=0.005, y_max=0.995, out_of_bounds="clip").fit(r3[tr], y[tr])
        for i, pp, ip in zip(te, pl.predict_proba(logit(r3[te])[:, None])[:, 1], iso.predict(r3[te])):
            cal["raw"][i], cal["Platt"][i], cal["isotonic"][i] = float(r3[i]), float(pp), float(ip)
            base[i] = float(m0[i]) if np.isfinite(m0[i]) else float(np.mean(y[tr]))
    periods = (("P1", date(2019, 1, 1), date(2020, 12, 31)), ("P2", date(2021, 1, 1), date(2023, 12, 31)),
               ("P3", date(2024, 1, 1), date(2026, 12, 31)))
    # episodes: runs of consecutive days with a fall ahead
    ep = np.full(n, -1)
    k = 0
    for i in range(n):
        if y[i] == 1:
            if i == 0 or y[i - 1] != 1:
                k += 1
            ep[i] = k
    for name, pm in cal.items():
        cells, ok = [], 0
        for pn, a, b in periods:
            com = [i for i in pm if a <= d[i] <= b]
            yy = y[com]
            bm = np.mean([(pm[i] - y[i]) ** 2 for i in com])
            b0 = np.mean([(base[i] - y[i]) ** 2 for i in com])
            sk = 1 - bm / b0
            ok += sk >= 0.05
            auc = roc_auc_score(yy, [pm[i] for i in com]) if 0 < yy.sum() < len(yy) else np.nan
            cells.append(f"{pn} skill {sk * 100:+6.1f}% AUC {auc:.2f} (n {len(com)}, falls {int(yy.sum())}, "
                         f"episodes {len(set(ep[com][ep[com] > 0]))})")
        cm.out(f"   {name:9} " + "; ".join(cells) + f"  -> {'PASS' if ok >= 2 else 'fails E-5 test'}")
    edges = [0, 0.05, 0.10, 0.20, 0.30, 0.50, 1.0001]
    for span, a in (("2021-2026 (P2+P3)", date(2021, 1, 1)), ("2019-2026", date(2019, 1, 1))):
        cm.out(f"   reliability, {span}: band: stated / seen, days, separate fall episodes, days/40")
        for name, pm in cal.items():
            sub = {i: v for i, v in pm.items() if d[i] >= a}
            rows, bar = [], True
            for lo_, hi_ in zip(edges[:-1], edges[1:]):
                idx = [i for i, v in sub.items() if lo_ <= v < hi_]
                if not idx:
                    continue
                st, se = np.mean([sub[i] for i in idx]), np.mean(y[idx])
                if len(idx) >= 100 and abs(st - se) > 0.05:
                    bar = False
                rows.append(f"{lo_ * 100:.0f}-{min(hi_, 1) * 100:.0f}%: {st * 100:.0f}/{se * 100:.0f} ({len(idx)}, "
                            f"{len(set(ep[idx][ep[idx] > 0]))}, {len(idx) / 40:.0f})")
            cm.out(f"      {name:9} " + "  ".join(rows) + f"   -> reader's bar {'met' if bar else 'NOT met'}")
    last = max(cal["isotonic"])
    cm.out(f"   latest ({d[last]}): R3 {cal['raw'][last]:.0%}, Platt {cal['Platt'][last]:.0%}, isotonic {cal['isotonic'][last]:.0%},"
           f" base {base[last]:.0%}")
    return cal, y


def wilson(p, n_eff, z=1.96):
    if n_eff <= 0:
        return np.nan, np.nan
    den = 1 + z * z / n_eff
    mid = (p + z * z / (2 * n_eff)) / den
    half = z * math.sqrt(p * (1 - p) / n_eff + z * z / (4 * n_eff * n_eff)) / den
    return mid - half, mid + half


def b3():
    cm.out("\nB3. THE CONDITIONAL TABLE: the calm forecast's tercile x the dollar's last 5 rows")
    usd5 = np.full(n, np.nan)
    for i in range(5, n):
        if np.isfinite(usd[i]) and np.isfinite(usd[i - 5]):
            usd5[i] = float(usd[i] > usd[i - 5])
    days = [i for i in range(n) if d[i] >= date(2018, 1, 1) and np.isfinite(above[i]) and np.isfinite(usd5[i])]
    q1, q2 = np.quantile(sig[days], [1 / 3, 2 / 3])
    terc = lambda s, a, b: 0 if s < a else 1 if s < b else 2
    tn = ("calm", "middle", "volatile")
    cm.out(f"   {len(days)} days from 2018; terciles of the calm daily volatility: under {q1 * 100:.2f}%, "
           f"{q1 * 100:.2f}-{q2 * 100:.2f}%, over {q2 * 100:.2f}%")
    cells = {"every day": days}
    for t in range(3):
        cells[f"{tn[t]}"] = [i for i in days if terc(sig[i], q1, q2) == t]
    for u in (1, 0):
        cells[f"dollar {'up' if u else 'not up'} 5 rows"] = [i for i in days if usd5[i] == u]
    for t in range(3):
        for u in (1, 0):
            cells[f"{tn[t]} & dollar {'up' if u else 'not up'}"] = [i for i in days if terc(sig[i], q1, q2) == t and usd5[i] == u]
    cm.out(f"   {'cell':30} {'days':>5}  {'higher (95% CI, n/3)':>24}  {'above the floor (95% CI)':>26}")
    for name, idx in cells.items():
        if len(idx) < 150:
            cm.out(f"   {name:30} {len(idx):5}  (under 150 days: not shown)")
            continue
        ph, pa = np.mean(higher[idx]), np.mean(above[idx])
        a1, b1_ = wilson(ph, len(idx) / 3)
        a2, b2_ = wilson(pa, len(idx) / 3)
        cm.out(f"   {name:30} {len(idx):5}  {ph * 100:5.1f}% ({a1 * 100:4.1f}-{b1_ * 100:4.1f})       {pa * 100:5.1f}% ({a2 * 100:4.1f}-{b2_ * 100:4.1f})")
    # walk-forward: cut points and cell rates from earlier years
    cm.out("   walk-forward (cut points and the 6 cells' rates from earlier years), Brier skill against M0:")
    for yname, yv in (("higher", higher), ("above the floor", above)):
        pm, p0 = {}, {}
        for yr in cm.TEST_YEARS:
            s, e = date(yr, 1, 1), date(yr + 1, 1, 1)
            tr = [i for i in range(n) if ends3[i] is not None and ends3[i] < s and np.isfinite(yv[i]) and np.isfinite(sig[i])
                  and np.isfinite(usd5[i])]
            te = [i for i in range(n) if s <= d[i] < e and np.isfinite(yv[i]) and np.isfinite(sig[i]) and np.isfinite(usd5[i])]
            if len(tr) < 100 or not te:
                continue
            a, b = np.quantile(sig[tr], [1 / 3, 2 / 3])
            base = float(np.mean(yv[tr]))
            rate = {}
            for t in range(3):
                for u in (0, 1):
                    g = [j for j in tr if terc(sig[j], a, b) == t and usd5[j] == u]
                    rate[(t, u)] = (sum(yv[g]) + 2 * base) / (len(g) + 2)
            for i in te:
                pm[i], p0[i] = rate[(terc(sig[i], a, b), int(usd5[i]))], base
        cells_ = cm.skill_by_period(d, yv, pm, p0)
        st = np.array(list(pm.values()))
        cm.out(f"   {yname:16} {cm.fmt_cells(cells_)}  -> {cm.verdict(cells_)}; stated {st.min() * 100:.0f}-{st.max() * 100:.0f}%")
        show_rel(yname, pm, yv)


def main():
    extra = None
    if len(sys.argv) > 1:
        m = json.load(open(sys.argv[1], encoding="utf-8"))
        extra = np.array([m.get(x.isoformat(), np.nan) if m.get(x.isoformat()) is not None else np.nan for x in d], dtype=float)
    cm.out(f"18K (tgju) {d[0]} to {d[-1]}; 3-day outcomes from 2018: {int(np.isfinite(above[[x >= date(2018, 1, 1) for x in d]]).sum())} days")
    b1(extra)
    b2()
    b3()


if __name__ == "__main__":
    main()
