"""The Iran-side node (SP_D_HANDOFF.md section 30).

Runs on the owner's phone in Termux, from an Iranian connection, and reads what GitHub's
runner cannot reach: Daric (403 to the runner since 2026-10-03); and TSETMC's daily money flow
of the gold funds (section 33), which TSETMC gives only to Iranian addresses, and its live flow
inside the session (section 48). WallGold and Goldika it reads as a stand-by, for the runs that
get no live quote of their own (section 105). Each reading goes to Neon's HTTPS endpoint as one
row of iran_node_readings; production reads Daric's and TSETMC's days from there. Taline, HoorGold and
MioGold, read here from 10-06 to compare Iran's view with the runner's (section 31), are no longer
read: the study ended and production never read them (SP_D_HANDOFF.md 73.9).

Needs Python and requests. Settings live in ~/.iran_node.env, never in the repo:

    NEON_URL=postgresql://iran_node:<password>@<host>/neondb?sslmode=require
    NODE=s10

The iran_node role may only INSERT into iran_node_readings. When Neon cannot be reached the
reading waits in ~/iran_node_spool.jsonl and goes with the next run, so a cut of the
international link loses nothing.

    python node.py           read and send (cron runs this every 15 minutes)
    python node.py --test    read and print; send nothing
    python node.py --setup   ask for the node's password, write ~/.iran_node.env, send once
    python node.py --ticks   tgju's ticks of the day, saved once after 23:30 Tehran (its own cron line); the next
                             15-minute run sends them
    python node.py --ticks --test   read the ticks now and print their count; save and send nothing
    python node.py --extra   Nobitex's Tether, the cross-check of Ayyareh, Invi and Milli and fipiran's gold funds
                             (its own cron line, at :07, :22, :37 and :52); the next 15-minute run sends them
    python node.py --extra --test   read all of it now and print it; save and send nothing

From 20:00 to 21:59 Tehran every 15-minute run also reads tgju's latest Tether tick and etfbaz's landing items,
production's fallbacks (130.11).
From 18:30 Tehran, Saturday to Wednesday, the run of each hour's first quarter also asks three of the gold funds' daily
closing records for today's trade count, until it is written once (source "tsetmc_session", 130.17): how NIGHT knows a
closed bourse day from a traded one whose flow is not published yet. A day absent from TSETMC's lists is sent as a row with
status MISSING, not as a count of 0, and asked again the next hour (130.21).
"""

import gzip
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import requests

# Production's pooled endpoint. Not a secret -- the password is, and the iran_node role may only
# INSERT into iran_node_readings -- but here so the phone types a short password, not a URL.
NEON_HOST = "ep-sweet-bread-agb1w6wg-pooler.c-2.eu-central-1.aws.neon.tech"

HOME = os.path.expanduser("~")
ENV_FILE = os.path.join(HOME, ".iran_node.env")
STATE_FILE = os.path.join(HOME, ".iran_node_state.json")
SPOOL = os.path.join(HOME, "iran_node_spool.jsonl")
LOG = os.path.join(HOME, "iran_node.log")
# Readings kept while Neon cannot be reached. Since TSETMC joined (about 400 rows a day) 3,000 was
# seven days; Neon's free plan suspended the database on 2026-10-13 until the month's end
# (SP_D_HANDOFF.md section 34), so the spool must hold a month: about 12,000 rows, kept with room.
SPOOL_LIMIT = 30000
# A row Neon refuses for its own content (SQLSTATE class 22, a data exception; 23, a constraint) would stop the
# queue behind it for good. It is set aside here instead, and the rest go on (the external audit's A9;
# SP_D_HANDOFF.md section 52). Anything else -- the network, the quota of 10-13 -- still stops the queue.
REJECTED = os.path.join(HOME, "iran_node_rejected.jsonl")
LOCK = os.path.join(HOME, ".iran_node.lock")
_LOCK_FILE = None                # held open for the run: the lock lives as long as the file
ROW_ERRORS = ("22", "23")
# Sending (SP_D_HANDOFF.md 130.17: 125 of 197 readings reached Neon 15 minutes or more late between 12-23 08:00 and 12-25, none
# missed). Before, every row was a new connection (a TLS handshake each, over a mobile link out of Iran) with a timeout of
# (10, 30), and the first row to fail stopped the run's queue until the next run, 15 minutes on. Now one connection serves the
# run, a failure that may be passing is tried again (SEND_WAITS between, SEND_ATTEMPTS in all) and a run sends for no longer
# than SEND_BUDGET seconds, so it ends well before the next. A row that did arrive whose answer was lost is sent again with
# the same key (node, source, instrument, observed_at, detail): Neon's uq_iran_node_readings_identity answers 23505, which
# is delivery, not a second row (the A8 migration of 2026-11-01, SP_D_HANDOFF.md 89).
SEND_TIMEOUT = (20, 45)          # connect, read: seconds
SEND_ATTEMPTS = 3
SEND_WAITS = (2, 5)              # before the second and the third attempt
SEND_BUDGET = 240                # seconds of one run's sending, all rows and attempts together
IDENTITY = "uq_iran_node_readings_identity"
NO_SESSION_AFTER_DAYS = 3        # a closed day still without a record 3 days on had no session (a holiday)

DARIC = "https://apisc.daric.gold/loan/api/v1/User/Collateral/GetGoldlPrice"
HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 12; SM-G973F) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/128.0 Mobile Safari/537.36",
           "Accept": "application/json"}
# The stand-by's two platforms (owner, 2026-11-08; SP_D_HANDOFF.md section 105). No payload: production needs only the
# price, and these rows stay in Neon.
WALLGOLD = "https://api.wallgold.ir/api/v1/price?side=buy&symbol=GLD_18C_750TMN"
GOLDIKA = "https://api.goldika.ir/api/public/price"


