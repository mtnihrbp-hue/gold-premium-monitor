"""Order flow R&D: world gold inside the day (RD_ORDERFLOW.md, data), through Psiphon's HTTP proxy.

- Dukascopy XAU/USD one-minute BID candles (datafeed/XAUUSD/{y}/{m-1:02}/{d:02}/BID_candles_min_1.bi5: LZMA, 24-byte
  records: seconds into the UTC day, open, close, low, high as int x1000, tick volume as float), condensed to 15-minute
  bars [minute of the UTC day, open, high, low, close, tick volume]; days with no tick volume (weekends) dropped.
- Yahoo's COMEX GC=F hourly bars with volume, the last 730 days (one request).

Writes research/data/rd_of/xau_15m.json and gcf_1h.json (git-ignored). Resumable.

    python research/rd_of_fetch_world.py <psiphon http port>
"""
import json
import lzma
import os
import struct
import sys
import time
from datetime import date, timedelta

import requests

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_stop as stop  # noqa: E402

OUT = os.path.join(HERE, "data", "rd_of")
os.makedirs(OUT, exist_ok=True)
FIRST = date(2014, 7, 1)


def session(port):
    s = requests.Session()
    s.trust_env = False
    s.proxies = {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}
    s.headers.update({"User-Agent": "Mozilla/5.0"})
    return s


def get(s, url):
    for attempt in range(6):
        try:
            r = s.get(url, timeout=(10, 60))
            if r.status_code == 200:
                return r.content
            if r.status_code == 404:
                return b""
            if r.status_code == 429:                   # Dukascopy's rate limit (met at 4 workers): wait it out
                print(f"  429, waiting {60 * (attempt + 1)}s", flush=True)
                if stop.nap(60 * (attempt + 1)):
                    return None
                continue
        except Exception:  # noqa: BLE001
            pass
        if stop.nap(2 + 4 * attempt):
            return None
    return None


def bars15(raw):
    out = {}
    for i in range(len(raw) // 24):
        t, o, c, lo, h, v = struct.unpack(">5if", raw[i * 24:(i + 1) * 24])
        if v <= 0:
            continue
        k = t // 900 * 15
        b = out.get(k)
        if b is None:
            out[k] = [k, o / 1000, h / 1000, lo / 1000, c / 1000, v]
        else:
            b[2], b[3], b[4], b[5] = max(b[2], h / 1000), min(b[3], lo / 1000), c / 1000, b[5] + v
    return [out[k] for k in sorted(out)]


def save(data, path):
    with open(path + ".tmp", "w") as f:
        json.dump(data, f)
    os.replace(path + ".tmp", path)


def main(port):
    s = session(port)
    path = os.path.join(OUT, "xau_15m.json")
    data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    end, t0 = date.today() - timedelta(days=1), time.time()
    todo = [FIRST + timedelta(days=k) for k in range((end - FIRST).days + 1)]
    todo = [x for x in todo if x.isoformat() not in data and x.weekday() != 5]      # Saturday: no trading
    for n, x in enumerate(todo, 1):                    # one request at a time: 4 in flight met a 429 after 400 days
        if stop.requested():
            save(data, path)
            stop.stopped(f"dukascopy {x}")
        b = get(s, f"https://datafeed.dukascopy.com/datafeed/XAUUSD/{x.year}/{x.month - 1:02d}/{x.day:02d}/BID_candles_min_1.bi5")
        if b is not None:
            data[x.isoformat()] = bars15(lzma.decompress(b)) if b else []
        if n % 50 == 0:
            save(data, path)
            print(f"  {x}: {n}/{len(todo)}  {time.time() - t0:.0f}s", flush=True)
        stop.nap(0.5)
    save(data, path)
    print(f"dukascopy: {sum(1 for v in data.values() if v)} days with ticks", flush=True)
    if stop.requested():
        stop.stopped("dukascopy done, before Yahoo")
    b = get(s, "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1h&range=730d")
    if b:
        j = json.loads(b)["chart"]["result"][0]
        q = j["indicators"]["quote"][0]
        rows = [[t, q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]] for i, t in enumerate(j["timestamp"])]
        save(rows, os.path.join(OUT, "gcf_1h.json"))
        print(f"yahoo GC=F: {len(rows)} hourly bars", flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]))
