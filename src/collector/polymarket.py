"""The ceasefire's odds as real money prices them (SP_D_HANDOFF.md sections 84-86, 130.20): Polymarket's markets "US x
Iran effective ceasefire continues through <Month> <day>, <year>?" (until November 2026 "US x Iran ceasefire continues
through <Month> <day>?"), read from its public API (no key). The lens shows them; nothing here forecasts. GitHub's runner
reaches it direct; the workstation through Psiphon (the system proxy).

What the market is: it resolves "No" only if the United States carries out an air strike or a surface-to-surface missile
strike that directly impacts Iran's terrestrial territory (internal waters included; airspace and maritime territory not),
between its creation and 11:59 PM Iran time of the named day. Israel's strikes, Iran's attacks, naval gunfire, ground
incursions, cyber operations and threats do not break it. "Israel x Iran ceasefire ..." is a different market and is never read.

How it is read: the public search ("iran ceasefire") returns whole events with every market of their ladder, whatever its
volume. The list call this module used until 2027-01-01 asked for 300 markets, got the API's 100 ordered by the day's volume, and
held only the two busiest dates of the ladder; it is the fallback, two pages of it, when the search cannot be read or finds
nothing. Both go through the same `parse`.

`read()` says which of four things happened: "ok" (a ladder), "none" (the API was read and no open US x Iran ceasefire market
exists), "unread" (the API was not read) and "unparsed" (open markets with Iran and ceasefire in their name, not Israel's,
that `parse` could not read: a rename). The last is printed loudly, the same night. `ceasefire_odds` keeps its old shape:
[(end date, probability the ceasefire holds, dollars traded)], soonest first, [] when nothing is read. Never raises."""

import json
import re
from datetime import date, datetime

import requests

SEARCH = "https://gamma-api.polymarket.com/public-search"
API = "https://gamma-api.polymarket.com/markets"
MONTHS = {m: i for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August",
                                      "September", "October", "November", "December"), start=1)}
# "US x Iran effective ceasefire continues through January 2, 2027?", and the wording before it (no "effective", no year)
QUESTION = re.compile(r"^US\s*[x-]\s*Iran (?:effective )?ceasefire continues through ([A-Z][a-z]+) (\d{1,2})(?:, (\d{4}))?\?$")
ISRAEL = re.compile(r"^Israel\s*[x-]\s*Iran\b", re.I)          # a different market: never mixed in
NAMES_IT = re.compile(r"iran", re.I), re.compile(r"cease-?fire", re.I)
TIMEOUT = (6, 25)
HEADERS = {"User-Agent": "Mozilla/5.0"}
MAX_GAP_DAYS = 5          # the market's end (UTC) falls a day after its named date: the year is the one that fits


def _day(found, end_date):
    """The named date of a matched question, its year from the question or else the one that fits the market's own end."""
    month, day = MONTHS[found.group(1)], int(found.group(2))
    if found.group(3):
        return date(int(found.group(3)), month, day)
    end = date(int(end_date[:4]), int(end_date[5:7]), int(end_date[8:10]))
    for year in (end.year, end.year - 1):
        try:
            named = date(year, month, day)
        except ValueError:
            continue
        if 0 <= (end - named).days <= MAX_GAP_DAYS:
            return named
    raise ValueError("no year fits")


def _yes(m):
    prices = json.loads(m.get("outcomePrices") or "[]")
    outcomes = json.loads(m.get("outcomes") or "[]") if m.get("outcomes") else []
    index = outcomes.index("Yes") if "Yes" in outcomes else 0
    return float(prices[index])


def _open(m):
    """A market that is trading: not closed, not archived, not waiting to open, taking orders."""
    return not (m.get("closed") or m.get("archived") or m.get("active") is False or m.get("acceptingOrders") is False)


