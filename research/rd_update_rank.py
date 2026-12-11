"""UPDATE's research-bearing lines and the stale morning dollar (RD_DATA_MAP 3d, 9.2).

UPDATE prints, from analysis/bubble_position.resolve_relative_valuation (origin/main):
- the discount on WallGold against fair, now;
- "Bigger than X% of the last 30 days": 100 - the percentile of the current WallGold gap among the settled 30 days'
  scheduled readings (non-user when fewer than 30 scheduled or under 14 days);
- the move label of the gap's change since the last scheduled run: its rank among changes over comparable spans
  (MOVE_INTERVAL_FACTOR 2), "a normal move" under the 50th percentile, "a large move" to the 80th, "unusually large".

Asked: how much the stale morning readings (3d's definition, the same code) move each, for the readings UPDATE
itself answers (user rows) and for every reading:
1. a stale reading's own discount against its re-pricing on the day's live dollar;
2. "Bigger than": stored / pool re-priced / pool without the stale readings, the reading as stored;
3. the move label: how often a scheduled-to-scheduled change labelled large or unusually large is the dollar catching
   up (the first reading with the live dollar after stale ones).
Reads rd_pr only. Output: data/rd_dm/update_rank.txt.
"""
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PR = os.path.join(HERE, "data", "rd_pr")
OUT = os.path.join(HERE, "data", "rd_dm", "update_rank.txt")
OFFSET = timedelta(hours=3, minutes=30)
WINDOW = timedelta(days=30)
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def pct_of(v, sorted_values):                       # bubble_position._percentile_of
    return round(100.0 * sum(1 for x in sorted_values if x <= v) / len(sorted_values))


def label(p):
    return "normal" if p < 50 else "large" if p < 80 else "unusual"