# TSETMC's money flow for the room's money-flow member (SP_D_HANDOFF.md sections 24, 27, 33): each
# gold fund's day, individuals and institutions, buy and sell, value and count. TSETMC refuses
# addresses outside Iran. The 19 gold funds of the research record (research/data/tsetmc_gold_funds.json,
# 2026-10-04; گنج added 2026-10-17, SP_D_HANDOFF.md section 48; سافرون, a saffron fund, removed 2026-10-18,
# section 49), so production's history and the node's days are one series. A day is published once
# it has closed; the last TSETMC_DAYS are asked for in the run of each hour's first quarter until
# every fund has it, and what was fetched is remembered in ~/.iran_node_state.json.
TSETMC_DAY = "https://cdn.tsetmc.com/api/ClientType/GetClientTypeHistory/{code}/{day}"
TSETMC_DAYS = 7
# The funds' bourse, open or shut today (SP_D_HANDOFF.md 130.17): the daily closing record of three of the funds, whose trade
# count of the day is 0 or absent on a closed day (12-22 a row of 0, 12-23 no row) and above 0 on every session in two
# years and a half (research/check_session_rule.py: 625 sessions and 81 closed days, no miss either way).
TSETMC_DAILY = "https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{code}/{days}"
SESSION_SOURCE = "tsetmc_session"
SESSION_DAYS = 5
SESSION_FROM = 18 * 60 + 30            # minutes of the Tehran day: the daily record is final from 18:00
SESSION_ANSWERED = 2                   # funds that must answer for a day of no trades to be written
GOLD_FUNDS = (("34144395039913458", "عيار"), ("6362118829011821", "ليان"), ("46700660505281786", "طلا"),
              ("17248898258246807", "درنا"), ("68376789401977331", "گلديس"), ("30582275818828857", "ناب"),
              ("25559236668122210", "كهربا"), ("33254899395816171", "زر"), ("12390706505809150", "گوهر"),
              ("32469128621155736", "مثقال"), ("28374437855144739", "آلتون"), ("38544104313215500", "جواهر"),
              ("4626686276232042", "نفيس"), ("28255729477187163", "زروان"), ("9089296888187061", "تابش"),
              ("6237807001018762", "قيراط"), ("61805666737517582", "درخشان"),
              ("33144542989832366", "زرفام"), ("58514988269776425", "گنج"))
SESSION_FUNDS = GOLD_FUNDS[:3]         # عيار, ليان, طلا: the three the rule was checked on

# TSETMC's live money flow of the same funds inside their session (owner, 2026-10-17: "are we collecting the
# tsetmc data hourly on a business day or only after the market closes. if it is hourly the data is much more
# valuable for identifying hot money"; SP_D_HANDOFF.md section 48). TSETMC keeps no intraday history of who
# bought, so it exists only if it is recorded as it happens: every run from 12:00 to 18:15 Tehran, Saturday to
# Wednesday, each fund's individuals' and institutions' buying and selling so far, and its price, volume and
# value so far, as source "tsetmc_live". Kept for research; production reads only "tsetmc".
TSETMC_LIVE_FLOW = "https://cdn.tsetmc.com/api/ClientType/GetClientType/{code}/1/0"
TSETMC_LIVE_PRICE = "https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceInfo/{code}"
LIVE_FROM, LIVE_TO = 12 * 60, 18 * 60 + 15             # minutes of the Tehran day
LIVE_FLOW_KEYS = ("buy_I_Volume", "buy_N_Volume", "buy_CountI", "buy_CountN",
                  "sell_I_Volume", "sell_N_Volume", "sell_CountI", "sell_CountN")
LIVE_PRICE_KEYS = ("dEven", "hEven", "pDrCotVal", "qTotTran5J", "qTotCap", "zTotTran", "priceYesterday")
# The fund's own NAV, the value of the gold it holds per unit (redemption and subscription), published through
# the session: the owner, 2026-11-04, "the nav can walk in" (SP_D_HANDOFF.md section 97). Asked every 30 minutes,
# not every 15, so TSETMC is asked a third more, not half more.
TSETMC_LIVE_NAV = "https://cdn.tsetmc.com/api/Fund/GetETFByInsCode/{code}"
LIVE_NAV_KEYS = ("pRedTran", "pSubTran", "hEven")

COLUMNS = ("node", "source", "instrument", "observed_at", "bid", "ask", "value", "status", "detail",
           "payload")
INSERT = (f"INSERT INTO iran_node_readings ({', '.join(COLUMNS)}) VALUES "
          f"({', '.join(f'${i}' for i in range(1, len(COLUMNS) + 1))})")


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


