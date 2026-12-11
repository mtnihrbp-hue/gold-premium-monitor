"""H2 (the funds' delta and volume POC), H4 (absorption, delta divergence, big prints) and R24 (section 24's 20-day
volume POC, out of sample), on Ayyar's and Tala's trades (RD_ORDERFLOW.md section 3, registered in 466052d), with
6.6's changes: the verified full record signed by the quote rule (rd_of_trades reads quote_{ins}.json), and each
weekly measure also scored alone against M0 (reported, not counted). Run with RD_TGJU_DATES=prod (6.9).

    python research/rd_of_h2_h4.py
"""
import math
import os
import sys
from collections import defaultdict
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_common as cm  # noqa: E402
import rd_of_trades as tr  # noqa: E402

d, o, h, lo, c = cm.g18()
n = len(d)
sig = cm.calm_sigma(d)
higher, above, move3 = cm.three_day(c, sig)
ends3 = [d[i + 3] if i + 3 < n else None for i in range(n)]
ix = {x: i for i, x in enumerate(d)}
S = {ins: dict(tr.sessions(ins)) for ins in tr.FUNDS}
DAYS = sorted(x for x in set().union(*[set(v) for v in S.values()]) if x in ix)


def back(k):
    out = np.full(n, np.nan)
    out[k:] = np.log(c[k:] / c[:-k])
    return out


CTRL = [back(1), back(5), back(20)]


# ---- per session measures -------------------------------------------------------------------------------------
def per_day():
    m = {k: {} for k in ("delta", "poc", "big", "absorb", "diverge", "ret", "val", "bv", "sv")}
    hist = {ins: [] for ins in S}                     # previous sessions' ladders
    prev_c = {}
    for x in DAYS:
        bv = sv = val = big = 0.0
        gaps, gw, absorb, diverge, rets = [], [], 0, 0, []
        for ins, ss in S.items():
            r = ss.get(x)
            if r is None:
                continue
            vw = r["val"] / r["vol"]
            bv += r["buy"] * vw
            sv += r["sell"] * vw
            val += r["val"]
            big += r["big"][0] - r["big"][1]
            past = hist[ins][-20:]
            if len(past) >= 10:
                lad = defaultdict(float)
                for L in past:
                    for k, (b, s) in L.items():
                        lad[k] += b + s
                pk = max(lad, key=lad.get)
                gaps.append(math.log(r["c"] / tr.bin_price(pk)))
                gw.append(r["val"])
            # H4a: the bins within 0.2% of the day's low (high)
            lad, tot = r["ladder"], sum(b + s for b, s in r["ladder"].values())
            if tot > 0 and r["h"] > r["l"]:
                pos = (r["c"] - r["l"]) / (r["h"] - r["l"])
                lo_k, hi_k = round(math.log(r["l"] * 1.002) / tr.LN_STEP), round(math.log(r["h"] * 0.998) / tr.LN_STEP)
                lb = [v for k, v in lad.items() if k <= lo_k]
                hb = [v for k, v in lad.items() if k >= hi_k]
                lv, hv = sum(b + s for b, s in lb), sum(b + s for b, s in hb)
                ld = (sum(b for b, _ in lb) - sum(s for _, s in lb)) / lv if lv else 0
                hd = (sum(b for b, _ in hb) - sum(s for _, s in hb)) / hv if hv else 0
                a = (1 if lv >= 0.05 * tot and ld <= -0.3 and pos >= 0.5 else 0) - (1 if hv >= 0.05 * tot and hd >= 0.3 and pos < 0.5 else 0)
                absorb += a
            # H4b: the fund's day against its delta
            if ins in prev_c and r["buy"] + r["sell"] > 0:
                ret = r["c"] / prev_c[ins] - 1
                share = (r["buy"] - r["sell"]) / (r["buy"] + r["sell"])
                rets.append((ret, r["val"]))
                diverge += (-1 if ret > 0 and share < 0 else 1 if ret < 0 and share > 0 else 0)
            prev_c[ins] = r["c"]
            hist[ins].append(r["ladder"])
        if bv + sv <= 0:
            continue
        m["delta"][x] = (bv - sv) / (bv + sv)
        m["bv"][x], m["sv"][x], m["val"][x] = bv, sv, val
        m["big"][x] = big / val
        if gaps:
            m["poc"][x] = float(np.average(gaps, weights=gw))
        m["absorb"][x] = float(np.sign(absorb))
        m["diverge"][x] = float(np.sign(diverge))
        if rets:
            m["ret"][x] = float(np.average([r_ for r_, _ in rets], weights=[w for _, w in rets]))
    return m


