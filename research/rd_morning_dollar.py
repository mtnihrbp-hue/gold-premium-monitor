"""The morning readings (SP-D 125.2 #5): how many stored readings carry the previous day's dollar, and how much they
move the deep-discount threshold and the valuation rank pool.

Data: production's readings cached in research/data/rd_pr/ (snapshots.json, platforms.json: every snapshot to
2026-12-10 21:49, ids 1-1839; read once from Neon by rd_pr_neon.py). Nothing is read from Neon here.

Definitions, fixed before the run:
- Tehran time = UTC + 3:30 (src/timeutil.py). A reading's day is its Tehran date.
- Yesterday's dollar: usd_irr of the last reading before the day's first reading.
- The day's live dollar, by production's rule (analysis/confirmation.py: not live before 11:00; 11:00-13:00 live only
  if moved since the open; live from 13:00): the first reading from 11:00 whose dollar differs from yesterday's, if
  one comes before 13:00; else the first reading from 13:00.
- STALE: a reading before 11:00 (block "morning") or from 11:00 to 13:00 (block "noon") whose dollar equals
  yesterday's, on a day whose live dollar differs from yesterday's. Equal on a day whose live dollar also equals it
  is "unchanged", not stale: the dollar did not move.
- Re-priced: fair value is world gold x the dollar, so a stale reading's fair is scaled by live / stale; its gap on
  the index basis (WallGold, platforms.INDEX_PLATFORM) and its stored premium_percent are recomputed from it.

The pools, as production builds them (analysis/bubble_position.py, git main):
- Deep-discount threshold: reference_readings(basis_series) over the 30 days before the Tehran day (settled,
  user rows out), the 85th percentile of the discount sizes; the basis is WallGold's price against fair.
- Valuation rank: resolve_decision_valuation's pool, the stored premium_percent over the same window; each scheduled
  non-user reading ranked against it (_percentile_of) and classified (classify_valuation, CHEAP 40 / EXPENSIVE 80,
  buy -1.5 / sell +3.0, config.json), MIN_OBSERVATIONS 30.
Each is computed three ways: as stored; stale readings re-priced; stale readings dropped.

-> research/data/rd_dm/morning_dollar.txt
    python research/rd_morning_dollar.py
"""
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PR = os.path.join(HERE, "data", "rd_pr")
sys.stdout.reconfigure(encoding="utf-8")
OFFSET = timedelta(hours=3, minutes=30)
WINDOW = timedelta(days=30)
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def pct_at(sorted_values, p):                       # bubble_position._value_at_percentile
    i = int(p / 100.0 * len(sorted_values))
    return sorted_values[max(0, min(len(sorted_values) - 1, i))]


def pct_of(v, sorted_values):                       # bubble_position._percentile_of
    return round(100.0 * sum(1 for x in sorted_values if x <= v) / len(sorted_values))


def classify(p, prem):                              # caluclator.valuation.classify_valuation, production's bounds
    if p is None or prem is None:
        return "UNKNOWN"
    if p < 40 and prem <= -1.5:
        return "CHEAP"
    if p >= 80 and prem >= 3.0:
        return "EXPENSIVE"
    return "FAIR"