def log(message):
    line = f"{utc_now()}Z {message}"
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def settings():
    values = {}
    with open(ENV_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def read_daric():
    """Daric's order book, rial: ask is what a buyer pays, bid what a seller is paid."""
    row = {"source": "daric", "instrument": "DARIC_18K", "bid": None, "ask": None, "value": None,
           "status": "ERROR", "detail": None, "payload": None}
    try:
        r = requests.get(DARIC, headers=HEADERS, timeout=(5, 15))
        r.raise_for_status()
        data = r.json()["Data"]
        row.update(ask=float(data["BestSellPrice"]) * 10, bid=float(data["BestBuyPrice"]) * 10,
                   status="OK", payload=data)
    except Exception as e:  # noqa: BLE001 -- an error is a reading too
        row["detail"] = f"{type(e).__name__}: {e}"[:300]
    return row


def _standby_row(source, instrument):
    return {"source": source, "instrument": instrument, "bid": None, "ask": None, "value": None,
            "status": "ERROR", "detail": None, "payload": None}


def read_wallgold():
    """WallGold's price, rial: its buy and sell answers are one number (SP_D_HANDOFF.md 64.3), so bid and ask are too."""
    row = _standby_row("wallgold", "WALLGOLD_18K")
    try:
        r = requests.get(WALLGOLD, headers=HEADERS, timeout=(5, 15))
        r.raise_for_status()
        price = float(r.json()["result"]["price"]) * 10
        row.update(ask=price, bid=price, status="OK")
    except Exception as e:  # noqa: BLE001 -- an error is a reading too
        row["detail"] = f"{type(e).__name__}: {e}"[:300]
    return row


def read_goldika():
    """Goldika's two sides, rial, with the time Goldika set them (UTC) in `detail`, so a copy can be told from a price."""
    row = _standby_row("goldika", "GOLDIKA_18K")
    try:
        r = requests.get(GOLDIKA, headers=HEADERS, timeout=(5, 15))
        r.raise_for_status()
        price = r.json()["data"]["price"]
        row.update(ask=float(price["buy"]), bid=float(price["sell"]), status="OK",
                   detail=price.get("createdAt") or price.get("created_at"))
    except Exception as e:  # noqa: BLE001 -- an error is a reading too
        row["detail"] = f"{type(e).__name__}: {e}"[:300]
    return row


# tgju's ticks of the day (owner, 2026-12-11; SP_D_HANDOFF.md 121): tgju serves every price of today and none of
# any earlier day, so each day is saved on that day. One row per symbol per day, source "tgju_ticks", its payload two
# arrays: "t", seconds after Tehran midnight, and "p", the price (rial; world gold in dollars). A copy stays on the
# phone. Kept for research; production reads none of it.
TGJU_TICKS = "https://api.tgju.org/v1/market/indicator/today-table-data/{}"
TGJU_DAILY = "https://api.tgju.org/v1/market/indicator/summary-table-data/{}"
TICK_SYMBOLS = ("geram18", "price_dollar_rl", "crypto-tether-irr", "ons")
TICK_DIR = os.path.join(HOME, "tgju_ticks")
TICK_HOUR, TICK_MINUTE = 23, 30          # saved from 23:30 Tehran; the day is gone at midnight
CHECK_DAYS = 5                           # how long a saved day waits for its daily candle before it is dropped


def _tgju(url):
    r = requests.get(url, headers=dict(HEADERS, Referer="https://www.tgju.org/"), timeout=(5, 30))
    r.raise_for_status()
    return r.json()["data"] or []


def _price(cell):
    value = float(re.sub(r"[^\d.]", "", re.sub(r"<[^>]+>", "", str(cell))))
    return int(value) if value.is_integer() else value


def read_ticks(symbol):
    """Today's ticks of `symbol`, oldest first: {"t": [...], "p": [...]}. Empty arrays on a day without any."""
    ticks = {"t": [], "p": []}
    for row in reversed(_tgju(TGJU_TICKS.format(symbol))):          # tgju sends the newest first
        hours, minutes, seconds = (int(x) for x in re.sub(r"<[^>]+>", "", row[1]).strip().split(":"))
        ticks["t"].append(hours * 3600 + minutes * 60 + seconds)
        ticks["p"].append(_price(row[0]))
    return ticks


def day_candle(symbol, day):
    """tgju's daily open, high, low and close of Gregorian `day`, or None while it has none."""
    for row in _tgju(TGJU_DAILY.format(symbol) + f"?start=0&length=7&order_dir=desc&_={datetime.now(timezone.utc).timestamp()}"):
        if re.sub(r"<[^>]+>", "", str(row[6])).strip().replace("/", "-") == day:
            return {"open": _price(row[0]), "low": _price(row[1]), "high": _price(row[2]), "close": _price(row[3])}
    return None


def check_ticks(state, today):
    """Each saved day before `today` against tgju's daily candle, said in the log once; the ticks' last price is set
    beside the candle's close. A market still trading at the save (Tether, world gold) can differ there."""
    for key, mine in sorted(state.get("ticks_check", {}).items()):
        day, symbol = key.split(":")
        if day >= today.isoformat():
            continue
        try:
            candle = day_candle(symbol, day)
        except Exception as e:  # noqa: BLE001 -- next hour
            log(f"ticks check {day} {symbol}: candle not read: {type(e).__name__}")
            continue
        if candle is None:
            if (today - datetime.strptime(day, "%Y-%m-%d").date()).days > CHECK_DAYS:
                log(f"ticks check {day} {symbol}: tgju has no daily candle; dropped")
                del state["ticks_check"][key]
            continue
        wrong = [f"{name} ticks {mine[name]} candle {candle[name]}" for name in ("open", "high", "low", "close")
                 if mine[name] != candle[name]]
        log(f"ticks check {day} {symbol}: " + ("differs: " + ", ".join(wrong) if wrong else
                                               "open, high, low and last equal the daily candle"))
        del state["ticks_check"][key]


def save_ticks(symbol, day, ticks):
    """The copy on the phone, and the row for Neon."""
    os.makedirs(TICK_DIR, exist_ok=True)
    path = os.path.join(TICK_DIR, f"{symbol}_{day}.json.gz")
    with gzip.open(path + ".tmp", "wt", encoding="utf-8") as f:
        json.dump(dict(ticks, key=symbol, day=day), f, separators=(",", ":"))
    os.replace(path + ".tmp", path)
    return {"source": "tgju_ticks", "instrument": symbol, "bid": None, "ask": None, "value": ticks["p"][-1],
            "status": "OK", "detail": f"{day}, {len(ticks['p'])} ticks", "payload": ticks}


def run_ticks(testing, now=None):
    """From 23:30 Tehran: save each symbol's ticks of the day once and leave the rows in the spool, which the next
    15-minute run sends. Once an hour: check the saved days against their daily candles. Outside both, nothing."""
    now = now or datetime.now(timezone.utc)
    tehran = now + timedelta(hours=3, minutes=30)
    today = tehran.date()
    if testing:
        for symbol in TICK_SYMBOLS:
            try:
                ticks = read_ticks(symbol)
                log(f"TEST ticks {symbol}: {len(ticks['p'])} today (nothing saved)")
            except Exception as e:  # noqa: BLE001
                log(f"TEST ticks {symbol}: not read: {type(e).__name__}: {e}"[:200])
        return 0
    due = tehran.hour == TICK_HOUR and tehran.minute >= TICK_MINUTE
    if not due and tehran.minute >= 10:
        return 0
    if locked():
        log("the previous run is still going; the ticks wait for the next try")
        return 0
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    if not due and not any(key[:10] < today.isoformat() for key in state.get("ticks_check", {})):
        return 0
    check_ticks(state, today)
    rows, said = [], []
    done = {key for key in state.get("ticks_done", []) if key.startswith(today.isoformat())}
    node = settings().get("NODE", "s10") if os.path.exists(ENV_FILE) else "s10"
    for symbol in TICK_SYMBOLS if due else ():
        key = f"{today.isoformat()}:{symbol}"
        if key in done:
            continue
        try:
            ticks = read_ticks(symbol)
            if not ticks["p"]:
                said.append(f"{symbol} none today")
                continue
            row = save_ticks(symbol, today.isoformat(), ticks)
        except Exception as e:  # noqa: BLE001 -- tried again ten minutes later
            said.append(f"{symbol} not saved: {type(e).__name__}")
            continue
        rows.append(dict(row, node=node, observed_at=now.replace(tzinfo=None).isoformat(timespec="seconds")))
        done.add(key)
        state.setdefault("ticks_check", {})[key] = {"open": ticks["p"][0], "high": max(ticks["p"]),
                                                    "low": min(ticks["p"]), "close": ticks["p"][-1]}
        said.append(f"{symbol} {len(ticks['p'])}")
    if rows:
        save_spool(load_spool() + rows)          # before the state: a save cut short is read again, never lost
    state["ticks_done"] = sorted(done)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)
    if said:
        log("ticks: " + ", ".join(said) + (f"; {len(rows)} rows wait for the next send" if rows else ""))
    return 0


