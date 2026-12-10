"""Order flow R&D, phase 0: what TSETMC serves for the gold funds, probed from Iran (direct).

Read-only. Fetches a handful of days and prints, for each endpoint: rows, bytes, fields, first and last time.
Nothing is written except research/data/rd_of/probe_*.json (git-ignored), kept so the phase-0 note can be checked.

    python research/rd_of_data.py
"""
import json
import os
import sys
import time

import requests

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "rd_of")
os.makedirs(OUT, exist_ok=True)
B = "https://cdn.tsetmc.com/api"
S = requests.Session()
S.trust_env = False                     # TSETMC direct, never through a proxy
S.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})

AYYAR, TALA, KAHROBA, GANJ = "34144395039913458", "46700660505281786", "25559236668122210", "58514988269776425"
PROBES = [
    # (label, path)
    ("trades Ayyar 2026-12-09", f"Trade/GetTradeHistory/{AYYAR}/20261209/false"),
    ("book Ayyar 2026-12-09", f"BestLimits/{AYYAR}/20261209"),
    ("snapshots Ayyar 2026-12-09", f"ClosingPrice/GetClosingPriceHistory/{AYYAR}/20261209"),
    ("flow day Ayyar 2026-12-09", f"ClientType/GetClientTypeHistory/{AYYAR}/20261209"),
    ("trades Tala 2019-06-03", f"Trade/GetTradeHistory/{TALA}/20190603/false"),
    ("book Tala 2019-06-03", f"BestLimits/{TALA}/20190603"),
    ("trades Tala 2017-08-06", f"Trade/GetTradeHistory/{TALA}/20170806/false"),
    ("book Tala 2017-08-06", f"BestLimits/{TALA}/20170806"),
    ("trades Kahroba 2022-05-15", f"Trade/GetTradeHistory/{KAHROBA}/20220515/false"),
    ("book Kahroba 2022-05-15", f"BestLimits/{KAHROBA}/20220515"),
    ("trades Ganj 2026-12-09", f"Trade/GetTradeHistory/{GANJ}/20261209/false"),
    ("book Ganj 2026-12-09", f"BestLimits/{GANJ}/20261209"),
]


def probe(label, path):
    t0 = time.time()
    try:
        r = S.get(f"{B}/{path}", timeout=(8, 240))
    except Exception as e:  # noqa: BLE001
        print(f"{label}: {type(e).__name__}")
        return None
    dt = time.time() - t0
    if r.status_code != 200:
        print(f"{label}: HTTP {r.status_code} ({len(r.content):,} bytes, {dt:.1f}s)")
        return None
    j = r.json()
    key = next((k for k, v in j.items() if isinstance(v, list)), None)
    rows = j.get(key) if key else None
    if isinstance(rows, list):
        times = sorted(x.get("hEven") for x in rows if isinstance(x, dict) and x.get("hEven") is not None)
        print(f"{label}: {len(rows):,} rows of '{key}', {len(r.content) / 1e6:.2f} MB, {dt:.1f}s,"
              f" {times[0] if times else '-'} -> {times[-1] if times else '-'}")
        if rows:
            print("   first:", json.dumps(rows[0], ensure_ascii=False)[:400])
    else:
        print(f"{label}: {len(r.content) / 1e6:.2f} MB, {dt:.1f}s, keys {list(j)[:8]}:",
              json.dumps(j, ensure_ascii=False)[:400])
    return j


def main():
    for label, path in PROBES:
        j = probe(label, path)
        if j is not None:
            name = label.replace(" ", "_").replace("-", "")
            with open(os.path.join(OUT, f"probe_{name}.json"), "w", encoding="utf-8") as f:
                json.dump(j, f, ensure_ascii=False)
        time.sleep(0.8)


if __name__ == "__main__":
    main()
