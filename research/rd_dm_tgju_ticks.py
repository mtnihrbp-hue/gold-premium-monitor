"""Track D1b/D2: tgju's ticks of the current day (today-table-data), saved before the day resets.

tgju serves every tick of today only (price, time, change); a date parameter is ignored, so there is no intraday
history: each day must be saved on that day. Run once a day after 23:00 Tehran. Direct route, a few requests.

  python research/rd_dm_tgju_ticks.py

Writes research/data/rd_dm/tgju_ticks/{key}_{tehran date}.json.gz: {"key", "saved_utc", "ticks": [[time, price], ...]}
(oldest first). Prices as tgju shows them: rials.
"""
import gzip
import json
import os
import re
from datetime import datetime, timedelta

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "rd_dm", "tgju_ticks")
KEYS = ("geram18", "price_dollar_rl", "crypto-tether-irr", "sekee", "mesghal", "ons")
URL = "https://api.tgju.org/v1/market/indicator/today-table-data/{k}"


def main():
    os.makedirs(OUT, exist_ok=True)
    now = datetime.utcnow()
    day = (now + timedelta(hours=3, minutes=30)).strftime("%Y-%m-%d")
    s = requests.Session()
    s.trust_env = False
    s.headers.update({"User-Agent": "Mozilla/5.0 (research)", "Referer": "https://www.tgju.org/"})
    for k in KEYS:
        r = s.get(URL.format(k=k), timeout=60)
        r.raise_for_status()
        rows = r.json()["data"]
        ticks = [[row[1], float(re.sub(r"[^\d.]", "", row[0]))] for row in rows][::-1]
        path = os.path.join(OUT, f"{k}_{day}.json.gz")
        tmp = path + ".tmp"
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump({"key": k, "saved_utc": now.isoformat(), "ticks": ticks}, f)
        os.replace(tmp, path)
        print(f"{k}: {len(ticks)} ticks {ticks[0][0] if ticks else ''}-{ticks[-1][0] if ticks else ''}, "
              f"{os.path.getsize(path) / 1e3:.0f} KB")


if __name__ == "__main__":
    main()