def main():
    snaps = json.load(open(os.path.join(PR, "snapshots.json"), encoding="utf-8"))
    plat = json.load(open(os.path.join(PR, "platforms.json"), encoding="utf-8"))
    wall = {p["snapshot_id"]: p["price_irr"] for p in plat if p["platform_name"] == "WallGold" and p.get("price_irr")}
    rows = []
    for s in snaps:
        if s.get("usd_irr") is None:
            continue
        ts = datetime.fromisoformat(s["timestamp"])
        loc = ts + OFFSET
        rows.append({"id": s["id"], "ts": ts, "day": loc.date(), "hour": loc.hour + loc.minute / 60, "mode": s.get("collection_mode"),
                     "usd": float(s["usd_irr"]), "fair": s.get("fair_price"), "prem": s.get("premium_percent"),
                     "wall": wall.get(s["id"])})
    rows.sort(key=lambda r: r["ts"])
    out(f"Readings with a dollar: {len(rows)}, {rows[0]['day']} to {rows[-1]['day']} (Tehran days); user rows {sum(r['mode'] == 'user' for r in rows)}")

    by_day = defaultdict(list)
    for r in rows:
        by_day[r["day"]].append(r)
    days = sorted(by_day)
    status = Counter()
    per_block = Counter()
    live_of = {}
    for k, d in enumerate(days):
        if k == 0:
            continue
        yest = by_day[days[k - 1]][-1]["usd"]
        rs = by_day[d]
        live = next((r["usd"] for r in rs if 11 <= r["hour"] < 13 and r["usd"] != yest), None)
        if live is None:
            live = next((r["usd"] for r in rs if r["hour"] >= 13), None)
        live_of[d] = (yest, live)
        for r in rs:
            block = "morning" if r["hour"] < 11 else "noon" if r["hour"] < 13 else None
            if block is None:
                continue
            per_block[block] += 1
            if r["usd"] != yest:
                r["state"] = "moved"
            elif live is None:
                r["state"] = "no live reading that day"
            elif live == yest:
                r["state"] = "unchanged (the dollar did not move that day)"
            else:
                r["state"] = "STALE"
                r["live"] = live
            status[(block, r["state"])] += 1
    out("\nReadings before 13:00 Tehran, by block and state:")
    for block in ("morning", "noon"):
        out(f"   {block} ({'before 11:00' if block == 'morning' else '11:00-13:00'}): {per_block[block]} readings")
        for (b, s), n in sorted(status.items()):
            if b == block:
                out(f"      {s:45s} {n:5d}  ({n / per_block[block]:.0%})")
    stale = [r for r in rows if r.get("state") == "STALE"]
    if stale:
        gap = np.array([100 * (r["live"] / r["usd"] - 1) for r in stale])
        out(f"   STALE readings: {len(stale)} on {len({r['day'] for r in stale})} days; non-user {sum(r['mode'] != 'user' for r in stale)};"
            f" the live dollar against the stale one: median {np.median(gap):+.2f}%, 10th-90th {np.percentile(gap, 10):+.2f}% to"
            f" {np.percentile(gap, 90):+.2f}%, largest {gap[np.argmax(np.abs(gap))]:+.2f}%")
        out("   by month: " + ", ".join(f"{m} {n}" for m, n in sorted(Counter(str(r['day'])[:7] for r in stale).items())))

    # gaps per reading, three ways
    def variants(r):
        g = (r["wall"] / r["fair"] - 1) * 100 if r["wall"] and r["fair"] else None
        p = r["prem"]
        if r.get("state") != "STALE":
            return (g, g, g), (p, p, p)
        k = r["live"] / r["usd"]                 # fair scales with the dollar
        g2 = (r["wall"] / (r["fair"] * k) - 1) * 100 if g is not None else None
        p2 = ((1 + p / 100) / k - 1) * 100 if p is not None else None
        return (g, g2, None), (p, p2, None)
    V = {r["id"]: variants(r) for r in rows}

    out("\nThe deep-discount threshold (85th percentile of the discount sizes, WallGold basis, 30 settled days, user out),"
        " per Tehran day: as stored / stale re-priced / stale dropped")
    thr = []
    for d in days:
        end = datetime.combine(d, datetime.min.time()) - OFFSET      # the local midnight in UTC
        pool = [r for r in rows if end - WINDOW <= r["ts"] < end and r["mode"] != "user"]
        t3 = []
        for w in range(3):
            sizes = sorted(-V[r["id"]][0][w] for r in pool if V[r["id"]][0][w] is not None and V[r["id"]][0][w] < 0)
            t3.append(pct_at(sizes, 85) if len(sizes) >= 30 else None)
        if all(t is not None for t in t3):
            thr.append((d, *t3, sum(1 for r in pool if r.get("state") == "STALE"), len(pool)))
    if thr:
        a = np.array([[x[1], x[2], x[3]] for x in thr])
        for w, name in ((1, "re-priced"), (2, "dropped")):
            dlt = a[:, w] - a[:, 0]
            out(f"   {name:9s} minus stored: {len(thr)} days {thr[0][0]} to {thr[-1][0]}; differs on {np.sum(np.abs(dlt) > 1e-9)} days;"
                f" median {np.median(dlt):+.3f} pp, mean |d| {np.mean(np.abs(dlt)):.3f} pp, largest {dlt[np.argmax(np.abs(dlt))]:+.3f} pp")
        out("   the last 8 days: " + "; ".join(f"{x[0]} {x[1]:.2f}/{x[2]:.2f}/{x[3]:.2f} (stale {x[4]} of {x[5]})" for x in thr[-8:]))
        out("   monthly firsts: " + "; ".join(f"{x[0]} {x[1]:.2f}/{x[2]:.2f}/{x[3]:.2f} (stale {x[4]} of {x[5]})"
                                         for x in thr if x[0].day <= 1 or x is thr[0]))

    out("\nThe valuation rank (stored premium_percent, 30 settled days, user out), every scheduled or unlabelled non-user"
        " reading ranked as production ranks it")
    changed_pool = changed_own = changed_any = scored = 0
    rank_moves = []
    trans = Counter()
    for r in rows:
        if r["mode"] == "user" or r["prem"] is None:
            continue
        end = datetime.combine(r["day"], datetime.min.time()) - OFFSET
        pool = [x for x in rows if end - WINDOW <= x["ts"] < end and x["mode"] != "user" and x["prem"] is not None]
        if len(pool) < 30:
            continue
        scored += 1
        stored = sorted(V[x["id"]][1][0] for x in pool)
        fixed = sorted(V[x["id"]][1][1] for x in pool)
        own0, own1 = V[r["id"]][1][0], V[r["id"]][1][1]
        s0 = classify(pct_of(own0, stored), own0)
        s_pool = classify(pct_of(own0, fixed), own0)         # the pool re-priced, the reading as stored
        s_all = classify(pct_of(own1, fixed), own1)          # both re-priced
        rank_moves.append(pct_of(own0, fixed) - pct_of(own0, stored))
        changed_pool += s_pool != s0
        changed_own += (r.get("state") == "STALE") and s_all != s_pool
        changed_any += s_all != s0
        if s_all != s0:
            trans[(s0, s_all)] += 1
    rm = np.array(rank_moves)
    out(f"   readings scored: {scored}; rank moved by the pool's re-pricing on {np.sum(rm != 0)} ({np.mean(rm != 0):.0%}),"
        f" median |move| {np.median(np.abs(rm[rm != 0])) if np.any(rm != 0) else 0:.0f} points, largest {rm[np.argmax(np.abs(rm))]:+d}")
    out(f"   valuation state changed: by the pool alone {changed_pool}; by a stale reading's own re-pricing {changed_own};"
        f" in all {changed_any} of {scored} ({changed_any / scored:.1%})")
    out("   transitions (stored -> re-priced): " + ", ".join(f"{a}->{b} {n}" for (a, b), n in trans.most_common()))
    with open(os.path.join(HERE, "data", "rd_dm", "morning_dollar.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
