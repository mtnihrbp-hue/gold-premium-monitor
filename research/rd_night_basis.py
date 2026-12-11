"""NIGHT's NOW block: the printed % (tonight's live reading against tgju's close of the previous day) against the
same-series % (tonight's 21:00 reading against the previous day's 21:00 reading), for 18K, world gold and the dollar.

Reads only what is held: rd_pr's snapshots and platform prices (production's stored readings, to 2026-12-10 21:00),
and production's stored tgju daily candles (rd_pr/daily.json). The printed set is rebuilt as origin/main builds it:
lens.market_now with direction.live_gold_price (the platforms' median x 1.0019) and calculate_fair_price
(proportional to world x dollar). The discount is WallGold's against fair: tonight's 21:00 reading, and the last
scheduled reading of the reference day (repository.index_gap_on). Output: data/rd_dm/night_basis.txt.
"""
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
PR = os.path.join(HERE, "data", "rd_pr")
OUT = os.path.join(HERE, "data", "rd_dm", "night_basis.txt")
OFFSET = 0.19
INDEX = "WallGold"
START = "2026-09-29"
TEHRAN = timedelta(hours=3, minutes=30)


def load(name):
    with open(os.path.join(PR, name), encoding="utf-8") as f:
        return json.load(f)


def pct(a, b):
    return (a / b - 1) * 100 if a and b else None


def main():
    snaps = [s for s in load("snapshots.json") if s["collection_mode"] == "scheduled"]
    prices = defaultdict(dict)
    for p in load("platforms.json"):
        if p["price_irr"]:
            prices[p["snapshot_id"]][p["platform_name"]] = float(p["price_irr"])
    candles = defaultdict(dict)
    for r in load("daily.json"):
        if r["source"] == "tgju":
            candles[r["instrument"]][r["trade_date"]] = r["close"]

    by_day = defaultdict(list)
    for s in snaps:
        t = datetime.fromisoformat(s["timestamp"]) + TEHRAN
        by_day[t.date().isoformat()].append((t, s))
    night, last = {}, {}
    for day, rows in by_day.items():
        rows.sort(key=lambda x: x[0])
        last[day] = rows[-1][1]
        at21 = [s for t, s in rows if 20 * 60 + 30 <= t.hour * 60 + t.minute <= 21 * 60 + 45]
        if at21:
            night[day] = at21[0]

    def on_or_before(series, day):
        keys = [k for k in candles[series] if k <= day]
        return candles[series][max(keys)] if keys else None

    def live(s):
        ps = prices.get(s["id"]) or {}
        return median(ps.values()) * (1 + OFFSET / 100) if ps else None

    def gap(s):
        w = (prices.get(s["id"]) or {}).get(INDEX)
        return pct(w, s["fair_price"]) if w and s["fair_price"] else None

    rows = []
    for day in sorted(night):
        if day < START:
            continue
        refs = [k for k in candles["TGJU_GOLD_18K"] if k < day]
        if not refs:
            continue
        ref = max(refs)
        s, s0 = night[day], night.get(ref)
        g18, ons, usd = candles["TGJU_GOLD_18K"][ref], on_or_before("TGJU_XAU_USD", ref), on_or_before("TGJU_USD_IRR", ref)
        p_18, p_w, p_u = pct(live(s), g18), pct(s["world_gold_usd"], ons), pct(s["usd_irr"] * 10, usd)
        if None in (p_18, p_w, p_u):
            continue
        p_fair = ((1 + p_w / 100) * (1 + p_u / 100) - 1) * 100
        same = None
        if s0 is not None:
            same = (pct(live(s), live(s0)), pct(s["world_gold_usd"], s0["world_gold_usd"]),
                    pct(s["usd_irr"], s0["usd_irr"]), pct(s["fair_price"], s0["fair_price"]))
        g_now, g_then = gap(s), (gap(last[ref]) if ref in last else None)
        rows.append({"day": day, "ref": ref, "printed": (p_18, p_w, p_u, p_fair), "same": same,
                     "gap": (g_then, g_now), "base18": (live(s0) if s0 else None, g18)})

    lines = [__doc__.strip(), "", f"nights from {START}: {len(rows)}; with a 21:00 reading on the reference day: "
             f"{sum(r['same'] is not None for r in rows)}", ""]

    def q(xs, p):
        xs = sorted(xs)
        k = (len(xs) - 1) * p
        lo = int(k)
        return xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (k - lo)

    lines.append("printed % minus same-series %, in pp (absolute): median / 90th pct / share > 0.5 pp / n")
    for i, name in enumerate(("18K", "world", "USD", "fair")):
        d = [abs(r["printed"][i] - r["same"][i]) for r in rows if r["same"] and r["same"][i] is not None]
        lines.append(f"  {name:6s} {median(d):5.2f} / {q(d, 0.9):5.2f} / {sum(x > 0.5 for x in d)} of {len(d)} "
                     f"({100 * sum(x > 0.5 for x in d) / len(d):.0f}%)")
    d = [r["printed"][0] - r["same"][0] for r in rows if r["same"]]
    lines.append(f"  18K signed (printed - same): median {median(d):+.2f} pp; printed below same on "
                 f"{sum(x < 0 for x in d)} of {len(d)}")
    lv = [pct(r["base18"][0], r["base18"][1]) for r in rows if r["base18"][0]]
    lines.append(f"  the 18K base: platforms x1.0019 at the reference day's 21:00 against tgju's close of that day: "
                 f"median {median(lv):+.2f}%, 10th/90th {q(lv, 0.1):+.2f} / {q(lv, 0.9):+.2f}%")
    lines.append("")

    def contra(r, band=0.0):
        g0, g1 = r["gap"]
        if g0 is None or g1 is None:
            return None
        rel, dg = r["printed"][0] - r["printed"][3], g1 - g0
        if abs(rel) <= band or abs(dg) <= band:
            return None
        return (rel > 0) != (dg > 0)

    for band in (0.0, 0.1, 0.3):
        c = [contra(r, band) for r in rows]
        c = [x for x in c if x is not None]
        lines.append(f"printed (18K% - fair%) opposite in sign to the discount's change, both beyond {band} pp: "
                     f"{sum(c)} of {len(c)} nights")
    c = [r for r in rows if r["same"] and r["gap"][0] is not None and r["gap"][1] is not None]
    same_c = [(r["same"][0] - r["same"][3] > 0) != (r["gap"][1] - r["gap"][0] > 0) for r in c]
    lines.append(f"  the same test on the same-series set (median 18K% - fair%): {sum(same_c)} of {len(same_c)} "
                 f"(the median is not WallGold, so some remain)")
    lines += ["", "night  ref    | printed 18K world USD fair | same-series 18K world USD fair | discount then->now | contra"]
    for r in rows:
        s = r["same"] or (None,) * 4
        f = lambda x: "  n/a" if x is None else f"{x:+5.2f}"
        g0, g1 = r["gap"]
        lines.append(f"{r['day'][5:]} {r['ref'][5:]} | {' '.join(f(x) for x in r['printed'])} | "
                     f"{' '.join(f(x) for x in s)} | {f(g0)} -> {f(g1)} | {contra(r)}")
    text = "\n".join(lines)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    print(text.encode("ascii", "replace").decode())


if __name__ == "__main__":
    main()
