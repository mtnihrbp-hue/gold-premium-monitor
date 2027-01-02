"""tgju's 18K stood still for three stretches of 2026 (found while reporting S2, RD_PREDICTION.md 10.12). Lists every run of
4 or more closes within 0.05% of the one before since 2018, and recomputes the next3 range's share inside (-1.11 / +1.89,
RD_PREDICTION.md 9.1, N1) without the bases whose 3-night window starts on, ends on or crosses a frozen row.

    python research/rd_gp_frozen.py   -> research/data/rd_gp/frozen.txt
"""
import bisect, json, math, os
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, "data"); L = []


def out(s): L.append(s); print(s)


g = [r for r in json.load(open(os.path.join(D, "rd_dm", "tgju_prod_corrected.json"), encoding="utf-8"))["geram18"] if r.get("close")]
calm = json.load(open(os.path.join(D, "calm_forecasts_b.json"), encoding="utf-8"))
ds, cl = [date.fromisoformat(r["date"]) for r in g], [r["close"] for r in g]
frozen, run = set(), [0]
for i in range(1, len(g) + 1):
    if i < len(g) and abs(cl[i] / cl[i - 1] - 1) < 0.0005:
        run.append(i); continue
    if len(run) >= 4 and ds[run[0]].year >= 2018:
        frozen |= set(run); out(f"frozen: {ds[run[0]]} to {ds[run[-1]]}, {len(run)} rows; the next close {100 * (cl[i] / cl[i - 1] - 1):+.1f}%")
    run = [i]
rows = []
for i, d in enumerate(ds):
    x = (calm.get(g[i].get("date_tgju", g[i]["date"])) or {}).get("X")
    due, n = d, 3
    while n:
        due += timedelta(days=1); n -= due.weekday() != 4
    if d.year < 2018 or x is None or due > ds[-1] or d > date(2026, 10, 29):
        continue
    j = bisect.bisect_right(ds, due) - 1
    if j > i:
        z = math.log(cl[j] / cl[i]) / (math.exp(x) * math.sqrt(3))
        rows.append((d, -1.11 < z < 1.89, z > 0, any(k in frozen for k in range(i, j + 1))))
for lab, f in (("2018-2026-10", lambda d: True), ("2024-2026-10", lambda d: d.year >= 2024), ("2026 to 10-29", lambda d: d.year == 2026)):
    a = [r for r in rows if f(r[0])]; b = [r for r in a if not r[3]]
    s = lambda v, k: 100 * sum(r[k] for r in v) / len(v)
    out(f"{lab}: inside {s(a, 1):.1f}% of {len(a)} as printed, {s(b, 1):.1f}% of {len(b)} without the frozen windows; higher {s(a, 2):.1f}% and {s(b, 2):.1f}%")
open(os.path.join(D, "rd_gp", "frozen.txt"), "w", encoding="utf-8").write("\n".join(L) + "\n")