# The extra jobs (owner, 2026-12-11: "the phone setup is like a server, so build the extra work to be handled by the
# phone"; SP_D_HANDOFF.md 125.4 #7, 128). Each is read on its own, so one failing source costs the others nothing, and
# all of them run apart from the 15-minute run, so a slow source never delays Daric's reading. Kept for research;
# production reads none of it.
#
# 1. Nobitex's Tether (USDT/IRT): the best bid and ask of its order book and its last trade, every 15 minutes, as Nobitex
#    serves them: the unit is not converted, the first --test line shows it (bonbast's dollar is about 293,000 Tomans).
#    Nobitex does not answer GitHub's runner or the research workstation.
# 2. The Iran-side cross-check of the gram platforms production reads from the runner and the phone does not (Ayyareh,
#    Invi, Milli), with the parsers of src/collector, so a difference between the two views is the address's and never
#    the parser's. `value` is the price production stores; Ayyareh's buy and sell sides are `ask` and `bid`; Milli's own
#    time (UTC) is `detail`.
# 3. fipiran's gold funds (SP_D_HANDOFF.md 26, 27: "fipiran still waits"): each fund's units outstanding, issue and
#    redemption NAV and net assets, which are the money that really entered or left the funds and their premium to
#    NAV. One request returns every fund; a fund's record carries its own date, and fipiran updates the funds on
#    different days, so a record is saved once per fund and date. Asked at 09:07, 15:07 and 21:07 Tehran.
NOBITEX = "https://apiv2.nobitex.ir/v3/orderbook/USDTIRT"   # apiv2: Nobitex's documented host (github nobitex/docs-api); api.nobitex.ir does not resolve from the phone (2026-12-12). Prices in RIAL (docs: USDTIRT ~278,000 in 2022-02)
FIPIRAN = "https://fipiran.ir/services/fund/fundcompare"
FIPIRAN_KEEP = ("regNo", "name", "fundType", "date", "statisticalNav", "cancelNav", "issueNav", "netAsset",
                "investedUnits", "insCode", "dailyEfficiency")
FIPIRAN_HOURS = (9, 15, 21)
FIPIRAN_KEPT = 400                       # saved (fund, date) pairs remembered in the state file
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")


def _reading(source, instrument):
    return {"source": source, "instrument": instrument, "bid": None, "ask": None, "value": None, "status": "ERROR",
            "detail": None, "payload": None}


def read_nobitex():
    """Nobitex's USDT/IRT book: the best bid (highest) and ask (lowest), the last trade, five levels a side."""
    row = _reading("nobitex", "USDTIRT")
    try:
        r = requests.get(NOBITEX, headers=HEADERS, timeout=(5, 15))
        r.raise_for_status()
        book = r.json()
        bids = [(float(p), float(v)) for p, v in book["bids"]]
        asks = [(float(p), float(v)) for p, v in book["asks"]]
        row.update(bid=max(p for p, _ in bids), ask=min(p for p, _ in asks), value=float(book["lastTradePrice"]),
                   status="OK", detail=f"as served; lastUpdate {book.get('lastUpdate')}",
                   payload={"bids": sorted(bids, reverse=True)[:5], "asks": sorted(asks)[:5],
                            "lastUpdate": book.get("lastUpdate")})
    except Exception as e:  # noqa: BLE001 -- an error is a reading too
        row["detail"] = f"{type(e).__name__}: {e}"[:300]
    return row


def _collector(module, function):
    """The production parser itself, from the repository's src folder (the phone holds the whole repository)."""
    import importlib
    path = os.path.abspath(SRC)
    if path not in sys.path:
        sys.path.insert(0, path)
    return getattr(importlib.import_module(f"collector.{module}"), function)


def read_cross_check(source, instrument, module, function):
    row = _reading(source, instrument)
    try:
        got = _collector(module, function)()
        row.update(value=float(got["price"]), status="OK")
        if got.get("buy") is not None and got.get("sell") is not None:
            row.update(ask=float(got["buy"]), bid=float(got["sell"]))
        if got.get("quoted_at") is not None:
            row["detail"] = got["quoted_at"].isoformat(timespec="seconds")
    except Exception as e:  # noqa: BLE001 -- an error is a reading too
        row["detail"] = f"{type(e).__name__}: {e}"[:300]
    return row


def read_fipiran(tehran, done):
    """The gold funds' records not yet saved: one row per fund and record date, the date in `detail`, the record in
    `payload`. An error is one row saying why."""
    try:
        r = requests.post(FIPIRAN, timeout=(8, 60), data=json.dumps({"date": f"{tehran.date().isoformat()}T00:00:00.000Z"}),
                          headers=dict(HEADERS, Referer="https://fipiran.ir/", **{"Content-Type": "application/json"}))
        r.raise_for_status()
        items = {str(x["insCode"]): x for x in r.json()["items"] if x.get("insCode")}
    except Exception as e:  # noqa: BLE001 -- the next slot
        row = _reading("fipiran", "FUNDCOMPARE")
        row["detail"] = f"{type(e).__name__}: {e}"[:300]
        return [row]
    rows = []
    for code, _symbol in GOLD_FUNDS:
        record = items.get(code)
        if not record or f"{code}:{str(record.get('date'))[:10]}" in done:
            continue
        row = _reading("fipiran", f"FUND_{code}")
        row.update(status="OK", detail=str(record.get("date"))[:10], payload={k: record.get(k) for k in FIPIRAN_KEEP})
        rows.append(row)
    return rows