def on_rows(series):
    a = np.full(n, np.nan)
    for x, v in series.items():
        a[ix[x]] = v
    return a


def ranked_rows(series, window=250, min_n=100):
    keys = sorted(series)
    r = cm.rank_trailing([series[k] for k in keys], window, min_n)
    return on_rows(dict(zip(keys, r)))


def daily_tests(M):
    cm.out("\nDAILY: 3 days higher (base 60%) and above the floor (base 90%), MX against M0, E-12's rule")
    ret = on_rows(M["ret"])
    tests = {"H2 delta share (rank)": ranked_rows(M["delta"]), "H2 POC gap (rank)": ranked_rows(M["poc"]),
             "H4c big prints (rank)": ranked_rows(M["big"]), "H4a absorption (signal)": on_rows(M["absorb"]),
             "H4b divergence (signal)": on_rows(M["diverge"])}
    passed = {}
    for name, x in tests.items():
        X = x / 100 - 0.5 if "rank" in name else x
        for yname, y in (("higher", higher), ("above floor", above)):
            pm, p0 = cm.walk(d, ends3, X, y)
            cells = cm.skill_by_period(d, y, pm, p0)
            v = cm.verdict(cells)
            cm.out(f"   {name:26} {yname:12} {cm.fmt_cells(cells)} -> {v}")
            if v.startswith("PASS"):
                passed[(name, yname)] = x
        r, luck, m = cm.partial_corr(x, move3, CTRL + [ret])
        sig_n = int(np.isfinite(x).sum())
        extra = ""
        if "signal" in name:
            extra = f"; days +1 {int(np.sum(x == 1))}, -1 {int(np.sum(x == -1))}"
        cm.out(f"   {'':26} robustness: partial rank corr with the 3-day move {r:+.3f} (luck {luck:.1%}, n {m}){extra}")
    return passed


