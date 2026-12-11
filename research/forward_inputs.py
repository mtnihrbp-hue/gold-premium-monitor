"""The forward test's version 3 inputs (RD_DATA_MAP.md 2.3, frozen 2026-12-11): the research panel on true dates.

- **18K and the dollar** come from production's own fetch, `collector.tgju.fetch_daily_candles` paged from the start,
  invalid candles out, the first copy of a date kept, days before today only (the construction SP_D_HANDOFF.md 37.4
  used; research's `rd_dm_prod_series.py`). It replaces `fetch_tgju_more.py`'s endpoint for those two series, which
  revised 291 of 18K's closes.
- **Coins, Tether, the mesghal and world gold** come from `tgju_more.json` as before.
- **Every series goes through `tgju_dates.corrected`**: true dates, filler rows out.
- **The panel** is `build_panel.build`'s own rules on those series; the other columns (fixed income, the stock index, flows,
  news, CBOE) are `build_panel.load_inputs`, as they were. Research's `rd_dm_panel_corrected.py prod` does the same.

    refresh_production(data_dir)   -> data/tgju_prod_raw.json (what the line is scored from; the ledger keeps it)
    write_panel(data_dir)          -> data/panel.json
"""

import json
import os
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import tgju_dates  # noqa: E402

PRODUCTION_KEYS = ("geram18", "price_dollar_rl")
PAGE = 1000


def fetch_production(key, fetch=None):
    """Production's fetch of one series, every page from the start, oldest first. `fetch(key, rows, start=, order=)` is
    collector.tgju.fetch_daily_candles unless a test gives its own."""
    if fetch is None:
        from collector.tgju import fetch_daily_candles as fetch
    out, start = [], 0
    while True:
        rows = fetch(key, PAGE, start=start, order="asc")
        out += rows
        if len(rows) < PAGE:
            return out
        start += PAGE


def as_production(candles, today, classify=None):
    """The candles as production keeps them: before `today`, not INVALID, the first copy of each date."""
    if classify is None:
        from validation.data import classify_daily_candle as classify
    seen = {}
    for c in candles:
        day = date.fromisoformat(c["date"])
        if day >= today or classify(c) == "INVALID" or day in seen:
            continue
        seen[day] = {k: c[k] for k in ("date", "open", "high", "low", "close")}
    return [seen[d] for d in sorted(seen)]


def refresh_production(data_dir, fetch=None, today=None):
    """Fetch 18K and the dollar as production does and keep them, with tgju's labels, in tgju_prod_raw.json."""
    if today is None:
        from timeutil import local_date
        today = local_date(datetime.utcnow())
    raw = {key: as_production(fetch_production(key, fetch), today) for key in PRODUCTION_KEYS}
    path = os.path.join(data_dir, "tgju_prod_raw.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    return raw


def tgju_series(more, prod):
    """{key: [(date, close)]} on true dates: tgju_more's series, 18K and the dollar replaced by production's."""
    out = {}
    for key, rows in more.items():
        source = prod[key] if key in PRODUCTION_KEYS and prod.get(key) else rows
        out[key] = [(date.fromisoformat(r["date"]), float(r["close"])) for r in tgju_dates.corrected(key, source)
                    if r.get("close")]
    return out


def panel_rows(more, prod, others):
    """The panel rows: build_panel's rules on `tgju_series`, with the other inputs (fi, tedpix, flow_power, news, gvz,
    vix, flows) as build_panel.load_inputs reads them."""
    import build_panel
    return build_panel.build(tgju_series(more, prod), *others)


def write_panel(data_dir):
    import build_panel
    with open(os.path.join(data_dir, "tgju_more.json"), encoding="utf-8") as f:
        more = json.load(f)
    with open(os.path.join(data_dir, "tgju_prod_raw.json"), encoding="utf-8") as f:
        prod = json.load(f)
    rows = panel_rows(more, prod, build_panel.load_inputs()[1:])
    path = os.path.join(data_dir, "panel.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"rules": build_panel.RULES, "rows": rows,
                   "note": "tgju inputs on true dates, 18K and the dollar from production's fetch (forward test v3)"},
                  f, ensure_ascii=False)
    return rows