def run_extra(testing, now=None):
    """Nobitex and the cross-check every run (cron: :07, :22, :37, :52); fipiran in the first run of 09, 15 and 21
    Tehran that gets an answer (a failed ask is tried again at the next run of the hour). The rows are left in the spool, which the next 15-minute run sends."""
    now = now or datetime.now(timezone.utc)
    tehran = now + timedelta(hours=3, minutes=30)
    if not testing and locked():
        log("the previous run is still going; the extra jobs wait for the next try")
        return 0
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    slot = f"{tehran.date().isoformat()}:{tehran.hour}"
    ask_fipiran = testing or (tehran.hour in FIPIRAN_HOURS and state.get("fipiran_slot") != slot)
    done = set(state.get("fipiran_done", []))
    rows = [read_nobitex(),
            read_cross_check("ayyareh", "AYYAREH_18K", "ayyareh", "get_ayyareh_price"),
            read_cross_check("invi", "INVI_18K", "invi", "get_invi_price"),
            read_cross_check("milli", "MILLI_18K", "milli", "get_milli_price")]
    if ask_fipiran:
        rows += read_fipiran(tehran, done)
    parts = []
    for row in rows:
        if row["source"] == "fipiran":
            parts.append(f"fipiran {row['instrument']} {row['detail'] if row['status'] == 'OK' else 'ERROR ' + row['detail']}")
        elif row["status"] != "OK":
            parts.append(f"{row['source']} ERROR {row['detail']}")
        elif row["source"] == "nobitex":
            parts.append(f"nobitex bid {row['bid']:,.0f} ask {row['ask']:,.0f} last {row['value']:,.0f}")
        else:
            parts.append(f"{row['source']} {row['value']:,.0f}")
    if testing:
        funds = [r for r in rows if r["source"] == "fipiran" and r["status"] == "OK"]
        log("TEST extra: " + "; ".join(p for p in parts if not p.startswith("fipiran FUND")) +
            (f"; fipiran {len(funds)} funds, records of {', '.join(sorted({r['detail'] for r in funds}))}" if funds else "") +
            " (nothing saved)")
        return 0
    node = settings().get("NODE", "s10") if os.path.exists(ENV_FILE) else "s10"
    stamp = now.replace(tzinfo=None).isoformat(timespec="seconds")
    rows = [dict(row, node=node, observed_at=stamp) for row in rows]
    save_spool(load_spool() + rows)              # before the state: a save cut short is read again, never lost
    if ask_fipiran:
        if not any(r["source"] == "fipiran" and r["status"] != "OK" for r in rows):
            state["fipiran_slot"] = slot         # a failed ask leaves the slot open: the next run of the hour asks again
        saved = [f"{r['instrument'][5:]}:{r['detail']}" for r in rows if r["source"] == "fipiran" and r["status"] == "OK"]
        state["fipiran_done"] = sorted(done | set(saved), key=lambda k: k.split(":")[1])[-FIPIRAN_KEPT:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)
    log("extra: " + "; ".join(p for p in parts if not p.startswith("fipiran FUND")) +
        (f"; fipiran {sum(r['source'] == 'fipiran' and r['status'] == 'OK' for r in rows)} new records" if ask_fipiran else "") +
        f"; {len(rows)} rows wait for the next send")
    return 0


# Production's fallbacks (owner, 2026-12-22: "tgju and etfbaz go on the phone as a fallback"; SP_D_HANDOFF.md 130.11). Both
# are read in each 15-minute run from 20:00 to 21:59 Tehran, each in isolation, and kept in Neon where production reads them only when its own
# read from GitHub's runner fails: tgju refused the runner on 12-20 and 12-21, etfbaz has since 11-10.
#
# 1. tgju's latest Tether tick (source "tgju_live", instrument crypto-tether-irr): `value` is its price in rial and `detail`
#    the tick's own time, UTC, so production can tell a live price from an old one. No tick today (the early hours) is no row.
# 2. etfbaz's landing items (source "etfbaz"), one row per item under production's own instrument names (ETFBAZ_USDT_IRR,
#    ETFBAZ_USD_IRR, ETFBAZ_MELTED_GOLD, ETFBAZ_GOLD_18K, ETFBAZ_XAU_USD, ETFBAZ_TEDPIX), read with production's parser.
LIVE_SOURCE, LIVE_INSTRUMENT = "tgju_live", "crypto-tether-irr"
TICK_FUTURE_MINUTES = 2        # a tick whose time of day is later than this ahead of now is yesterday's
# Only the 21:00 run of production uses them, so they are read from 20:00 to 21:59 Tehran: 8 runs a day, not 96 (the
# master, 2026-12-22). Production takes a tick or an item at most 60 minutes old.
FALLBACK_FROM, FALLBACK_TO = 20 * 60, 21 * 60 + 59     # minutes of the Tehran day


def fallback_due(now=None):
    """Whether this run reads the two fallbacks: Tehran time from 20:00 to 21:59."""
    now = now or datetime.now(timezone.utc)
    tehran = now + timedelta(hours=3, minutes=30)
    return FALLBACK_FROM <= tehran.hour * 60 + tehran.minute <= FALLBACK_TO