def weekly_tests(M):
    weeks = cm.fund_weeks()
    items = {"closed": [], "partial": []}
    for w in weeks:
        ses = [x for x in w["sessions"] if x in M["delta"]]
        if w["zone"] is not None and ses:
            items["closed"].append((w, ses, w["sessions"][-1], w["zone"]))
        if w["zone3"] is not None and len(w["sessions"]) >= 4:
            s3 = [x for x in w["sessions"][:3] if x in M["delta"]]
            if s3:
                items["partial"].append((w, s3, w["sessions"][2], w["zone3"]))
    for kind, its in items.items():
        cm.out(f"\nWEEKLY, {kind} weeks ({len(its)} with trades), nested: MZX (zone + measure) against MZ (zone alone)")
        days_ = [x[2] for x in its]
        oc = [cm.week_outcome(d, c, sig, x[2]) for x in its]
        ends = [o_["end"] if o_ else None for o_ in oc]
        z = np.array([x[3] for x in its], dtype=float)
        meas = {
            "delta share": [(sum(M["bv"][s] for s in x[1]) - sum(M["sv"][s] for s in x[1])) /
                            (sum(M["bv"][s] for s in x[1]) + sum(M["sv"][s] for s in x[1])) for x in its],
            "POC gap": [M["poc"].get(x[1][-1], np.nan) for x in its],
            "big prints": [sum(M["big"][s] * M["val"][s] for s in x[1]) / sum(M["val"][s] for s in x[1]) for x in its],
        }
        wret = np.array([math.log(c[ix[x[1][-1]]] / c[ix[x[1][0]] - 1]) if ix[x[1][0]] > 0 else np.nan for x in its])
        for yname in ("lower", "drop"):
            y = np.array([o_[yname] if o_ else np.nan for o_ in oc])
            # MZ: the zone's training rates
            mz, m0 = {}, {}
            for yr in cm.TEST_YEARS:
                s, e = date(yr, 1, 1), date(yr + 1, 1, 1)
                trn = [i for i in range(len(its)) if ends[i] and ends[i] < s and np.isfinite(y[i])]
                te = [i for i in range(len(its)) if s <= days_[i] < e and np.isfinite(y[i])]
                if len(trn) < 30 or not te:
                    continue
                base = float(np.mean(y[trn]))
                rate = {k: (np.sum(y[[i for i in trn if z[i] == k]]) + 1) / (sum(1 for i in trn if z[i] == k) + 2) for k in (0, 1, 2)}
                for i in te:
                    mz[i], m0[i] = float(rate[int(z[i])]), base
            cz = cm.skill_by_period(days_, y, mz, m0)
            cm.out(f"   the zone alone against M0, {yname:5}: {cm.fmt_cells(cz)} -> {cm.verdict(cz, thin=30)}")
            for mname, vals in meas.items():
                rk = cm.rank_trailing(vals, 52, 26)
                X = np.column_stack([(z == 1).astype(float), (z == 2).astype(float), rk / 100 - 0.5])
                X[~np.isfinite(rk)] = np.nan
                pm, _ = cm.walk(days_, ends, X, y, min_train=30)
                cells = cm.skill_by_period(days_, y, pm, mz)
                cm.out(f"   H2/H4c {mname:12} {yname:5} beyond the zone: {cm.fmt_cells(cells)} -> {cm.verdict(cells, thin=30)}")
                # 6.6, item 3 (reported, not counted): MX, the measure alone, against M0 by the same rule
                X1 = (rk / 100 - 0.5)[:, None]
                pm1, p01 = cm.walk(days_, ends, X1, y, min_train=30)
                c1 = cm.skill_by_period(days_, y, pm1, p01)
                cm.out(f"   {'':6} {mname:12} {yname:5} MX against M0 (6.6, reported): {cm.fmt_cells(c1)} -> "
                       f"{cm.verdict(c1, thin=30)}")
        for mname, vals in meas.items():
            mv = np.array([o_["move"] if o_ else np.nan for o_ in oc])
            r, luck, m = cm.partial_corr(np.array(vals, float), mv, [wret], shifts=1000, min_n=60)
            cm.out(f"   robustness {mname:12}: partial rank corr with the next week's move after the week's own {r:+.3f} "
                   f"(luck {luck:.1%}, n {m})")
    return items


def proxy_check(M, items):
    """The close location value x value over all 19 funds' daily bars, weekly, against the quote-rule delta."""
    F = cm.load_json("tsetmc_gold_funds.json")
    clv = defaultdict(float)
    tot = defaultdict(float)
    for f in F.values():
        for p in f["prices"]:
            hh, ll, cc, vv = p["high"], p["low"], p["close"], p["value"]
            if hh > ll:
                x = date(int(p["date"][:4]), int(p["date"][4:6]), int(p["date"][6:]))
                clv[x] += ((cc - ll) - (hh - cc)) / (hh - ll) * vv
                tot[x] += vv
    a, b = [], []
    for w, ses, _, _ in items["closed"]:
        if all(s in tot for s in ses):
            a.append(sum(clv[s] for s in ses) / sum(tot[s] for s in ses))
            b.append((sum(M["bv"][s] for s in ses) - sum(M["sv"][s] for s in ses)) / (sum(M["bv"][s] for s in ses) + sum(M["sv"][s] for s in ses)))
    r = np.corrcoef(a, b)[0, 1] if len(a) > 10 else np.nan
    cm.out(f"\nPROXY: the 19 funds' close-location delta against the quote-rule delta, closed weeks: correlation {r:+.2f} "
           f"({len(a)} weeks) -> {'tracks: repeat the weekly test on it' if r >= 0.8 else 'does not track (under 0.8): not used'}")


