"""The 3-day line's two printed rates on tgju's dates and on the corrected dates (RD_DATA_MAP.md section 1):
the 3-day close higher (60%) and the close above the low edge, -1.11 x calm sigma x root 3 (90%).
Logic of rd_floor_walk_forward.py (SP_D_HANDOFF.md 111.2), unchanged: tgju_history.json's 18K, 3 rows ahead, the calm
sigma of the base row (keyed by tgju's own label, which stays with its row), from 2018.

    python research/rd_dm_recheck_three_day.py   -> research/data/rd_dm/recheck_three_day.txt
"""
import json
import math
import os
import sys
from collections import defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_dm_tgju_dates as td  # noqa: E402

H = 3
LINES = []


def out(s=""):
    LINES.append(s)
    print(s)


raw = json.load(open(os.path.join(HERE, "data", "tgju_history.json"), encoding="utf-8"))["geram18"]
calm = json.load(open(os.path.join(HERE, "data", "calm_forecasts_b.json"), encoding="utf-8"))


LAST = max(r["date"] for r in raw)          # every base on tgju_history's span, as the printed figures


def series(kind):
    rows = [r for r in raw if r.get("close")]
    if kind in ("more", "prod"):                # tgju_more's fetch, or production's (rd_dm_prod_series.py), corrected
        f = {"more": "tgju_more_corrected.json", "prod": "tgju_prod_corrected.json"}[kind]
        rows = json.load(open(os.path.join(HERE, "data", "rd_dm", f), encoding="utf-8"))["geram18"]
        return [r for r in rows if r.get("close") and r["date"] <= LAST]
    if kind == "old":
        rows = [dict(r, date_tgju=r["date"]) for r in sorted(rows, key=lambda r: r["date"])]
    else:
        rows = td.corrected("geram18", rows)
    return rows


def outcomes(rows):
    res = []
    for i in range(len(rows) - H):
        d = date.fromisoformat(rows[i]["date"])
        x = (calm.get(rows[i]["date_tgju"]) or {}).get("X")
        if x is None or d.year < 2018:
            continue
        r = math.log(rows[i + H]["close"] / rows[i]["close"])
        res.append((d, r / (math.exp(x) * math.sqrt(3)), r))
    return res


def walk(res):
    yr = defaultdict(list)
    for d, z, _ in res:
        yr[d.year].append(z)
    total = hits = 0
    for y in sorted(yr):
        train = sorted(z for d, z, _ in res if d.year < y)
        if len(train) < 200:
            continue
        q = train[int(len(train) * 0.10)]
        total += len(yr[y])
        hits += sum(z > q for z in yr[y])
    return 100 * hits / total, total


a, b, c = outcomes(series("old")), outcomes(series("more")), outcomes(series("prod"))
assert outcomes(series("corrected")) == c, "tgju_history corrected must equal production's fetch corrected"
out("The 3-day line's rates, three bases: tgju's labels (as printed, tgju_history = production's fetch) / tgju_more "
    "corrected / production's fetch corrected (fillers dropped, true dates)")
out("   span             n                 higher                  above the floor (-1.11)")
spans = [("2018-2020", 2018, 2020), ("2021-2023", 2021, 2023), ("2024-2026", 2024, 2026), ("2026 only", 2026, 2026),
         ("all 2018-", 2018, 2100)] + [(str(y), y, y) for y in range(2018, 2027)]
for name, y0, y1 in spans:
    v = [[(z, r) for d, z, r in x if y0 <= d.year <= y1] for x in (a, b, c)]
    out(f"   {name:14s} {'/'.join(f'{len(x):4d}' for x in v)}   "
        + "/".join(f"{100 * sum(r > 0 for _, r in x) / len(x):4.1f}" for x in v) + "%   "
        + "/".join(f"{100 * sum(z > -1.11 for z, _ in x) / len(x):4.1f}" for x in v) + "%")
w = [walk(x) for x in (a, b, c)]
out("   out of sample, the 10% quantile learned on earlier years, held: " + " / ".join(f"{p:.1f}% of {n}" for p, n in w))

# the two tgju fetches on disk
more = {r["date"]: r for r in json.load(open(os.path.join(HERE, "data", "tgju_more.json"), encoding="utf-8"))["geram18"]}
diff = [(r["date"], r["close"], more[r["date"]]["close"]) for r in raw if r["date"] in more and more[r["date"]]["close"] != r["close"]]
out(f"\ntgju_history.json against tgju_more.json, 18K: {len(diff)} of {len(raw)} closes differ on the same date")
if diff:
    gaps = sorted(abs(math.log(x / y)) * 100 for _, x, y in diff)
    out(f"   median gap {gaps[len(gaps) // 2]:.2f}%, largest {gaps[-1]:.2f}%; by year "
        + str({y: sum(1 for d, _, _ in diff if d.startswith(str(y))) for y in range(2013, 2027)}))
    out("   first ten: " + "  ".join(f"{d} {x:,.0f}/{y:,.0f}" for d, x, y in diff[:10]))
with open(os.path.join(HERE, "data", "rd_dm", "recheck_three_day.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(LINES) + "\n")
