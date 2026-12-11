"""/Analyze's 3-day line at the hour of the pull (RD_DATA_MAP 9.7; the main session, 2026-12-12). Held data only.

The 3-day line (analysis/nightly.three_day_line): base = the NOW 18K figure (direction.live_gold_price: the
platforms' median x 1.0019); "higher" = the check above the base; the floor = base x exp(Q_LOW x sigma x sqrt 3),
Q_LOW -1.11, sigma the calm model's daily volatility (main._calm_sigma: the forward ledger's last line, at most 5
days old). Resolved as 106.3 does (nightly.score, trading_nights_after): the check is the 21:00 reading three trade
nights later (Friday does not count).

Bases: the stored scheduled reading at 10:00, 13:00, 17:00 and 21:00 Tehran (within 30 minutes of the hour) of the
same day, each checked against the same 21:00 reading 3 trade nights on, over the same nights (every hour present).

sigma: the forward ledger's calm_daily_vol (origin/forward-ledger, data/shadow_ledger*.jsonl; lines from 2026-10-29),
the last line dated before the base's day, at most 5 days old, as production reads it. Before the ledger existed
there is no production sigma: the floor is reported on ledger nights, and separately with a stand-in (exp of the
calm model's X forecast, research/data/calm_forecasts_b.json, the last date before the day), labelled as such.

Spans: from 2026-09-29 as asked, and from the first stored reading (2026-08) as an extension, labelled.
Output: data/rd_dm/analyze_hours.txt.
"""
import json
import math
import os
import subprocess
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
PR = os.path.join(HERE, "data", "rd_pr")
OUT = os.path.join(HERE, "data", "rd_dm", "analyze_hours.txt")
TEHRAN = timedelta(hours=3, minutes=30)
OFFSET, Q_LOW, FRIDAY = 0.19, -1.11, 4
HOURS = (10, 13, 17, 21)
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def trading_nights_after(day, nights):          # analysis/nightly.trading_nights_after
    while nights:
        day += timedelta(days=1)
        if day.weekday() != FRIDAY:
            nights -= 1
    return day


def ledger():
    lines = []
    for f in ("data/shadow_ledger.jsonl", "data/shadow_ledger_v2.jsonl"):
        txt = subprocess.run(["git", "show", f"origin/forward-ledger:{f}"], capture_output=True, text=True,
                             cwd=HERE, encoding="utf-8").stdout
        lines += [json.loads(x) for x in txt.splitlines() if x.strip()]
    return {date.fromisoformat(x["date"]): float(x["calm_daily_vol"]) for x in lines if x.get("calm_daily_vol")}


def main():
    snaps = json.load(open(os.path.join(PR, "snapshots.json"), encoding="utf-8"))
    prices = defaultdict(list)
    for p in json.load(open(os.path.join(PR, "platforms.json"), encoding="utf-8")):
        if p["price_irr"] and float(p["price_irr"]) > 0:
            prices[p["snapshot_id"]].append(float(p["price_irr"]))
    at = {}                                      # (day, hour) -> the 18K figure of the reading nearest the hour
    for s in snaps:
        if s["collection_mode"] != "scheduled" or not prices.get(s["id"]):
            continue
        t = datetime.fromisoformat(s["timestamp"]) + TEHRAN
        for h in HOURS:
            dmin = abs((t.hour * 60 + t.minute) - h * 60)
            if dmin <= 30 and ((t.date(), h) not in at or dmin < at[(t.date(), h)][0]):
                at[(t.date(), h)] = (dmin, median(prices[s["id"]]) * (1 + OFFSET / 100))
    led = ledger()
    calm = json.load(open(os.path.join(HERE, "data", "calm_forecasts_b.json"), encoding="utf-8"))
    calm = {date.fromisoformat(k): math.exp(v["X"]) for k, v in calm.items() if v.get("X") is not None}

    def sigma_ledger(day):
        ks = [k for k in led if k < day and (day - k).days <= 5]
        return led[max(ks)] if ks else None

    def sigma_stand_in(day):
        ks = [k for k in calm if k < day and (day - k).days <= 5]
        return calm[max(ks)] if ks else None

    days = sorted({d for d, _ in at})
    for label, start in (("from 2026-09-29 (asked)", date(2026, 9, 29)), ("from the first reading (extension)", days[0])):
        rows = []
        for d in days:
            if d < start or not all((d, h) in at for h in HOURS):
                continue
            due = trading_nights_after(d, 3)
            if (due, 21) not in at:
                continue
            rows.append((d, due, {h: at[(d, h)][1] for h in HOURS}, at[(due, 21)][1]))
        out(f"\n{label}: nights with all four bases and a check: {len(rows)} "
            f"({rows[0][0]} to {rows[-1][0]}; checks to {rows[-1][1]})" if rows else f"\n{label}: none")
        if not rows:
            continue
        out("   base hour | higher        | above the floor, ledger sigma | above the floor, stand-in sigma (pre-ledger nights)")
        for h in HOURS:
            hi = [c > b[h] for _, _, b, c in rows]
            fl_l, fl_s = [], []
            for d, _, b, c in rows:
                sl = sigma_ledger(d)
                if sl:
                    fl_l.append(c > b[h] * math.exp(Q_LOW * sl * math.sqrt(3)))
                else:
                    ss = sigma_stand_in(d)
                    if ss:
                        fl_s.append(c > b[h] * math.exp(Q_LOW * ss * math.sqrt(3)))
            fmt = lambda xs: f"{sum(xs)} of {len(xs)} ({sum(xs) / len(xs):.0%})" if xs else "none"
            out(f"   {h:02d}:00     | {fmt(hi):13s} | {fmt(fl_l):29s} | {fmt(fl_s)}")
        # the base's own move from the hour to 21:00 the same day, which is what separates the hours
        for h in HOURS[:-1]:
            mv = [(b[21] / b[h] - 1) * 100 for _, _, b, _ in rows]
            out(f"   the same day's 21:00 against its {h:02d}:00: median {median(mv):+.2f}%, "
                f"higher at 21:00 on {sum(x > 0 for x in mv)} of {len(mv)}; |move| median {median(abs(x) for x in mv):.2f}%")
        disagree = {h: sum((c > b[h]) != (c > b[21]) for _, _, b, c in rows) for h in HOURS[:-1]}
        out("   nights where the hour's 'higher' verdict differs from the 21:00 base's: "
            + ", ".join(f"{h:02d}:00 {n}" for h, n in disagree.items()))
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