def r24():
    cm.out("\nR24: the fund's close against the POC of its previous 20 sessions' minute volume (section 24), partial rank "
           "correlation after 18K's last 1, 5, 20 days and the fund's day; luck from 1,000 circular shifts")
    oct_ = {"Ayyar": "+0.16 (luck 8%)", "Tala": "+0.29 (luck 0%)"}
    for ins, name in tr.FUNDS.items():
        rows, hist, prev = {}, [], None
        for x, r in sorted(S[ins].items()):
            bars = [b for b in r["minutes"] if b[2] > 0]
            if len(bars) < 20:
                continue
            px = np.array([b[1] for b in bars], float)
            vol = np.array([b[2] for b in bars], float)
            if len(hist) >= 10:
                p20, _, _ = tr.value_area(np.concatenate([q[0] for q in hist]), np.concatenate([q[1] for q in hist]))
                rows[x] = ((px[-1] / p20 - 1) * 100, (px[-1] / prev - 1) * 100 if prev else np.nan)
            hist = (hist + [(px, vol)])[-20:]
            prev = px[-1]
        gap = on_rows({x: v[0] for x, v in rows.items() if x in ix})
        dret = on_rows({x: v[1] for x, v in rows.items() if x in ix})
        # October's own (snapshot) bars, for the overlap check
        import json
        F = json.load(open(os.path.join(HERE, "data", "tsetmc_intraday", f"{ins}.json"), encoding="utf-8"))
        og, hist = {}, []
        for key in sorted(F["days"]):
            bars = [b for b in (F["days"][key].get("bars") or []) if b[5] > 0]
            if len(bars) < 20:
                continue
            px = np.array([b[4] for b in bars], float)
            vol = np.array([b[5] for b in bars], float)
            if len(hist) >= 10:
                p20, _, _ = tr.value_area(np.concatenate([q[0] for q in hist]), np.concatenate([q[1] for q in hist]))
                og[date(int(key[:4]), int(key[4:6]), int(key[6:]))] = (px[-1] / p20 - 1) * 100
            hist = (hist + [(px, vol)])[-20:]
        both = [x for x in og if x in rows]
        rc = np.corrcoef([og[x] for x in both], [rows[x][0] for x in both])[0, 1] if len(both) > 20 else np.nan
        cm.out(f"   {name}: sessions rebuilt from trades {len(rows)}; against October's bars on {len(both)} common days: "
               f"correlation {rc:+.2f}")
        fwd = lambda hh: np.array([np.log(c[i + hh] / c[i]) if i + hh < n else np.nan for i in range(n)])
        oct_span = np.array([date(2023, 10, 1) <= x <= date(2026, 10, 4) for x in d])
        unseen = np.array([(date(2018, 1, 1) <= x <= date(2023, 9, 30)) or x >= date(2026, 10, 5) for x in d])
        for hh in (5, 20):
            y = fwd(hh)
            res = []
            for lab, mask in (("October's span, rebuilt", oct_span), ("UNSEEN 2018-01 to 2023-09 and 2026-10-05 on", unseen)):
                s = np.where(mask, gap, np.nan)
                r, luck, m = cm.partial_corr(s, y, CTRL + [dret])
                res.append((lab, r, luck, m))
            cm.out(f"   {name} {hh:2d} days: " + " | ".join(f"{lab}: {r:+.2f} (luck {luck:.1%}, n {m})" for lab, r, luck, m in res)
                   + (f"   [October: {oct_[name]}]" if hh == 20 else ""))
            if hh == 20:
                _, r, luck, _ = res[1]
                ok = "replicates" if r > 0 and luck <= 0.05 else "weakens" if r > 0 else "fails"
                cm.out(f"   R24 verdict, {name}: {ok}")


def main():
    for ins, name in tr.FUNDS.items():
        ss = sorted(S[ins])
        cm.out(f"{name}: {len(ss)} sessions with trades, {ss[0]} to {ss[-1]}")
    M = per_day()
    cm.out(f"both funds: {len(M['delta'])} sessions with a delta; signed share of volume "
           f"{np.mean([(sum(S[i][x]['buy'] + S[i][x]['sell'] for i in S if x in S[i])) / sum(S[i][x]['vol'] for i in S if x in S[i]) for x in M['delta']]):.1%}")
    passed = daily_tests(M)
    items = weekly_tests(M)
    proxy_check(M, items)
    r24()
    if passed:
        import json
        name, _ = next(iter(passed))
        x = next(iter(passed.values()))
        out = {d[i].isoformat(): float(x[i]) for i in range(n) if np.isfinite(x[i])}
        json.dump(out, open(os.path.join(cm.OF, "b3_measure.json"), "w"))
        cm.out(f"\nPASSED daily: {list(passed)}; the first written to research/data/rd_of/b3_measure.json for Track B's b3")
    else:
        cm.out("\nno daily measure passed: Track B's b3 is empty")


if __name__ == "__main__":
    main()