def main():
    snaps = json.load(open(os.path.join(PR, "snapshots.json"), encoding="utf-8"))
    plat = json.load(open(os.path.join(PR, "platforms.json"), encoding="utf-8"))
    wall = {p["snapshot_id"]: p["price_irr"] for p in plat if p["platform_name"] == "WallGold" and p.get("price_irr")}
    rows = []
    for s in snaps:
        if s.get("usd_irr") is None or not s.get("fair_price") or s["id"] not in wall:
            continue
        ts = datetime.fromisoformat(s["timestamp"])
        loc = ts + OFFSET
        rows.append({"id": s["id"], "ts": ts, "day": loc.date(), "hour": loc.hour + loc.minute / 60,
                     "mode": s.get("collection_mode"), "usd": float(s["usd_irr"]), "fair": float(s["fair_price"]),
                     "g": (wall[s["id"]] / float(s["fair_price"]) - 1) * 100})
    rows.sort(key=lambda r: r["ts"])
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["day"]].append(r)
    days = sorted(by_day)
    # 3d's definition, verbatim in effect: before 13:00, yesterday's dollar, on a day whose live dollar differs
    for k, d in enumerate(days[1:], 1):
        yest = by_day[days[k - 1]][-1]["usd"]
        rs = by_day[d]
        live = next((r["usd"] for r in rs if 11 <= r["hour"] < 13 and r["usd"] != yest), None)
        if live is None:
            live = next((r["usd"] for r in rs if r["hour"] >= 13), None)
        for r in rs:
            if r["hour"] < 13 and r["usd"] == yest and live is not None and live != yest:
                r["stale"] = True
                r["g2"] = (r["g"] / 100 + 1) / (live / r["usd"]) * 100 - 100
    for r in rows:
        r.setdefault("stale", False)
        r.setdefault("g2", r["g"])
    out(f"WallGold readings with a dollar: {len(rows)}, {rows[0]['day']} to {rows[-1]['day']}; user {sum(r['mode'] == 'user' for r in rows)};"
        f" stale {sum(r['stale'] for r in rows)} (user {sum(r['stale'] and r['mode'] == 'user' for r in rows)})")

    # 1. the stale reading's own discount
    out("\n1. A stale reading's printed discount minus its re-pricing on the live dollar, pp (size of the discount):")
    for who, sel in (("user rows (UPDATE's answers)", lambda r: r["mode"] == "user"), ("all rows", lambda r: True)):
        d = np.array([abs(r["g"]) - abs(r["g2"]) for r in rows if r["stale"] and sel(r)])
        if len(d):
            out(f"   {who}: n {len(d)}; median {np.median(d):+.2f}, 10th/90th {np.percentile(d, 10):+.2f} / {np.percentile(d, 90):+.2f},"
                f" largest {d[np.argmax(np.abs(d))]:+.2f}; over 0.25 pp {np.mean(np.abs(d) > 0.25):.0%}")
    hours = Counter(int(r["hour"]) for r in rows if r["mode"] == "user")
    morning = sum(n for h, n in hours.items() if h < 11)
    out(f"   user rows before 11:00: {morning} of {sum(hours.values())}; stale among them "
        f"{sum(1 for r in rows if r['mode'] == 'user' and r['hour'] < 11 and r['stale'])}")

    # 2. Bigger than
    out("\n2. 'Bigger than X%': stored pool / pool re-priced / pool without the stale readings; the reading as stored")
    res = defaultdict(list)
    for r in rows:
        end = datetime.combine(r["day"], datetime.min.time()) - OFFSET
        settled = [x for x in rows if end - WINDOW <= x["ts"] < end and x["mode"] != "user"]
        sched = [x for x in settled if x["mode"] == "scheduled"]
        pool = sched if len(sched) >= 30 and len({x["day"] for x in sched}) >= 14 else settled
        if len(pool) < 30:
            continue
        a = sorted(x["g"] for x in pool)
        b = sorted(x["g2"] for x in pool)
        c = sorted(x["g"] for x in pool if not x["stale"])
        own_fixed = r["g2"]
        bt = [100 - pct_of(r["g"], a), 100 - pct_of(r["g"], b), 100 - pct_of(r["g"], c), 100 - pct_of(own_fixed, b)]
        key = "user" if r["mode"] == "user" else "non-user"
        res[key].append(bt)
    for key in ("user", "non-user"):
        x = np.array(res[key])
        if not len(x):
            continue
        for j, name in ((1, "pool re-priced"), (2, "pool without stale"), (3, "reading and pool re-priced")):
            dl = x[:, j] - x[:, 0]
            out(f"   {key:8s} {name:27s}: n {len(x)}; moved on {np.mean(dl != 0):.0%}; median |move| "
                f"{np.median(np.abs(dl[dl != 0])) if np.any(dl != 0) else 0:.0f}; 90th {np.percentile(np.abs(dl), 90):.0f}; largest {dl[np.argmax(np.abs(dl))]:+d} points")

    # 3. the move label: scheduled-to-scheduled changes, ranked as production ranks them
    out("\n3. The move label on scheduled-to-scheduled changes (hourly spans), and the dollar catching up")
    sched = [r for r in rows if r["mode"] == "scheduled"]
    labs = Counter()
    catch = Counter()
    for i in range(1, len(sched)):
        r0, r1 = sched[i - 1], sched[i]
        span = (r1["ts"] - r0["ts"]).total_seconds() / 3600
        if not 0.5 <= span <= 2.0:
            continue
        end = datetime.combine(r1["day"], datetime.min.time()) - OFFSET
        settled = [x for x in sched if end - WINDOW <= x["ts"] < end]
        if len(settled) < 30:
            continue
        moves = sorted(abs(abs(settled[j + 1]["g"]) - abs(settled[j]["g"])) for j in range(len(settled) - 1)
                       if 0.5 <= (settled[j + 1]["ts"] - settled[j]["ts"]).total_seconds() / 3600 <= 2.0)
        if len(moves) < 20:
            continue
        lab = label(pct_of(abs(abs(r1["g"]) - abs(r0["g"])), moves))
        is_catch = r0["stale"] and not r1["stale"] and r1["day"] == r0["day"]
        labs[lab] += 1
        catch[(lab, is_catch)] += 1
    total = sum(labs.values())
    for lab in ("normal", "large", "unusual"):
        out(f"   {lab:8s}: {labs[lab]} of {total} ({labs[lab] / total:.0%}); the dollar catching up: {catch[(lab, True)]}")
    n_catch = sum(v for (l, c), v in catch.items() if c)
    out(f"   catch-up changes: {n_catch}; labelled large or unusual: {catch[('large', True)] + catch[('unusual', True)]}")
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
