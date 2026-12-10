"""Track D: probe the candidate intraday sources, direct and through Psiphon. Prints status, size and a short sample;
saves each answer to research/data/rd_dm/probe/. No secret is used or printed.

  python research/rd_dm_probe.py [name ...]
"""
import json
import os
import socket
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "rd_dm", "probe")
PROXY = os.environ.get("RD_PSIPHON", "http://127.0.0.1:52860")
UA = {"User-Agent": "Mozilla/5.0 (research probe)"}

T0 = 1514764800          # 2018-01-01 UTC
T1 = T0 + 86400 * 3
NOW = int(time.time())

PROBES = {
    # D2: Tether against the toman (rial), candle APIs
    "nobitex_api": "https://api.nobitex.ir/market/udf/history?symbol=USDTIRT&resolution=60&from={a}&to={b}",
    "nobitex_apiv2": "https://apiv2.nobitex.ir/market/udf/history?symbol=USDTIRT&resolution=60&from={a}&to={b}",
    "nobitex_ir": "https://nobitex.ir/api/market/udf/history?symbol=USDTIRT&resolution=60&from={a}&to={b}",
    "wallex_udf": "https://api.wallex.ir/v1/udf/history?symbol=USDTTMN&resolution=60&from={a}&to={b}",
    "bitpin_ohlc": "https://api.bitpin.ir/v1/mth/udf/history?symbol=USDT_IRT&resolution=60&from={a}&to={b}",
    "ramzinex_udf": "https://publicapi.ramzinex.com/exchange/api/v1.0/exchange/chart/tv/history?symbol=usdtirr&resolution=60&from={a}&to={b}",
    "tabdeal_udf": "https://api1.tabdeal.org/r/plots/history?symbol=USDT_IRT&resolution=60&from={a}&to={b}",
    # D1b: tgju
    "tgju_chart": "https://api.tgju.org/v1/market/indicator/summary-table-data/geram18?lang=fa&order_dir=asc&draw=1&start=0&length=5",
    "tgju_intraday": "https://api.tgju.org/v1/widget/tmp?keys=137121",
    # D3: world
    "histdata_udx": "https://www.histdata.com/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/udxusd/2018",
    "stooq_dxy_daily": "https://stooq.com/q/d/l/?s=dx.f&i=d",
    "stooq_dxy_hourly": "https://stooq.com/q/d/l/?s=dx.f&i=60",
    "fred_dgs10": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10",
    # D4: Telegram's public web view
    "tg_tasnim": "https://t.me/s/Tasnimnews",
    "tg_tasnim_old": "https://t.me/s/Tasnimnews?before=100000",
    # D5: scheduled events
    "fomc_hist": "https://www.federalreserve.gov/monetarypolicy/fomc_historical_year.htm",
    "fomc_cal": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
    "bls_cpi_sched": "https://www.bls.gov/schedule/news_release/cpi.htm",
}


def resolves(url):
    host = url.split("/")[2]
    try:
        socket.getaddrinfo(host, 443)
        return True
    except OSError:
        return False


def probe(name, url):
    url = url.format(a=T0, b=T1, now=NOW)
    os.makedirs(OUT, exist_ok=True)
    for route, proxies in (("direct", {"http": None, "https": None}), ("psiphon", {"http": PROXY, "https": PROXY})):
        if route == "direct" and not resolves(url):
            print(f"{name:18s} direct   DNS fails")
            continue
        try:
            r = requests.get(url, headers=UA, proxies=proxies, timeout=25)
            body = r.content
            with open(os.path.join(OUT, f"{name}_{route}.bin"), "wb") as f:
                f.write(body)
            print(f"{name:18s} {route:8s} HTTP {r.status_code}  {len(body):8d} B  "
                  f"{r.headers.get('content-type', '')[:30]:30s} {body[:140]!r}")
            if r.ok:
                return
        except Exception as e:
            print(f"{name:18s} {route:8s} {type(e).__name__}: {str(e)[:120]}")


if __name__ == "__main__":
    for k in (sys.argv[1:] or PROBES):
        probe(k, PROBES[k])