def latest_tick(data, tehran):
    """tgju's newest tick of the day as (price, its time as naive UTC), from the table's rows (price cell, "HH:MM:SS" Tehran
    time), or None: no row, or one whose time is still ahead of `tehran` (naive Tehran time), so it is the day before's."""
    best = None
    for row in data:
        try:
            hours, minutes, seconds = (int(x) for x in re.sub(r"<[^>]+>", "", str(row[1])).strip().split(":"))
            price = _price(row[0])
        except (IndexError, ValueError, TypeError):
            continue
        at = tehran.replace(hour=hours, minute=minutes, second=seconds, microsecond=0)
        if best is None or at > best[0]:
            best = (at, price)
    if best is None or best[0] > tehran + timedelta(minutes=TICK_FUTURE_MINUTES):
        return None
    return best[1], best[0] - timedelta(hours=3, minutes=30)


def read_tgju_live(now=None):
    """The Tether tick as one row, or [] when tgju has none today. A failed read is one ERROR row saying why."""
    now = now or datetime.now(timezone.utc)
    tehran = (now + timedelta(hours=3, minutes=30)).replace(tzinfo=None)
    row = _reading(LIVE_SOURCE, LIVE_INSTRUMENT)
    try:
        got = latest_tick(_tgju(TGJU_TICKS.format(LIVE_INSTRUMENT) + f"?_={now.timestamp()}"), tehran)
    except Exception as e:  # noqa: BLE001 -- an error is a reading too
        row["detail"] = f"{type(e).__name__}: {e}"[:300]
        return [row]
    if got is None:
        return []
    row.update(value=float(got[0]), status="OK", detail=got[1].isoformat(timespec="seconds"))
    return [row]


def read_etfbaz():
    """etfbaz's landing items, one row each under production's names; a failed read is one ERROR row saying why."""
    got = _collector("etfbaz", "collect")()
    rows = []
    for name, price in got.items():
        if name == "errors":
            continue
        row = _reading("etfbaz", name)
        row.update(value=float(price), status="OK")
        rows.append(row)
    if not rows:
        row = _reading("etfbaz", "LANDING")
        row["detail"] = ("; ".join(got.get("errors") or ()) or "no item read")[:300]
        rows.append(row)
    return rows


class RowRefused(RuntimeError):
    """Neon refused this row for its content; the next rows can still go."""


class Transient(RuntimeError):
    """Neon or the way to it answered a failure that may pass: 429 or a 5xx."""


def read_tsetmc(remember=True, any_minute=False):
    """Each gold fund's closed days not yet fetched, among the last TSETMC_DAYS: one row per fund and
    day, the trading day in `detail`, TSETMC's own record in `payload`. Asked once an hour."""
    tehran = datetime.now(timezone.utc) + timedelta(hours=3, minutes=30)
    if tehran.minute >= 15 and not any_minute:
        return []
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    dates = [tehran.date() - timedelta(days=k) for k in range(TSETMC_DAYS)]
    days = [d.strftime("%Y%m%d") for d in dates]
    done = {key for key in state.get("tsetmc_done", []) if key[:8] in days}
    rows = []
    for date_, day in zip(dates, days):
        if date_.weekday() in (3, 4):
            continue                     # Thursday and Friday: no session, nothing to ask (A9)
        for code, symbol in GOLD_FUNDS:
            if f"{day}:{code}" in done:
                continue
            try:
                r = requests.get(TSETMC_DAY.format(code=code, day=day), headers=HEADERS, timeout=(5, 15))
                record = r.json().get("clientType") if r.status_code == 200 else None
            except Exception:  # noqa: BLE001 -- not published yet, or TSETMC down: next hour
                record = None
            if record:
                rows.append({"source": "tsetmc", "instrument": f"CLIENTTYPE_{code}", "bid": None, "ask": None,
                             "value": None, "status": "OK", "detail": day, "payload": record})
                done.add(f"{day}:{code}")
            elif (tehran.date() - date_).days >= NO_SESSION_AFTER_DAYS:
                done.add(f"{day}:{code}")    # still nothing 3 days on: a holiday, not asked again
    if remember:
        state["tsetmc_done"] = sorted(done)
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f)
    return rows


def read_session(remember=True, any_minute=False, now=None):
    """Whether the funds' bourse traded today, from TSETMC's own daily record (SP_D_HANDOFF.md 130.17; the owner, 2026-12-25).
    From 18:30 Tehran, Saturday to Wednesday, once an hour (the run of each hour's first quarter) until it is written: the
    daily closing records of SESSION_FUNDS, and in them today's trade count. One row, source "tsetmc_session": `value` the
    greatest count of trades among the funds whose list has a row of today, `detail` "YYYYMMDD:<funds with a row>:p" (the
    "p": a row of the day was read, so a 0 is TSETMC's own; before 2027-01-01 a day absent from the list was counted 0 and the
    day marked done, and on 12-27, 12-28 and 12-30, trading days, the row was written 0 at 19:00, SP_D_HANDOFF.md 130.21),
    `payload` each fund's count, null for a fund whose list has no row of today. Written, and the day done, when any fund's
    count is above 0, or at least SESSION_ANSWERED funds have a row (of 0: 12-22's closure). A day absent from the lists is
    not a count: the run sends one row with status "MISSING" (no value) and the next hour asks again; nothing in production
    reads it as an answer. Production decides what a count means (analysis/nightly.session_state)."""
    now = now or datetime.now(timezone.utc)
    tehran = now + timedelta(hours=3, minutes=30)
    if not any_minute and (tehran.weekday() in (3, 4) or tehran.hour * 60 + tehran.minute < SESSION_FROM or tehran.minute >= 15):
        return []
    day = tehran.strftime("%Y%m%d")
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    if day in state.get("session_done", []):
        return []
    trades = {}
    for code, _symbol in SESSION_FUNDS:
        try:
            r = requests.get(TSETMC_DAILY.format(code=code, days=SESSION_DAYS), headers=HEADERS, timeout=(5, 15))
            rows = r.json().get("closingPriceDaily") if r.status_code == 200 else None
        except Exception:  # noqa: BLE001 -- TSETMC slow or down: this fund did not answer
            rows = None
        if rows:
            ours = [float(x.get("zTotTran") or 0) for x in rows if str(x.get("dEven")) == day]
            trades[code] = max(ours) if ours else None     # None: its list has no row of today (not published yet, or shut)
    present = {code: n for code, n in trades.items() if n is not None}
    if not trades:
        return []                                          # TSETMC gave no list at all: nothing to say
    if not any(n > 0 for n in present.values()) and len(present) < SESSION_ANSWERED:
        # the day is missing from the lists, not a count of 0: said as such, and asked again next hour (130.21)
        return [{"source": SESSION_SOURCE, "instrument": "SESSION", "bid": None, "ask": None, "value": None,
                 "status": "MISSING", "detail": f"{day}:{len(present)}:p", "payload": trades}]
    if remember:
        state["session_done"] = sorted(set(state.get("session_done", [])[-13:]) | {day})
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f)
    return [{"source": SESSION_SOURCE, "instrument": "SESSION", "bid": None, "ask": None, "value": max(present.values()),
             "status": "OK", "detail": f"{day}:{len(present)}:p", "payload": trades}]


