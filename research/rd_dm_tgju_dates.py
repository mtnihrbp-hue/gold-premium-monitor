"""tgju's Iranian daily rows were dated early until mid-2025 (Track D, 2026-12-10). This module measures the offset and
gives the corrected date.

Found by matching tgju's daily rows against independent, correctly dated series:
- exchange Tether (Tabdeal, Ramzinex, Wallex hourly bars, research/rd_dm_tether.py), from 2021;
- the gold funds' TSETMC prices and fipiran's NAV, from 2018;
- world gold (HistData, and tgju's own "ons", which is dated correctly), through the 18K / dollar ratio, from 2014.

  python research/rd_dm_tgju_dates.py score    # each candidate rule, scored by half-year against every check series
  python research/rd_dm_tgju_dates.py write    # research/data/rd_dm/tgju_more_corrected.json, with tgju's own date kept

The function to use: corrected(key, rows) -> rows with "date" corrected and "date_tgju" kept.
"""
import bisect
import json
import math
import os
import sys
from datetime import date, datetime, timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
IRANIAN = ("geram18", "price_dollar_rl", "crypto-tether-irr", "sekee", "sekeb", "mesghal", "nim", "rob")
# The measured boundaries (research/RD_DATA_MAP.md, section 1):
LAST_SHIFTED = {"crypto-tether-irr": date(2025, 8, 8)}     # the row labelled 08-08 repeats 08-09's close: dropped
LAST_SHIFTED_DEFAULT = date(2025, 8, 6)                     # 18K, the dollar, the coins: 08-06 is the last row before 08-09
FILLER_UNTIL = date(2023, 10, 20)                           # Thursday-labelled rows with high == low before this: no session


# ---------------------------------------------------------------- candidate rules
def rule_none(labels):
    return {d: d for d in labels}


def rule_plus1(labels):
    return {d: d + timedelta(days=1) for d in labels}


def rule_next_row(labels):
    """The row's true session is the next row's label (one row early)."""
    s = sorted(labels)
    return {a: b for a, b in zip(s, s[1:])}


def rule_next_open(labels):
    """The next calendar day that is not a Friday."""
    out = {}
    for d in labels:
        n = d + timedelta(days=1)
        while n.weekday() == 4:
            n += timedelta(days=1)
        out[d] = n
    return out


def rule_hybrid(labels):
    """Each era's own calendar.
    - Where tgju labels Fridays (weekly, 2023-10-27 to 2025-08-01, and October-November 2018), a label is the day
      before the true day: label + 1.
    - Elsewhere (labels Sat-Thu or Sat-Wed, never Friday), a label is the previous session: the true day is the next
      row's label.
    The two agree whenever the next row's label is the next calendar day."""
    s = sorted(labels)
    fridays = [d for d in s if d.weekday() == 4]
    out = {}
    for k, d in enumerate(s):
        a = d + timedelta(days=1)
        b = s[k + 1] if k + 1 < len(s) else None
        if b is None or a == b:
            out[d] = a
            continue
        j = bisect.bisect_left(fridays, d - timedelta(days=21))
        friday_era = j < len(fridays) and fridays[j] <= d + timedelta(days=21)
        out[d] = a if friday_era else b
    return out


def is_filler(row):
    d = date.fromisoformat(row["date"])
    return d <= FILLER_UNTIL and d.weekday() == 3 and row.get("high") == row.get("low") == row.get("close")


def corrected(key, rows):
    """tgju's rows of one series with the true date: {"date": true day, "date_tgju": tgju's label, ...}, oldest first.
    World gold ("ons") and any series not in IRANIAN are returned unchanged (with date_tgju = date). Filler rows and
    the repeated row at the switch are left out; nothing else is dropped or altered."""
    last = LAST_SHIFTED.get(key, LAST_SHIFTED_DEFAULT)
    out = []
    for r in sorted(rows, key=lambda r: r["date"]):
        lab = date.fromisoformat(r["date"])
        row = dict(r, date_tgju=r["date"])
        if key in IRANIAN:
            if key != "crypto-tether-irr" and is_filler(r):
                continue
            if key == "crypto-tether-irr" and lab == last:
                continue                                   # its close is 08-09's, which the next row carries
            if lab <= last:
                row["date"] = (lab + timedelta(days=1)).isoformat()
        out.append(row)
    seen = set()
    for r in out:
        assert r["date"] not in seen, f"{key}: two rows on {r['date']}"
        seen.add(r["date"])
    return out


def rule_final(labels):
    return {d: (d + timedelta(days=1) if d <= LAST_SHIFTED_DEFAULT else d) for d in labels}


