"""Track D2: Tether against the toman from Iranian exchanges' public candle APIs (direct route; no sign-up).

  python research/rd_dm_tether.py depth                 # bars served per year, resolutions 60 and 1
  python research/rd_dm_tether.py fetch SRC RES [FROM]  # the whole history at RES minutes, resumable, atomic

Writes research/data/rd_dm/tether_{src}_{res}.json: {"bars": [[t_utc, o, h, l, c, v], ...], "unit": "toman"}.
Unit: Wallex's USDTTMN and Tabdeal's USDT_IRT are in tomans, Ramzinex's usdtirr in rials (divided by 10 here).
Polite: one request a second, STOP flag research/data/rd_of/STOP honoured.
"""
import json
import os
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "rd_dm")
STOP = os.path.join(HERE, "data", "rd_of", "STOP")
UA = {"User-Agent": "Mozilla/5.0 (research)"}
DIRECT = {"http": None, "https": None}

SOURCES = {
    "wallex": ("https://api.wallex.ir/v1/udf/history?symbol=USDTTMN&resolution={r}&from={a}&to={b}", 1),
    "ramzinex": ("https://publicapi.ramzinex.com/exchange/api/v1.0/exchange/chart/tv/history?symbol=usdtirr"
                 "&resolution={r}&from={a}&to={b}", 10),
    "tabdeal": ("https://api1.tabdeal.org/r/plots/history?symbol=USDT_IRT&resolution={r}&from={a}&to={b}", 1),
}


def get(src, res, a, b, tries=4):
    url, div = SOURCES[src]
    url = url.format(r=res, a=a, b=b)
    for k in range(tries):
        try:
            r = requests.get(url, headers=UA, proxies=DIRECT, timeout=30)
            if r.status_code == 200:
                return parse(r.json(), div)
            err = f"HTTP {r.status_code}"
        except Exception as e:
            err = type(e).__name__
        time.sleep((1, 3, 8, 15)[k])
    raise RuntimeError(f"{src} {res} {a}-{b}: {err}")


def parse(j, div):
    if isinstance(j, dict) and "t" in j:                       # TradingView UDF
        if j.get("s") != "ok":
            return []
        return [[int(t), float(o) / div, float(h) / div, float(l) / div, float(c) / div, float(v or 0)]
                for t, o, h, l, c, v in zip(j["t"], j["o"], j["h"], j["l"], j["c"], j.get("v", [0] * len(j["t"])))]
    if isinstance(j, dict) and "data" in j:                    # Tabdeal
        return [[int(x["time"]), float(x["open"]) / div, float(x["high"]) / div, float(x["low"]) / div,
                 float(x["close"]) / div, float(x.get("volume") or 0)]
                for x in j["data"]]
    return []


def depth():
    for src in SOURCES:
        for res in (60, 1):
            cells = []
            for yr in range(2017, 2027):
                a = int(time.mktime((yr, 6, 1, 0, 0, 0, 0, 0, 0)))
                span = 3 * 86400 if res == 60 else 6 * 3600
                try:
                    bars = get(src, res, a, a + span)
                    cells.append(f"{yr}:{len(bars)}")
                except RuntimeError as e:
                    cells.append(f"{yr}:ERR")
                time.sleep(1)
            now = int(time.time())
            span = 3 * 86400 if res == 60 else 6 * 3600
            try:
                last = get(src, res, now - span, now)
                tail = f"last {len(last)}" + (f" close {last[-1][4]:,.0f}" if last else "")
            except RuntimeError:
                tail = "last ERR"
            print(f"{src:9s} res {res:3d}: {'  '.join(cells)}  {tail}", flush=True)


def fetch(src, res, start):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"tether_{src}_{res}.json")
    bars = {}
    if os.path.exists(path):
        bars = {b[0]: b for b in json.load(open(path))["bars"]}
        start = max(start, max(bars) + 60 * res) if bars else start
    step = 60 * res * 2500                                    # 2,500 bars a request (none capped at 3,000)
    a, now, n = start, int(time.time()), 0
    while a < now:
        if os.path.exists(STOP):
            print("stopped", flush=True)
            break
        for b in get(src, res, a, a + step):
            bars[b[0]] = b
        a += step
        n += 1
        if n % 50 == 0:
            save(path, bars, src, res)
            print(f"{src} {res}: to {time.strftime('%Y-%m-%d', time.gmtime(a))}, {len(bars)} bars", flush=True)
        time.sleep(1)
    save(path, bars, src, res)
    print(f"{src} {res}: done, {len(bars)} bars", flush=True)


def save(path, bars, src, res):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"src": src, "res": res, "unit": "toman", "bars": [bars[k] for k in sorted(bars)]}, f)
    os.replace(tmp, path)


if __name__ == "__main__":
    if sys.argv[1] == "depth":
        depth()
    else:
        fetch(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 1483228800)
