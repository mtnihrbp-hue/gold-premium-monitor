"""Two checks for the owner's morning decisions (the main session, 2026-12-12). Held data only (rd_pr); no Neon.

1. Engineering's NOW preview (branch sp-de-eng-now, 095d167 and f81cbff), replayed independently. The rule:
   - the reference is the previous Tehran day's last scheduled reading that carries WallGold
     (repository.last_scheduled_reading(require="WallGold")), else that day's last scheduled reading, with no
     discount "then";
   - 18K is direction.live_gold_price (the median of the stored platforms x 1.0019) over that row's platforms;
   - world and the dollar come from the same row; the discount's "then" is that row's WallGold gap; the reference
     is not built (tgju's close is used instead) when the row lacks fair, world, the dollar or any platform price
     (lens.reference_from).
   "Now" is each night's stored 21:00 reading (as rd_night_basis.py). Reported:
   (a) the contradiction count: (18K% - fair%) of opposite sign to the discount's change;
   (b) the nights whose chosen row is not the previous day's last scheduled reading, and why;
   (c) the nights the rule cannot build.
2. The move label (bubble_position: the change in the discount's size since the last scheduled run, ranked among the
   settled 30 days' scheduled changes over comparable spans) under band pairs 50/80 (production), 80/95, 75/95, 90/98:
   the shares of normal / large / unusual on the hourly scheduled changes of rd_update_rank.py, and the labels of
   the dollar's catch-ups (the first reading with the live dollar after stale ones, 3d's definition).

Output: data/rd_dm/now_reference.txt.
"""
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
PR = os.path.join(HERE, "data", "rd_pr")
OUT = os.path.join(HERE, "data", "rd_dm", "now_reference.txt")
TEHRAN = timedelta(hours=3, minutes=30)
OFFSET = 0.19
INDEX = "WallGold"
START = "2026-09-29"
WINDOW = timedelta(days=30)
BANDS = ((50, 80), (80, 95), (75, 95), (90, 98))
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def pct(a, b):
    return (a / b - 1) * 100 if a and b else None


def pct_of(v, sorted_values):                       # bubble_position._percentile_of
    return round(100.0 * sum(1 for x in sorted_values if x <= v) / len(sorted_values))