def classify(markets, today):
    """(ladder, unparsed, ended): the ladder as [(end, holds, traded)] soonest first; the questions of open markets that name
    Iran and a ceasefire (Israel's apart) and were not read; the number of US x Iran markets already past their date."""
    out, unparsed, ended = {}, [], 0
    for m in markets or ():
        question = " ".join(str(m.get("question") or "").split())
        if not all(rx.search(question) for rx in NAMES_IT) or ISRAEL.match(question) or not _open(m):
            continue
        found = QUESTION.match(question)
        try:
            if not found or found.group(1) not in MONTHS:
                raise ValueError("not the wording")
            end = _day(found, str(m.get("endDate") or ""))
            yes = _yes(m)
            traded = float(m.get("volume") or 0)
            if not 0.0 <= yes <= 1.0:
                raise ValueError("price")
        except (ValueError, IndexError, TypeError, KeyError):
            unparsed.append(question[:100])
            continue
        if end < today:
            ended += 1
        elif end not in out or traded > out[end][2]:          # the same date in two events: the busier market
            out[end] = (end, yes, traded)
    return [out[k] for k in sorted(out)], unparsed, ended


def parse(markets, today):
    """The ceasefire ladder from the API's market list: one row per date from today on, soonest first."""
    return classify(markets, today)[0]


def _search(get):
    """Every market of the events the search returns, each once."""
    r = get(SEARCH, params={"q": "iran ceasefire", "limit_per_type": 10, "events_status": "active", "keep_closed_markets": 0,
                            "search_tags": "false", "search_profiles": "false"}, timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()
    seen, markets = set(), []
    for event in r.json().get("events") or ():
        for m in event.get("markets") or ():
            if m.get("id") not in seen:
                seen.add(m.get("id"))
                markets.append(m)
    return markets


def _listing(get):
    """The fallback: the API's list, two pages of 100 by the day's volume (it gives 100 at most whatever the limit)."""
    markets = []
    for offset in (0, 100):
        r = get(API, params={"active": "true", "closed": "false", "limit": 100, "offset": offset, "order": "volume24hr",
                             "ascending": "false"}, timeout=TIMEOUT, headers=HEADERS)
        r.raise_for_status()
        markets += r.json()
    return markets


def read(now=None):
    """{"odds": the ladder, "state": "ok" | "none" | "unread" | "unparsed", "unparsed": [questions], "via": the route}.
    Every route's failure and every unread question is printed. Never raises."""
    today = (now or datetime.utcnow()).date()
    errors, best = [], None
    for via, route in (("search", _search), ("list", _listing)):
        try:
            markets = route(requests.get)
        except Exception as e:  # noqa: BLE001 -- the next route, or the lens says the odds were not read
            errors.append(f"{via}: {type(e).__name__}: {str(e)[:100]}")
            print(f"POLYMARKET: not read by {via}: {type(e).__name__}: {str(e)[:120]}")
            continue
        odds, unparsed, ended = classify(markets, today)
        print(f"POLYMARKET: read by {via}: {len(markets)} markets, {len(odds)} open US x Iran dates"
              + (f" ({odds[0][0]:%d %b} to {odds[-1][0]:%d %b})" if odds else "") + (f", {ended} past" if ended else ""))
        if unparsed:
            print(f"POLYMARKET: UNPARSED: {len(unparsed)} open markets name Iran and a ceasefire and could not be read "
                  f"(a rename?): " + " | ".join(repr(q) for q in unparsed[:3]))
        if odds:
            return {"odds": odds, "state": "ok", "unparsed": unparsed, "via": via}
        best = best or {"odds": [], "state": "unparsed" if unparsed else "none", "unparsed": unparsed, "via": via}
        if unparsed:
            break
    if best is None:
        return {"odds": [], "state": "unread", "unparsed": [], "via": None}
    if best["state"] == "none":
        print("POLYMARKET: no open US x Iran ceasefire market (the API was read)")
    return best


def ceasefire_odds(now=None):
    return read(now)["odds"]
