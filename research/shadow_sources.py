"""The two sources the LLM shadow adds beside production's four Persian channels, for its extended record only
(the owner, 2026-12-22; SP_D_HANDOFF.md 130.13): Al Jazeera's Arabic channel on Telegram (t.me/ajanews) and Axios's public
RSS feed (https://api.axios.com/feed/, English). Production's listing, CHANNELS, prompt and vote are not touched: the shadow
judges this wider listing as a second run, beside the baseline that stays production's.

Each source is read on its own and a failure is returned, never raised: the listing then lacks that source and the record
says so. A headline is (text, source); the source is kept in the record only, the judges see the plain numbered listing.
"""

import html
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import requests

from intelligence import news_lens

AJ_CHANNEL = "ajanews"
AXIOS_URL = "https://api.axios.com/feed/"
AJ_MAX, AXIOS_MAX = 15, 15
HOURS = 24
# An Axios item counts when its title, description or category names the region, or Barak Ravid wrote it (the owner's list).
TOPIC = re.compile(r"\b(Iran|Israel|Hormuz|Gulf|Saudi|Yemen|Houthi|Hezbollah|Lebanon|Syria|Iraq|Middle East)", re.I)
RAVID = "barak ravid"
DC = "{http://purl.org/dc/elements/1.1/}"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}


def _key(text):
    """production's duplicate key (news_lens.day_headlines): the first 60 letters and digits."""
    return re.sub(r"\W", "", text or "")[:60]


def al_jazeera(now, seen, fetch=None, hours=HOURS):
    """(headlines, info): up to AJ_MAX of the channel's newest posts of the last `hours` that news_lens.headline keeps, as
    (text, "ajanews") newest first, none already in `seen` (a set of keys, added to). `info` counts what was read
    ("fetched" posts, "relevant" by headline(), "used"), or says why the channel was not read ("missing")."""
    if fetch is None:
        from collector.news.telegram_channels import fetch_since as fetch
    try:
        posts = fetch(AJ_CHANNEL, now - timedelta(hours=hours), max_pages=15)
    except Exception as e:  # noqa: BLE001 -- the extended listing goes on without it
        print(f"SHADOW: {AJ_CHANNEL} not read: {type(e).__name__}")
        return [], {"missing": type(e).__name__}
    relevant = sorted(((p["at"], p["text"]) for p in posts if news_lens.headline(p["text"])), reverse=True)
    out = []
    for _at, text in relevant:
        line = news_lens.full_line(text)
        if len(out) < AJ_MAX and _key(line) not in seen:
            seen.add(_key(line))
            out.append((line, "ajanews"))
    return out, {"fetched": len(posts), "relevant": len(relevant), "used": len(out)}


def _plain(text):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(text or "")).split())


def axios_items(xml_text, now, hours=HOURS):
    """The feed's items of the last `hours` as dicts (at, title, text to match, author), newest first; all, filtered or not."""
    root = ElementTree.fromstring(xml_text)
    out = []
    for item in root.findall("./channel/item"):
        try:
            at = parsedate_to_datetime(item.findtext("pubDate"))
            at = at.replace(tzinfo=None) - at.utcoffset() if at.tzinfo else at
        except (TypeError, ValueError):
            continue
        if not now - timedelta(hours=hours) <= at <= now + timedelta(minutes=5):
            continue
        title, author = " ".join((item.findtext("title") or "").split()), (item.findtext(f"{DC}creator") or item.findtext("author") or "")
        categories = " ".join(c.text or "" for c in item.findall("category"))
        out.append({"at": at, "title": title, "author": author,
                    "match": " ".join((title, _plain(item.findtext("description")), categories))})
    return sorted(out, key=lambda x: x["at"], reverse=True)


def about_the_region(item):
    return bool(TOPIC.search(item["match"])) or RAVID in item["author"].lower()


def axios(now, seen, get=None, hours=HOURS):
    """(headlines, info) like al_jazeera: up to AXIOS_MAX items about the region, as (title, "axios") newest first."""
    try:
        text = get() if get else _get_feed()
        items = axios_items(text, now, hours)
    except Exception as e:  # noqa: BLE001 -- the extended listing goes on without it
        print(f"SHADOW: axios not read: {type(e).__name__}")
        return [], {"missing": type(e).__name__}
    relevant = [i for i in items if about_the_region(i)]
    out = []
    for item in relevant:
        line = news_lens.full_line(item["title"])
        if line and len(out) < AXIOS_MAX and _key(line) not in seen:
            seen.add(_key(line))
            out.append((line, "axios"))
    return out, {"fetched": len(items), "relevant": len(relevant), "used": len(out)}


def _get_feed():
    response = requests.get(AXIOS_URL, headers=HEADERS, timeout=(5, 30))
    response.raise_for_status()
    return response.text


def merge(heads, *added):
    """The extended listing: production's headlines in their order, then each source's. Returns (headlines, sources), the
    sources parallel to the headlines ("baseline", "ajanews", "axios")."""
    listing = list(heads)
    sources = ["baseline"] * len(listing)
    for items in added:
        for text, source in items:
            listing.append(text)
            sources.append(source)
    return listing, sources
