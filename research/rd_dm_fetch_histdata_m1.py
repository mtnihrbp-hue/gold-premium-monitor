"""D3: HistData.com's free one-minute bars, kept whole (RD_DATA_MAP.md section 5), through Psiphon's HTTP proxy.

rd_of_fetch_histdata.py condensed XAU/USD to 15-minute bars for H3; Track E's lead-lag at one minute needs the minutes.
This keeps HistData's zip files as they come (a year a file to 2025, a month a file for 2026), one folder a pair:
research/data/rd_dm/histdata/{pair}/{period}.zip. Times inside are New York's (EST / EDT), bid prices, no volume;
rd_of_fetch_histdata.ny_to_utc converts them. Resumable (a period with a valid zip is skipped); the STOP flag
research/data/rd_of/STOP stops it between files.

    python research/rd_dm_fetch_histdata_m1.py <psiphon http port> <pair> [first year]    pair: xauusd, udxusd
"""
import os
import sys
import time
import zipfile

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_fetch_histdata as hd  # noqa: E402
import rd_of_stop as stop  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")


def periods(first):
    return [str(y) for y in range(first, 2026)] + [f"2026/{m:02d}" for m in range(1, 13)]


def main(port, pair, first):
    out = os.path.join(HERE, "data", "rd_dm", "histdata", pair)
    os.makedirs(out, exist_ok=True)
    s = requests.Session()
    s.trust_env = False
    s.proxies = {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}
    s.headers.update({"User-Agent": "Mozilla/5.0"})
    hd.PAGE = hd.PAGE.replace("/xauusd/", f"/{pair}/")
    t0 = time.time()
    for p in periods(first):
        path = os.path.join(out, p.replace("/", "-") + ".zip")
        if os.path.exists(path):
            try:
                zipfile.ZipFile(path).testzip()
                continue
            except Exception:  # noqa: BLE001
                pass
        if stop.requested():
            stop.stopped(f"histdata m1 {pair} {p}")
        z = hd.fetch(s, p)
        if z is None:
            print(f"  {pair} {p}: not served", flush=True)
            continue
        with open(path + ".tmp", "wb") as f:
            f.write(z)
        os.replace(path + ".tmp", path)
        print(f"  {pair} {p}: {len(z) / 1e6:.1f} MB  {time.time() - t0:.0f}s", flush=True)
        stop.nap(2)
    print(f"histdata m1 {pair}: done", flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 2017)