def main():
    snaps = json.load(open(os.path.join(PR, "snapshots.json"), encoding="utf-8"))
    prices = defaultdict(dict)
    for p in json.load(open(os.path.join(PR, "platforms.json"), encoding="utf-8")):
        if p["price_irr"] and float(p["price_irr"]) > 0:
            prices[p["snapshot_id"]][p["platform_name"]] = float(p["price_irr"])
    sched = sorted((s for s in snaps if s["collection_mode"] == "scheduled"), key=lambda s: s["timestamp"])
    by_day = defaultdict(list)
    for s in sched:
        t = datetime.fromisoformat(s["timestamp"]) + TEHRAN
        s["_local"] = t
        by_day[t.date()].append(s)

    def live(s):
        ps = prices.get(s["id"]) or {}
        return median(ps.values()) * (1 + OFFSET / 100) if ps else None

    def gap(s):
        w = (prices.get(s["id"]) or {}).get(INDEX)
        return pct(w, s["fair_price"]) if w and s.get("fair_price") else None

    # ---- 1. the NOW rule
    out("1. NOW against the previous Tehran day's last scheduled reading carrying WallGold (sp-de-eng-now)")
    nights, built, contra, contra01, skipped_gap, not_last, cannot = [], 0, [], 0, [], [], []
    for day in sorted(by_day):
        if day.isoformat() < START:
            continue
        at21 = [s for s in by_day[day] if 20 * 60 + 30 <= s["_local"].hour * 60 + s["_local"].minute <= 21 * 60 + 45]
        if not at21:
            continue
        now = at21[0]
        nights.append(day)
        prev = by_day.get(day - timedelta(days=1)) or []
        if not prev:
            cannot.append((day, "no scheduled reading on the previous day"))
            continue
        carrying = [s for s in prev if (prices.get(s["id"]) or {}).get(INDEX)]
        row = carrying[-1] if carrying else prev[-1]
        if row is not prev[-1]:
            missing_after = [s["_local"].strftime("%H:%M") for s in prev if s["_local"] > row["_local"]]
            not_last.append((day, row["_local"].strftime("%H:%M"), prev[-1]["_local"].strftime("%H:%M"),
                             f"WallGold absent at {', '.join(missing_after)}"))
        if not (row.get("fair_price") and row.get("world_gold_usd") and row.get("usd_irr") and prices.get(row["id"])):
            lack = [k for k, v in (("fair", row.get("fair_price")), ("world", row.get("world_gold_usd")),
                                   ("usd", row.get("usd_irr")), ("prices", prices.get(row["id"]))) if not v]
            cannot.append((day, f"the row of {row['_local']:%m-%d %H:%M} lacks {', '.join(lack)}"))
            continue
        built += 1
        p18 = pct(live(now), live(row))
        pw, pu = pct(now["world_gold_usd"], row["world_gold_usd"]), pct(now["usd_irr"], row["usd_irr"])
        pf = pct(now["fair_price"], row["fair_price"])
        g0, g1 = gap(row), gap(now)
        if g0 is None or g1 is None:
            skipped_gap.append((day, "no discount then" if g0 is None else "no discount now"))
            continue
        rel, dg = p18 - pf, g1 - g0
        if (rel > 0) != (dg > 0):
            contra.append((day, row["_local"].strftime("%m-%d %H:%M"), p18, pw, pu, pf, g0, g1))
            if abs(rel) > 0.1 and abs(dg) > 0.1:
                contra01 += 1
    times = Counter()
    for day in nights:
        prev = by_day.get(day - timedelta(days=1)) or []
        carrying = [s for s in prev if (prices.get(s["id"]) or {}).get(INDEX)]
        if prev:
            times[(carrying[-1] if carrying else prev[-1])["_local"].strftime("%H:%M")[:2] + ":xx"] += 1
    out(f"   nights with a 21:00 reading from {START}: {len(nights)}; reference built {built}; "
        f"the discount's change computable on {built - len(skipped_gap)}")
    out(f"   the chosen row's Tehran hour: " + ", ".join(f"{k} {v}" for k, v in sorted(times.items())))
    out(f"(a) contradictions: {len(contra)} of {built - len(skipped_gap)}; with both moves beyond 0.1 pp: {contra01}")
    for c in contra:
        out(f"      {c[0]} ref {c[1]}: 18K {c[2]:+.2f} world {c[3]:+.2f} USD {c[4]:+.2f} fair {c[5]:+.2f}; "
            f"discount {c[6]:+.2f} -> {c[7]:+.2f}; WallGold {c[7] - c[6] + c[5]:+.2f}% approx vs 18K {c[2]:+.2f}%")
    out(f"(b) nights whose chosen row is not the previous day's last scheduled reading: {len(not_last)}")
    for d, chosen, last, why in not_last:
        out(f"      {d}: chose {chosen}, last {last}; {why}")
    out(f"(c) nights the rule cannot build: {len(cannot)}")
    for d, why in cannot:
        out(f"      {d}: {why}")
    for d, why in skipped_gap:
        out(f"      {d}: built, but {why}")

    # ---- 2. the move label under other bands
    out("\n2. The move label on hourly scheduled-to-scheduled changes, by band pair (large from / unusual from)")
    rows = []
    for s in sched:
        g = gap(s)
        if g is not None and s.get("usd_irr"):
            rows.append({"ts": datetime.fromisoformat(s["timestamp"]), "day": s["_local"].date(),
                         "hour": s["_local"].hour + s["_local"].minute / 60, "usd": float(s["usd_irr"]), "g": g})
    days = sorted({r["day"] for r in rows})
    per = defaultdict(list)
    for r in rows:
        per[r["day"]].append(r)
    allrows = sorted((s for s in snaps if s.get("usd_irr")), key=lambda s: s["timestamp"])
    last_usd = {}
    for s in allrows:                                   # yesterday's dollar: the last reading of the day before, any mode
        last_usd[(datetime.fromisoformat(s["timestamp"]) + TEHRAN).date()] = float(s["usd_irr"])
    for k, d in enumerate(days):
        yest = last_usd.get(d - timedelta(days=1))
        rs = per[d]
        live_usd = next((r["usd"] for r in rs if 11 <= r["hour"] < 13 and r["usd"] != yest), None)
        if live_usd is None:
            live_usd = next((r["usd"] for r in rs if r["hour"] >= 13), None)
        for r in rs:
            r["stale"] = bool(yest and r["hour"] < 13 and r["usd"] == yest and live_usd is not None and live_usd != yest)
    ranked = []
    for i in range(1, len(rows)):
        r0, r1 = rows[i - 1], rows[i]
        span = (r1["ts"] - r0["ts"]).total_seconds() / 3600
        if not 0.5 <= span <= 2.0:
            continue
        end = datetime.combine(r1["day"], datetime.min.time()) - TEHRAN
        settled = [x for x in rows if end - WINDOW <= x["ts"] < end]
        if len(settled) < 30:
            continue
        moves = sorted(abs(abs(settled[j + 1]["g"]) - abs(settled[j]["g"])) for j in range(len(settled) - 1)
                       if 0.5 <= (settled[j + 1]["ts"] - settled[j]["ts"]).total_seconds() / 3600 <= 2.0)
        if len(moves) < 20:
            continue
        p = pct_of(abs(abs(r1["g"]) - abs(r0["g"])), moves)
        ranked.append((p, r0["stale"] and not r1["stale"] and r1["day"] == r0["day"], abs(abs(r1["g"]) - abs(r0["g"]))))
    n, nc = len(ranked), sum(c for _, c, _ in ranked)
    out(f"   changes ranked: {n}; the dollar catching up: {nc}")
    for lo, hi in BANDS:
        lab = lambda p: "normal" if p < lo else "large" if p < hi else "unusual"
        cnt = Counter(lab(p) for p, _, _ in ranked)
        cc = Counter(lab(p) for p, c, _ in ranked if c)
        sizes = {k: median([sz for p, _, sz in ranked if lab(p) == k]) for k in ("large", "unusual") if cnt[k]}
        out(f"   {lo}/{hi}: normal {cnt['normal']} ({cnt['normal'] / n:.0%}), large {cnt['large']} ({cnt['large'] / n:.0%}), "
            f"unusual {cnt['unusual']} ({cnt['unusual'] / n:.0%}); catch-ups normal {cc['normal']}, large {cc['large']}, "
            f"unusual {cc['unusual']}; median size large {sizes.get('large', float('nan')):.2f} pp, "
            f"unusual {sizes.get('unusual', float('nan')):.2f} pp")
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