def read_tsetmc_live(tehran=None, any_minute=False):
    """Each gold fund's money flow so far today, during the funds' session (TSETMC_LIVE_FLOW above): one row
    per fund that has traded, the day and TSETMC's time in `detail`, the cumulative figures in `payload`."""
    tehran = tehran or datetime.now(timezone.utc) + timedelta(hours=3, minutes=30)
    minute = tehran.hour * 60 + tehran.minute
    if not any_minute and (tehran.weekday() in (3, 4) or not LIVE_FROM <= minute <= LIVE_TO):
        return []                                        # Thursday, Friday, or outside the session
    rows, failed, nav_failed = [], {}, {}
    nav_due = tehran.minute // 15 in (0, 2)              # the reads at :00 and :30
    for code, _symbol in GOLD_FUNDS:
        try:
            got = []
            for url in (TSETMC_LIVE_FLOW, TSETMC_LIVE_PRICE):
                r = requests.get(url.format(code=code), headers=HEADERS, timeout=(5, 10))
                r.raise_for_status()
                got.append(r.json())
            flow, price = got[0].get("clientType") or {}, got[1].get("closingPriceInfo") or {}
        except Exception as e:  # noqa: BLE001 -- TSETMC slow or down: the next run; the reason is kept below
            status = getattr(getattr(e, "response", None), "status_code", None)
            reason = f"{type(e).__name__}{f' {status}' if status else ''}"
            failed[reason] = failed.get(reason, 0) + 1
            continue
        if not price.get("qTotTran5J"):
            continue                                     # no trade yet today, or a holiday
        payload = {k: flow.get(k) for k in LIVE_FLOW_KEYS}
        payload.update({k: price.get(k) for k in LIVE_PRICE_KEYS})
        if nav_due:
            try:                                         # a NAV not read never costs the fund's row
                r = requests.get(TSETMC_LIVE_NAV.format(code=code), headers=HEADERS, timeout=(5, 10))
                r.raise_for_status()
                etf = r.json().get("etf") or {}
                payload.update({f"nav_{k}": etf.get(k) for k in LIVE_NAV_KEYS})
            except Exception as e:  # noqa: BLE001 -- counted below
                status = getattr(getattr(e, "response", None), "status_code", None)
                reason = f"{type(e).__name__}{f' {status}' if status else ''}"
                nav_failed[reason] = nav_failed.get(reason, 0) + 1
        rows.append({"source": "tsetmc_live", "instrument": f"CLIENTTYPE_{code}", "bid": None, "ask": None,
                     "value": None, "status": "OK", "detail": f"{price.get('dEven')}-{price.get('hEven')}",
                     "payload": payload})
    if failed or nav_failed:  # one row saying why: 11-03's session was lost without a trace (SP_D_HANDOFF.md 95)
        parts = []
        if failed:
            parts.append(f"{sum(failed.values())} of {len(GOLD_FUNDS)} funds not read: "
                         + ", ".join(f"{k} x{n}" for k, n in sorted(failed.items())))
        if nav_failed:
            parts.append("NAV not read: " + ", ".join(f"{k} x{n}" for k, n in sorted(nav_failed.items())))
        rows.append({"source": "tsetmc_live", "instrument": "LIVE", "bid": None, "ask": None, "value": None,
                     "status": "ERROR", "detail": "; ".join(parts)[:300], "payload": None})
    return rows


def describe(row):
    if row["status"] != "OK":
        return f"{row['source']} ERROR {row['detail']}"
    if row["value"] is not None:
        return f"{row['source']} {row['value']:,.0f}"
    return f"{row['source']} bid {row['bid']:,.0f} ask {row['ask']:,.0f}"


def send(row, neon_url, http=None):
    """One INSERT through Neon's HTTPS endpoint (no Postgres port needed), through `http` (a requests.Session) when given.
    "sent", or "duplicate" when Neon already holds this very row (the identity key: a retry of a row that did arrive)."""
    host = urlparse(neon_url).hostname
    params = [json.dumps(row[c]) if c == "payload" and row[c] is not None else row[c] for c in COLUMNS]
    r = (http or requests).post(f"https://{host}/sql", timeout=SEND_TIMEOUT,
                                headers={"Neon-Connection-String": neon_url, "Content-Type": "application/json"},
                                data=json.dumps({"query": INSERT, "params": params}))
    if r.status_code != 200:
        try:
            body = r.json()
            code = str(body.get("code") or "")
            message = f"{body.get('message') or ''} {body.get('constraint') or ''}"
        except ValueError:
            code, message = "", ""
        if code == "23505" and IDENTITY in message:
            return "duplicate"
        if code[:2] in ROW_ERRORS:
            raise RowRefused(f"Neon {r.status_code} {code}: {r.text[:200]}")
        if r.status_code == 429 or r.status_code >= 500:
            raise Transient(f"Neon {r.status_code}: {r.text[:200]}")
        raise RuntimeError(f"Neon {r.status_code}: {r.text[:200]}")
    return "sent"


