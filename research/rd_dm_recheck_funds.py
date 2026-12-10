"""The funds' line as a reader sees it (SP_D_HANDOFF.md 100.3 and 111.1), on tgju's dates and on the corrected dates,
side by side. The logic is rd_fund_line_third_session.py's, unchanged; only the 18K closes and their calm volatility
move to their true day (rd_dm_tgju_dates.corrected; the volatility stays with its row).

    python research/rd_dm_recheck_funds.py   -> research/data/rd_dm/recheck_funds.txt
"""
import bisect
import json
import math
import os
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["DATABASE_URL"] = "postgresql://x@127.0.0.1:1/x"
sys.path.insert(0, HERE)
import rd_fund_week_classes as m  # noqa: E402

flows = m.daily_flows()
calm = json.load(open(os.path.join(HERE, "data", "calm_forecasts_b.json"), encoding="utf-8"))
BASES = {"corrected": "tgju_more_corrected.json", "prod": "tgju_prod_corrected.json"}   # rd_dm_prod_series.py
corr = {k: json.load(open(os.path.join(HERE, "data", "rd_dm", f), encoding="utf-8"))["geram18"] for k, f in BASES.items()}
week = lambda d: d - timedelta(days=(d.weekday() - 5) % 7)
weeks = {}
for d in sorted(flows):
    weeks.setdefault(week(d), []).append(d)


def power(days):
    bv, bc, sv, sc = (sum(flows[d][k] for d in days) for k in range(4))
    return (bv / bc) / (sv / sc) if bv and bc and sv and sc else None


full = [w for w in sorted(weeks) if len(weeks[w]) >= 3 and power(weeks[w])]
zone = lambda r: None if r is None else "SELLERS" if r < 40 else "BUYERS" if r < 80 else "CROWDED"


def series(kind):
    if kind == "tgju":
        ds, vs = m.closes()
        sig = {d: calm[d.isoformat()]["X"] for d in ds if calm.get(d.isoformat(), {}).get("X") is not None}
    else:                                   # the same span as tgju's own (panel.json's last 18K day)
        last = m.closes()[0][-1].isoformat()
        rows = [r for r in corr[kind] if r.get("close") and r["date"] <= last]
        ds = [date.fromisoformat(r["date"]) for r in rows]
        vs = [r["close"] for r in rows]
        sig = {date.fromisoformat(r["date"]): calm[r["date_tgju"]]["X"] for r in rows
               if calm.get(r["date_tgju"], {}).get("X") is not None}
    return ds, vs, sig


def run(kind):
    ds, vs, sig = series(kind)

    def outcome(day):
        c0 = m.on_or_before(ds, vs, day)
        if not c0 or day + timedelta(days=7) > ds[-1]:
            return None
        i0 = bisect.bisect_right(ds, day)
        nxt = [vs[j] for j in range(i0, len(ds)) if ds[j] <= day + timedelta(days=7)]
        k = bisect.bisect_right(ds, day) - 1
        s = math.exp(sig[ds[k]]) if k >= 0 and ds[k] in sig else None
        if not nxt or not s:
            return None
        lo = min(math.log(v / c0) for v in nxt)
        hi = max(math.log(v / c0) for v in nxt)
        return {"lower": nxt[-1] < c0, "drop": lo <= -1.11 * s * math.sqrt(3), "rise": hi >= 1.89 * s * math.sqrt(3)}

    rows = []
    for i, w in enumerate(full):
        days = weeks[w]
        hist = [power(weeks[x]) for x in full[max(0, i - 52):i]]
        rows.append({"z_full": zone(m.rank(hist, power(days))),
                     "z_3": zone(m.rank(hist, power(days[:3]))) if len(days) >= 4 and power(days[:3]) else None,
                     "end": outcome(days[-1]), "third": outcome(days[2])})
    ranked = [r for r in rows if r["z_full"]]
    out = {}
    for key, zkey in (("end", "z_full"), ("third", "z_3")):
        for z in ("SELLERS", "BUYERS", "CROWDED", None):
            g = [r[key] for r in ranked if r[zkey] and (z is None or r[zkey] == z) and r[key]]
            out[(key, z)] = (len(g), *(100 * sum(x[f] for x in g) / len(g) for f in ("lower", "drop", "rise")))
    return out


old, new, prod = run("tgju"), run("corrected"), run("prod")
lines = ["The funds' line, three bases: tgju's labels (as printed) / tgju_more corrected / production's fetch corrected"]
for key, label in (("end", "100.3 / 111.1 whole week, from the week's last close, 7 days"),
                   ("third", "111.1 third session, from that night's close, 7 days")):
    lines.append(f"\n{label}\n   zone      n            closed lower          low edge              high edge")
    for z in ("SELLERS", "BUYERS", "CROWDED", None):
        a, b, c = old[(key, z)], new[(key, z)], prod[(key, z)]
        lines.append(f"   {z or 'every':8} {a[0]:3d}/{b[0]:3d}/{c[0]:3d}  " + "   ".join(
            f"{a[i]:4.1f}/{b[i]:4.1f}/{c[i]:4.1f}%" for i in (1, 2, 3)))
print("\n".join(lines))
with open(os.path.join(HERE, "data", "rd_dm", "recheck_funds.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
