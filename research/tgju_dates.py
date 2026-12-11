"""tgju's Iranian daily rows were dated a day early until mid-2025 (RD_DATA_MAP.md section 1, measured on exchange Tether,
the gold funds' prices and the 18K / dollar ratio against world gold). The forward test's version 3 reads every series
through `corrected`, so its panel stands on true dates (RD_DATA_MAP.md 2.3).

This is research's `rd_dm_tgju_dates.corrected`, with the constants it rests on, copied unchanged (that file also holds
the candidate rules and the checks that measured them). A fixed function of the fetch: rows since 2025-08-09 are not
altered, so a live day needs no correction.

    corrected(key, rows) -> rows with "date" the true day and "date_tgju" tgju's label, oldest first.
"""

from datetime import date, timedelta

IRANIAN = ("geram18", "price_dollar_rl", "crypto-tether-irr", "sekee", "sekeb", "mesghal", "nim", "rob")
LAST_SHIFTED = {"crypto-tether-irr": date(2025, 8, 8)}     # the row labelled 08-08 repeats 08-09's close: dropped
LAST_SHIFTED_DEFAULT = date(2025, 8, 6)                     # 18K, the dollar, the coins: 08-06 is the last row before 08-09
FILLER_UNTIL = date(2023, 10, 20)                           # Thursday-labelled rows with high == low before this: no session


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