def send_again(row, neon_url, http=None, sleep=time.sleep, clock=time.monotonic, deadline=None):
    """`send`, tried again after a timeout, a broken connection or a Transient answer: up to SEND_ATTEMPTS, SEND_WAITS apart,
    and never past `deadline` (a `clock` value). Whatever else fails, or the last attempt, raises. An attempt whose answer
    was lost may have stored the row: the next one is answered "duplicate" by Neon's identity key, so no row is ever twice."""
    for attempt in range(SEND_ATTEMPTS):
        try:
            return send(row, neon_url, http)
        except RowRefused:
            raise
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, Transient) as e:
            last = attempt == SEND_ATTEMPTS - 1
            wait = SEND_WAITS[min(attempt, len(SEND_WAITS) - 1)]
            if last or (deadline is not None and clock() + wait >= deadline):
                raise type(e)(f"{e} (attempt {attempt + 1} of {SEND_ATTEMPTS})") if isinstance(e, Transient) else e
            sleep(wait)


def deliver(queue, neon_url, http=None, sleep=time.sleep, clock=time.monotonic):
    """The queue's rows to Neon, in order: (sent, duplicates, unsent, refused, failure). The first row that cannot be sent,
    after its attempts, ends the run's sending (the rows behind it stay for the next run, in order), as does the budget."""
    started = clock()
    deadline = started + SEND_BUDGET
    sent = duplicates = 0
    unsent, refused, failure = [], [], None
    for row in queue:
        if failure is None and clock() >= deadline:
            failure = f"send budget of {SEND_BUDGET} s spent"
        if failure is None:
            try:
                if send_again(row, neon_url, http, sleep, clock, deadline) == "duplicate":
                    duplicates += 1
                else:
                    sent += 1
                continue
            except RowRefused as e:
                refused.append(dict(row, refused=str(e)[:200]))
                continue
            except Exception as e:  # noqa: BLE001
                failure = f"{type(e).__name__}: {e}"[:200]
        unsent.append(row)
    return sent, duplicates, unsent, refused, failure


def load_spool():
    if not os.path.exists(SPOOL):
        return []
    with open(SPOOL, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def save_spool(rows):
    rows = rows[-SPOOL_LIMIT:]
    with open(SPOOL, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def setup():
    """Write ~/.iran_node.env from a typed password, so nothing long is typed on the phone."""
    password = input("node password: ").strip()
    node = input("node name [s10]: ").strip() or "s10"
    with open(ENV_FILE, "w", encoding="utf-8") as f:
        f.write(f"NEON_URL=postgresql://iran_node:{password}@{NEON_HOST}/neondb\nNODE={node}\n")
    os.chmod(ENV_FILE, 0o600)
    log(f"settings written to {ENV_FILE}; sending now")


def locked():
    """True when another run holds the lock: cron runs every 15 minutes, and a slow run must not have a second
    one rewrite the same spool beside it (A9). Without fcntl (not on the phone) there is no lock."""
    try:
        import fcntl
    except ImportError:
        return False
    global _LOCK_FILE
    _LOCK_FILE = open(LOCK, "w")
    try:
        fcntl.flock(_LOCK_FILE, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def main(argv):
    if "--ticks" in argv:
        return run_ticks("--test" in argv)
    if "--extra" in argv:
        return run_extra("--test" in argv)
    if "--setup" in argv:
        setup()
    if "--test" not in argv and locked():
        log("the previous run is still going; this one stops")
        return 0
    cfg = settings() if os.path.exists(ENV_FILE) else {}
    node, now = cfg.get("NODE", "s10"), utc_now()
    testing = "--test" in argv
    flows = read_tsetmc(remember=not testing, any_minute=testing)
    try:
        live = read_tsetmc_live(any_minute=testing)
    except Exception as e:  # noqa: BLE001 -- the research read must never cost Daric's reading
        live = []
        log(f"tsetmc live failed: {type(e).__name__}")
    try:
        session_rows = read_session(remember=not testing, any_minute=testing)
    except Exception as e:  # noqa: BLE001 -- the bourse's day must never cost Daric's reading
        session_rows = []
        log(f"tsetmc session failed: {type(e).__name__}")
    fallbacks = []
    for label, reader in (("tgju live", read_tgju_live), ("etfbaz", read_etfbaz)) if testing or fallback_due() else ():
        try:
            fallbacks += reader()
        except Exception as e:  # noqa: BLE001 -- a fallback's read must never cost Daric's reading
            log(f"{label} failed: {type(e).__name__}")
    readings = [dict(row, node=node, observed_at=now)
                for row in [read_daric(), read_wallgold(), read_goldika()] + flows + live + session_rows + fallbacks]
    summary = "; ".join(describe(row) for row in readings if row["source"] not in ("tsetmc", "tsetmc_live", "tsetmc_session", "etfbaz"))
    summary += "".join(f"; etfbaz {row['instrument'][7:]} {row['value']:,.0f}" if row["status"] == "OK" else
                       f"; etfbaz ERROR {row['detail']}" for row in readings if row["source"] == "etfbaz")
    if flows:
        summary += f"; tsetmc {len(flows)} fund-days ({', '.join(sorted({r['detail'] for r in flows}))})"
    summary += "".join(f"; tsetmc session {row['detail']} trades {row['value']:,.0f}" if row["value"] is not None else
                       f"; tsetmc session {row['detail']} missing in the lists" for row in session_rows)
    if live:
        summary += f"; tsetmc live {sum(r['status'] == 'OK' for r in live)} funds"
        summary += "".join(f" ({r['detail']})" for r in live if r["status"] != "OK")
    if "--test" in argv:
        log(f"TEST {summary} (nothing sent)")
        return 0
    if "NEON_URL" not in cfg:
        log(f"no NEON_URL in {ENV_FILE}; {summary} kept in the spool")
        save_spool(load_spool() + readings)
        return 1
    queue = load_spool() + readings
    with requests.Session() as http:
        sent, duplicates, unsent, refused, failure = deliver(queue, cfg["NEON_URL"], http)
    save_spool(unsent)
    if refused:
        with open(REJECTED, "a", encoding="utf-8") as f:
            for row in refused:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    log(f"{summary}; sent {sent}" + (f", {duplicates} already there" if duplicates else "") + (f", set aside {len(refused)} refused rows in {REJECTED}" if refused else "")
        + (f", waiting {len(unsent)} ({failure})" if unsent else ""))
    return 0 if not unsent else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