RULES = {"none": rule_none, "+1 day": rule_plus1, "next row": rule_next_row, "next non-Friday": rule_next_open,
         "hybrid": rule_hybrid, "final": rule_final}


# ---------------------------------------------------------------- check series
def load_tgju():
    with open(os.path.join(DATA, "tgju_more.json"), encoding="utf-8") as f:
        return json.load(f)


def tether_17h(src="tabdeal"):
    """Exchange Tether at 17:00 Tehran each day (the last hourly bar ending by then)."""
    with open(os.path.join(DATA, "rd_dm", f"tether_{src}_60.json")) as f:
        bars = json.load(f)["bars"]
    out = {}
    for ts, o, h, l, c, v in bars:
        end = datetime(1970, 1, 1) + timedelta(seconds=ts + 3600) + timedelta(hours=3, minutes=30)
        if end.hour <= 17:
            out[end.date()] = c
    return out


def world_17h():
    """World gold at 13:30 UTC (17:00 Tehran), HistData's 15-minute bars."""
    with open(os.path.join(DATA, "rd_of", "xau_15m_hd.json")) as f:
        x = json.load(f)
    out = {}
    for k, v in x.items():
        if k == "_done" or not v:
            continue
        bars = [b for b in v if b[0] <= 13 * 60 + 30]
        if bars:
            out[date.fromisoformat(k)] = bars[-1][4]
    return out


def fund_final(ins="34144395039913458"):
    with open(os.path.join(DATA, "tsetmc_gold_funds.json"), encoding="utf-8") as f:
        rows = json.load(f)[ins]["prices"]
    return {date(int(r["date"][:4]), int(r["date"][4:6]), int(r["date"][6:])): r["final"] for r in rows if r.get("final")}


def changes(series, mapping, ref):
    """Pairs of (log change of the tgju series between consecutive rows, log change of ref between the mapped dates)."""
    labs = sorted(d for d in series if d in mapping)
    xs, ys, when = [], [], []
    for a, b in zip(labs, labs[1:]):
        ta, tb = mapping[a], mapping[b]
        if (b - a).days > 5 or ta not in ref or tb not in ref or ta == tb:
            continue
        xs.append(math.log(series[b] / series[a]))
        ys.append(math.log(ref[tb] / ref[ta]))
        when.append(b)
    return xs, ys, when


def score():
    t = load_tgju()
    g = {date.fromisoformat(r["date"]): r["close"] for r in t["geram18"] if not is_filler(r)}
    u = {date.fromisoformat(r["date"]): r["close"] for r in t["price_dollar_rl"] if not is_filler(r)}
    te = {date.fromisoformat(r["date"]): r["close"] for r in t["crypto-tether-irr"]}
    ratio = {d: g[d] / u[d] for d in set(g) & set(u)}
    checks = [("18K vs exchange Tether", g, tether_17h()), ("dollar vs exchange Tether", u, tether_17h()),
              ("tgju Tether vs exchange Tether", te, tether_17h()), ("18K vs Ayyar's price", g, fund_final()),
              ("18K/dollar vs world gold", ratio, world_17h())]
    for name, s, ref in checks:
        print(f"\n{name}: correlation of daily log changes by half-year, each rule (best marked *)")
        maps = {k: f(sorted(s)) for k, f in RULES.items()}
        for y in range(2014, 2027):
            for h in (0, 1):
                cells = {}
                for k, m in maps.items():
                    xs, ys, when = changes(s, m, ref)
                    sel = [i for i, d in enumerate(when) if d.year == y and (d.month - 1) // 6 == h]
                    if len(sel) >= 40:
                        cells[k] = (np.corrcoef([xs[i] for i in sel], [ys[i] for i in sel])[0, 1], len(sel))
                if cells:
                    best = max(cells, key=lambda k: cells[k][0])
                    print(f"  {y}H{h + 1}: " + "  ".join(f"{k} {v[0]:+.2f}{'*' if k == best else ' '}"
                                                       for k, v in cells.items()) + f"  (n {cells[best][1]})")


def write():
    t = load_tgju()
    out = {k: corrected(k, v) for k, v in t.items()}
    path = os.path.join(DATA, "rd_dm", "tgju_more_corrected.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    for k in t:
        moved = sum(1 for r in out[k] if r["date"] != r["date_tgju"])
        print(f"{k}: {len(t[k])} rows -> {len(out[k])} ({len(t[k]) - len(out[k])} dropped), {moved} re-dated")


if __name__ == "__main__":
    if sys.argv[1] == "score":
        score()
    elif sys.argv[1] == "write":
        write()
