"""Order flow R&D: world gold inside the day from HistData.com (RD_ORDERFLOW.md, data), through Psiphon's HTTP proxy.

Dukascopy answered 429 and then timed out from Psiphon's exit on 2026-12-10 after 700 days had been fetched, so H3 uses
HistData's free XAU/USD one-minute bid bars instead (no sign-up): a year a file for 2014-2025, a month a file for 2026.
HistData's times are New York's (EST in winter, EDT in summer: measured against Dukascopy, not the fixed EST first
assumed); they are moved to UTC here (`ny_to_utc`). Each file is condensed to
15-minute bars per UTC day [minute of the UTC day, open, high, low, close, minutes with a bar] (HistData's volume is
always 0). Dukascopy's 700 days, 2014-07 to 2016-09, are kept to check the two sources against each other.

Writes research/data/rd_of/xau_15m_hd.json (git-ignored). Resumable; checks the stop flag between files.

    python research/rd_of_fetch_histdata.py <psiphon http port>
"""
import io
import json
import os
import re
import sys
import time
import zipfile
from datetime import datetime, timedelta

import requests

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_stop as stop  # noqa: E402

OUT = os.path.join(HERE, "data", "rd_of")
PATH = os.path.join(OUT, "xau_15m_hd.json")
PAGE = "https://www.histdata.com/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/xauusd/{p}"
PERIODS = [str(y) for y in range(2014, 2026)] + [f"2026/{m}" for m in range(1, 12)]


def save(data):
    with open(PATH + ".tmp", "w") as f:
        json.dump(data, f)
    os.replace(PATH + ".tmp", PATH)


def fetch(s, period):
    page = PAGE.format(p=period)
    for attempt in range(4):
        try:
            r = s.get(page, timeout=(15, 60))
            tk = re.search(r'id="tk"\s+value="([^"]+)"', r.text)
            form = dict(re.findall(r'name="(date|datemonth|platform|timeframe|fxpair)"[^>]*value="([^"]*)"', r.text))
            if r.status_code == 200 and tk and form:
                form["tk"] = tk.group(1)
                z = s.post("https://www.histdata.com/get.php", data=form, headers={"Referer": page}, timeout=(15, 180))
                if z.status_code == 200 and z.content[:2] == b"PK":
                    return z.content
        except Exception:  # noqa: BLE001
            pass
        if stop.nap(5 + 10 * attempt):
            return None
    return None


def ny_to_utc(t):
    """New York local time (EST / EDT) to UTC. HistData's times follow New York's daylight saving: the first fetch took
    them as fixed EST, and the cross-check against Dukascopy (UTC) showed every summer bar an hour off ($1.07 median
    gap; $0.03 after the hour). The US rule since 2007: EDT from the second Sunday of March, 02:00, to the first Sunday
    of November, 02:00."""
    y = t.year
    march = datetime(y, 3, 8)
    start = march + timedelta(days=(6 - march.weekday()) % 7, hours=2)
    nov = datetime(y, 11, 1)
    end = nov + timedelta(days=(6 - nov.weekday()) % 7, hours=2)
    return t + timedelta(hours=4 if start <= t < end else 5)


def condense(zbytes, data):
    zf = zipfile.ZipFile(io.BytesIO(zbytes))
    name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
    days = {}
    for line in zf.read(name).decode("ascii", "ignore").splitlines():
        parts = line.strip().split(";")
        if len(parts) < 5:
            continue
        t = ny_to_utc(datetime.strptime(parts[0], "%Y%m%d %H%M%S"))
        o, h, lo, c = (float(x) for x in parts[1:5])
        k = (t.hour * 60 + t.minute) // 15 * 15
        bars = days.setdefault(t.date().isoformat(), {})
        b = bars.get(k)
        if b is None:
            bars[k] = [k, o, h, lo, c, 1]
        else:
            b[2], b[3], b[4], b[5] = max(b[2], h), min(b[3], lo), c, b[5] + 1
    for day, bars in days.items():
        old = {b[0]: b for b in data.get(day, [])}          # a day split across two files (a month's edge in UTC)
        for k, b in bars.items():
            if k in old:
                o_ = old[k]
                o_[2], o_[3], o_[5] = max(o_[2], b[2]), min(o_[3], b[3]), o_[5] + b[5]
                if b[0] >= o_[0]:
                    o_[4] = b[4]
            else:
                old[k] = b
        data[day] = [old[k] for k in sorted(old)]
    return len(days)


def main(port):
    s = requests.Session()
    s.trust_env = False
    s.proxies = {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}
    s.headers.update({"User-Agent": "Mozilla/5.0"})
    data = json.load(open(PATH, encoding="utf-8")) if os.path.exists(PATH) else {}
    done = set(data.pop("_done", []))
    t0 = time.time()
    for p in PERIODS:
        if p in done:
            continue
        if stop.requested():
            data["_done"] = sorted(done)
            save(data)
            stop.stopped(f"histdata {p}")
        z = fetch(s, p)
        if z is None:
            print(f"  {p}: not read", flush=True)
            continue
        n = condense(z, data)
        done.add(p)
        data["_done"] = sorted(done)
        save(data)
        data.pop("_done")
        print(f"  {p}: {n} UTC days, {len(z) / 1e6:.1f} MB  {time.time() - t0:.0f}s", flush=True)
        stop.nap(2)
    data["_done"] = sorted(done)
    save(data)
    print(f"histdata: {len(done)} of {len(PERIODS)} files, {len(data) - 1} UTC days", flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]))
