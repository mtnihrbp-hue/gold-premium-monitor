"""Research's one 18K series from 2026-12-11: production's own tgju fetch (the main session's decision; CLAUDE.md's
"one definition"), on its true dates with the filler rows dropped (rd_dm_tgju_dates.corrected).

Production's fetch: collector.tgju.fetch_daily_candles paged from the start (asc), INVALID candles out
(validation.data.classify_daily_candle), the first copy of a date kept, days before today -- the construction
SP_D_HANDOFF.md 37.4 used. tgju_history.json holds the same values on every common label (rd_dm_pattern_record.py).
The dollar is read by production through the same collector and is taken the same way.

Writes, under research/data/rd_dm/:
- tgju_prod_raw.json        production's fetch of geram18 and price_dollar_rl, tgju's labels (cache)
- tgju_prod_corrected.json  tgju_more_corrected.json with geram18 and price_dollar_rl replaced by production's,
                            corrected; the other series (coins, Tether, ons) as they were
- tgju_prod18_corrected.json the same with only geram18 replaced (to attribute a move to 18K or the dollar)
- tgju_revisions.json       every label where tgju_more.json's close differs from production's: tgju's revisions

    python research/rd_dm_prod_series.py [--refetch]
"""
import json
import os
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
DM = os.path.join(HERE, "data", "rd_dm")
sys.stdout.reconfigure(encoding="utf-8")

import rd_dm_tgju_dates as T  # noqa: E402

KEYS = ("geram18", "price_dollar_rl")


def save(path, obj):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def fetch(key):
    import requests
    _get = requests.get

    def get(*a, **k):                         # tgju directly, not through Windows' proxy setting
        s = requests.Session()
        s.trust_env = False
        return s.get(*a, **k)
    requests.get = get
    try:
        from collector.tgju import fetch_daily_candles
        out, start = [], 0
        while True:
            rows = fetch_daily_candles(key, 1000, start=start, order="asc")
            out += rows
            if len(rows) < 1000:
                break
            start += 1000
    finally:
        requests.get = _get
    return out


def as_production(candles):
    from validation.data import classify_daily_candle
    from timeutil import local_date
    today = local_date(datetime.utcnow())
    seen = {}
    for c in candles:
        dd = date.fromisoformat(c["date"])
        if dd >= today or classify_daily_candle(c) == "INVALID" or dd in seen:
            continue
        seen[dd] = {k: c[k] for k in ("date", "open", "high", "low", "close")}
    return [seen[x] for x in sorted(seen)]


def main():
    raw_path = os.path.join(DM, "tgju_prod_raw.json")
    if "--refetch" in sys.argv or not os.path.exists(raw_path):
        raw = {k: as_production(fetch(k)) for k in KEYS}
        save(raw_path, raw)
    else:
        raw = json.load(open(raw_path, encoding="utf-8"))
    more = T.load_tgju()
    base = json.load(open(os.path.join(DM, "tgju_more_corrected.json"), encoding="utf-8"))
    rev = {}
    for k in KEYS:
        p = {r["date"]: r for r in raw[k]}
        m = {r["date"]: r for r in more[k]}
        common = sorted(set(p) & set(m))
        rev[k] = [{"label": x, "tgju_more": float(m[x]["close"]), "production": float(p[x]["close"])}
                  for x in common if abs(float(m[x]["close"]) - float(p[x]["close"])) > 0.5]
        print(f"{k}: production {len(p)} rows {min(p)} to {max(p)}; tgju_more {len(m)} to {max(m)}; "
              f"{len(common)} common labels, {len(rev[k])} closes revised; only in tgju_more {len(set(m) - set(p))}")
    save(os.path.join(DM, "tgju_revisions.json"), rev)
    both = dict(base, **{k: T.corrected(k, raw[k]) for k in KEYS})
    only18 = dict(base, geram18=T.corrected("geram18", raw["geram18"]))
    save(os.path.join(DM, "tgju_prod_corrected.json"), both)
    save(os.path.join(DM, "tgju_prod18_corrected.json"), only18)
    for k in KEYS:
        print(f"   corrected {k}: {len(raw[k])} rows -> {len(both[k])} ({len(raw[k]) - len(both[k])} dropped), "
              f"{sum(r['date'] != r['date_tgju'] for r in both[k])} re-dated, to {both[k][-1]['date']}")


if __name__ == "__main__":
    main()
