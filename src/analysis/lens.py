"""The nightly lens (SP_D_HANDOFF.md sections 84-86), computed: every number and every flag the message prints.
alerts/telegram_lens.py only formats it.

- **Now, against the last close:** 18K from the platforms at tgju's level (the price Direction shows), world gold
  and the dollar as the run read them, Tether as tgju's latest tick of the evening; each against tgju's close of the
  last trading day before today; and 18K against its world price then and now.
- **The event:** the ceasefire's odds from Polymarket, the two shown (the first date two days out or more, the
  last within two weeks) with their previous reading; the day's headlines picked and translated by the model.
- **What followed before:** the case library's strikes and deals against any day.
- **The read:** three flags, each from the numbers above, never from the model.
Network reads fail one at a time; the message says what was not read."""

from datetime import date, timedelta

from analysis import cases as case_library
from analysis.phone_fallback import within_band
from caluclator.gold import calculate_fair_price

ODDS_SOON, ODDS_FAR = 2, 14       # days ahead: the first odds shown and the last
DRIVER_RATIO, DRIVER_MIN = 2.0, 0.5
SHUT_BREAK_ODDS = 0.15            # the caution about a shut market, when a break is this likely


def pct(now, then):
    return (now / then - 1) * 100 if now and then else None


def _on_or_before(candles, day):
    rows = [c for c in candles or () if c.get("date") and c["date"] <= day and c.get("close")]
    return max(rows, key=lambda c: c["date"]) if rows else None


def reference_from(reading, day, price_of, index_name):
    """Yesterday's last scheduled reading as NOW's reference (SP_D_HANDOFF.md 128): the 18K price from its stored
    platforms by `price_of` (the function tonight's figure uses), its world gold and its dollar (Tomans, stored; rial
    here, as the live figure), and the gap of `index_name` in the same row. None when any of the three is missing:
    a reference is never part reading, part tgju."""
    if not reading or not reading.get("fair"):
        return None
    price = price_of({name: {"status": "OK", "price": p} for name, p in (reading.get("prices") or {}).items()})
    world, usd = reading.get("world"), reading.get("usd")
    if not (price and world and usd):
        return None
    index = (reading.get("prices") or {}).get(index_name)
    return {"day": day.isoformat() if hasattr(day, "isoformat") else day, "at": reading["at"], "price": price,
            "world": world, "usd": usd * 10, "fair": reading["fair"],
            "index_gap": (index / reading["fair"] - 1) * 100 if index else None}


def _last_tether_close(candles):
    """tgju's latest Tether close among the candles in hand (its recent rows and its long history), or None."""
    rows = [c for key in ("crypto-tether-irr", "tether_history") for c in candles.get(key) or () if c.get("date") and c.get("close")]
    return max(rows, key=lambda c: c["date"])["close"] if rows else None


def market_now(price, world, usd, candles, today, reference=None, tether_live=None, tether_via=None, tether_close_of=None,
               nobitex=None, tether_before=None):
    """Now against the reference: `reference` (reference_from: our own last reading of the day before), or, when it
    could not be read, tgju's last close before `today` (ISO), the header naming it. `candles` maps tgju's keys to
    their daily rows. Tether is tgju's at both ends either way: `tether_live`, its latest tick of this evening (rial),
    against its daily close of the reference day, that very date. Tonight's daily candle is not out at 21:00, so its
    latest close was yesterday's and was set against itself ("0.0%", 2026-12-12 to 12-15). With either end missing
    there is no Tether (the message prints none); "the highest on record" is the tick against the closes before today.
    The phone is the fallback for both ends (SP_D_HANDOFF.md 130.11): `tether_via` says "phone" when `tether_live` is the
    phone's tick, and `tether_close_of(day)` gives the close of the reference day from the phone's ticks, asked only when
    tgju's candle for that day is not in hand. A phone end more than 10% from the last known Tether is refused. `tether_from`
    says what each end came from, for the log. "The highest on record" needs tgju's history; without it the clause is
    dropped, never judged on part of it.
    **With a `reference` (our own reading of the night before) the header says "our reading of <day>, 21:01", so Tether is
    tonight's against the Tether read last night, one source at both ends (SP_D_HANDOFF.md 130.21): tgju's tick (or the phone's
    copy of it) against `tether_before` ({"price", "how"}: tgju's tick kept from last night, or the phone's copy of it at
    the reference reading's time), or Nobitex against Nobitex (`nobitex`). It was tgju's tick against tgju's daily close, a
    different quantity under that header (+0.5, +0.9, +0.9% said on 12-29 to 12-31 where the night before's message gave +1.2,
    +0.5, +1.7%). Without last night's Tether of the same source there is no Tether line, never a change under a header it does
    not match; the tgju close path above is kept for the night a reference could not be read.**
    `nobitex` ({"now", "ref"}, each {"price", "at"} or None; SP_D_HANDOFF.md 130.17) is the last resort when there is no tgju
    tick at all: Nobitex's Tether now against Nobitex's at the reference reading's own time, one source at both ends and never
    against a tgju close. Either end missing, or the two more than 10% apart, is no Tether line, said in the log; it is not
    "the highest on record" either (that is tgju's history)."""
    ref = _on_or_before([c for c in candles.get("geram18") or () if c.get("date", "") < today], "9999")
    if reference is None and ref is None:
        return None
    day = reference["day"] if reference else ref["date"]
    w0, u0 = (_on_or_before(candles.get(k), day) for k in ("ons", "price_dollar_rl"))
    t0 = (None if reference else
          next((c for c in candles.get("crypto-tether-irr") or () if c.get("date") == day and c.get("close")), None))
    close_via = "tgju"
    if t0 is None and not reference and tether_close_of is not None and tether_live:
        phone_close = tether_close_of(day)
        if phone_close:
            t0, close_via = {"date": day, "close": phone_close}, "phone"
    if reference:
        then = {"price": reference["price"], "world": reference["world"], "usd": reference["usd"]}
        fair_then = reference["fair"]
    else:
        then = {"price": ref["close"], "world": w0 and w0["close"], "usd": u0 and u0["close"]}
        fair_then = calculate_fair_price(w0["close"], u0["close"]) if w0 and u0 else None
    tether = tether_live if tether_live and t0 else None
    from_ = {"tgju": "tgju", "phone": "the phone"}
    tether_from = (f"tick from {from_[tether_via or 'tgju']}, close of {day} from {from_[close_via]}" if tether else None)
    refused = None
    tether_pct = None
    if reference and tether_live:
        before = tether_before or {}
        if not before.get("price"):
            refused = "no tgju Tether of last night's reading to compare with"
        elif not within_band(tether_live, before["price"]):
            refused = f"the tick {tether_live:,.0f} is more than 10% from last night's {before['price']:,.0f}"
        else:
            tether, tether_pct = tether_live, pct(tether_live, before["price"])
            tether_from = (f"tick from {from_[tether_via or 'tgju']} against {before['price']:,.0f}, {before.get('how') or 'last night'}")
    if tether and "phone" in (tether_via, close_via) and not reference:
        last = _last_tether_close(candles)
        if not within_band(tether, t0["close"]):
            tether, refused = None, f"the tick {tether_live:,.0f} is more than 10% from the close {t0['close']:,.0f}"
        elif close_via == "phone" and not within_band(t0["close"], last):
            tether, refused = None, f"the phone's close {t0['close']:,.0f} is more than 10% from tgju's last {last:,.0f}"
    if not reference:
        tether_pct = pct(tether, t0 and t0["close"])
    nobitex_used = False
    if not tether_live and nobitex is not None:
        now_end, ref_end = nobitex.get("now"), nobitex.get("ref")
        if not (now_end and ref_end):
            refused = ("Nobitex has no reading of the last hour" if not now_end
                       else "Nobitex has no reading near the reference reading's time")
        elif not within_band(now_end["price"], ref_end["price"]):
            refused = (f"Nobitex {now_end['price']:,.0f} is more than 10% from its own {ref_end['price']:,.0f} "
                       f"at the reference reading")
        else:
            tether, tether_pct, nobitex_used = now_end["price"], pct(now_end["price"], ref_end["price"]), True
            tether_from = (f"Nobitex {now_end['price']:,.0f} of {now_end['at']:%H:%M}Z against Nobitex {ref_end['price']:,.0f} "
                           f"of {ref_end['at']:%H:%M}Z, the reference reading's own time")
    history = [c["close"] for c in candles.get("tether_history") or () if c.get("close") and c.get("date", "") < today]
    fair_now = calculate_fair_price(world, usd) if world and usd else None
    return {"ref_date": day, "ref_source": "reading" if reference else "tgju", "ref_at": reference["at"] if reference else None,
            "price": price, "world": world, "usd": usd,
            "tether": tether, "tether_from": tether_from if tether else None, "tether_refused": refused,
            "price_pct": pct(price, then["price"]), "world_pct": pct(world, then["world"]),
            "usd_pct": pct(usd, then["usd"]), "tether_pct": tether_pct,
            "tether_record": bool(tether and history and not nobitex_used and tether > max(history)),
            "gap_now": pct(price, fair_now), "gap_then": pct(then["price"], fair_then)}


def odds_view(odds, previous, today):
    """The two ceasefire readings shown, each (end date, holds, was), and what to keep for tomorrow."""
    soon = [o for o in odds if o[0] >= today + timedelta(days=ODDS_SOON)]
    far = [o for o in soon if o[0] <= today + timedelta(days=ODDS_FAR)]
    shown = []
    if far:
        shown = [far[0]] + ([far[-1]] if far[-1][0] != far[0][0] else [])
    elif soon:
        shown = [soon[0]]
    view = [(end, holds, (previous or {}).get(end.isoformat())) for end, holds, _ in shown]
    return view, {end.isoformat(): holds for end, holds, _ in odds}


def read_flags(market, odds_shown, strikes):
    """The read, from the numbers: which leg moved 18K today, and the cases' direction and the shut market."""
    flags = {}
    if market and market["world_pct"] is not None and market["usd_pct"] is not None:
        w, u = abs(market["world_pct"]), abs(market["usd_pct"])
        if w >= DRIVER_MIN and w >= DRIVER_RATIO * u:
            flags["driver"] = "world"
        elif u >= DRIVER_MIN and u >= DRIVER_RATIO * w:
            flags["driver"] = "dollar"
    if strikes:
        flags["strikes_usual"] = strikes["usual_direction"]
        flags["strikes_bigger"] = strikes["bigger"]
        breaks = max((1 - holds for _, holds, _ in odds_shown), default=0)
        flags["shut_caution"] = bool(strikes["shut"]) and breaks >= SHUT_BREAK_ODDS
    return flags


def kept_tether(previous, reference, src):
    """Last night's Tether as the night before kept it ({"day", "price", "src"} in state.json), when it is the reading
    the header names (`reference["day"]`) and of the source `src`: {"price", "how"}, else None. `previous` is one kept reading
    or a list of them (the last two nights: a pull between NIGHT and midnight finds tonight's kept and reads last night's)."""
    for kept in (previous if isinstance(previous, (list, tuple)) else [previous]):
        if not kept or not reference or kept.get("day") != reference.get("day") or kept.get("src") != src:
            continue
        try:
            price = float(kept["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if price > 0:
            return {"price": price, "how": "the Tether last night's message read"}
    return None


def build_view(markets, world, usd, now, previous_odds=None, fetch_candles=None, fetch_odds=None, news=None,
               reference=None, fetch_tether=None, phone=None, previous_tether=None):
    """Everything the lens prints, read now. The fetchers default to tgju, Polymarket, the channels and Groq.
    `reference`: NOW's reference reading (reference_from); without it, tgju's last close. `fetch_tether`: tonight's
    Tether in rial, or None (tgju's latest tick, when it has a recent one); it raises when tgju is refused. `phone`
    (analysis/phone_fallback.Phone): asked only then, for the phone's tick, and for the close of the reference day when
    tgju's candle is refused; without it, none. Every use of the phone is printed."""
    from analysis.direction import live_gold_price
    from timeutil import local_date, local_now

    today = local_date(now)
    if fetch_candles is None:
        from collector.tgju import fetch_daily_candles

        def fetch_candles():
            out = {}
            for key, rows in (("geram18", 6), ("ons", 6), ("price_dollar_rl", 6), ("crypto-tether-irr", 6),
                              ("tether_history", 2500)):
                for attempt in (1, 2):           # once more after a timeout: one cost the run of 10-31 three lines
                    try:
                        out[key] = fetch_daily_candles("crypto-tether-irr" if key == "tether_history" else key, rows=rows)
                        break
                    except Exception as e:  # noqa: BLE001 -- the line says the close was not read
                        if attempt == 2 or "Timeout" not in type(e).__name__:
                            print(f"LENS: tgju {key} not read: {type(e).__name__}")
                            break
            return out
    if fetch_tether is None:
        def fetch_tether():
            from collector.tgju import fetch_live_tick
            tick = fetch_live_tick("crypto-tether-irr", now)
            print("LENS: tgju's Tether tick " + (f"{tick['price']:,.0f} at {tick['at']:%H:%M}Z" if tick else "none recent"))
            return tick["price"] if tick else None
    odds_read = {}
    if fetch_odds is None:
        from collector.polymarket import read as read_odds

        def fetch_odds(when):                    # the state of the read is kept beside the odds (130.21)
            got = read_odds(when)
            odds_read.update(state=got["state"], unparsed=len(got["unparsed"]))
            return got["odds"]
    if news is None:
        from intelligence import news_lens

        def news():
            heads = news_lens.day_headlines(now)
            return news_lens.read(heads), len(heads)
    candles = fetch_candles()
    tether_via = None
    try:
        tether_live = fetch_tether()
    except Exception as e:  # noqa: BLE001 -- tgju refused the runner: the phone's tick, or no Tether line tonight, never an old one
        print(f"LENS: tgju's Tether tick not read: {type(e).__name__}")
        tether_live, tick = None, phone.tether_tick(now) if phone else None
        if tick:
            tether_live, tether_via = tick["price"], "phone"
            print(f"LENS: the phone's Tether tick {tick['price']:,.0f} at {tick['at']:%H:%M}Z")
        elif phone:
            print("LENS: the phone has no Tether tick of the last hour")
    nobitex, tether_before = None, None
    if tether_live and reference:                        # tonight's tgju tick against last night's, one source at both ends
        tether_before = kept_tether(previous_tether, reference, "tgju")
        if tether_before is None and phone:              # not kept (the first night, a night missed): the phone's copy of it
            tick = phone.tether_tick(reference["at"])
            if tick:
                tether_before = {"price": tick["price"], "how": f"the phone's tgju tick of {tick['at']:%H:%M}Z, the reference reading's time"}
    elif not tether_live and phone and reference:        # no tgju tick, the phone's copy of it neither: Nobitex, both ends
        then = kept_tether(previous_tether, reference, "nobitex")
        nobitex = {"now": phone.nobitex_now(now), "ref": then and {"price": then["price"], "at": reference["at"]}
                   or phone.nobitex_at(reference["at"])}
    market = market_now(live_gold_price(markets), world, usd, candles, today.isoformat(), reference, tether_live,
                        tether_via, phone.tether_close if phone else None, nobitex, tether_before)
    if market and (market.get("tether_from") or market.get("tether_refused")):
        print("LENS: Tether: " + (market["tether_from"] or f"refused, {market['tether_refused']}"))
    odds_shown, odds_state = odds_view(fetch_odds(now), previous_odds, today)
    picks, headlines = news()
    seed = case_library.load()
    strikes, deals = case_library.summary(seed, "strike"), case_library.summary(seed, "deal")
    tether_state = None                  # tonight's reading, whether or not a change could be printed: tomorrow's comparison
    if tether_live:
        tether_state = {"day": today.isoformat(), "price": tether_live, "src": "tgju"}
    elif nobitex and nobitex.get("now"):
        tether_state = {"day": today.isoformat(), "price": nobitex["now"]["price"], "src": "nobitex"}
    return {"at": local_now(now), "market": market, "odds": odds_shown, "odds_state": odds_state, "odds_read": ("near" if odds_read.get("state") == "ok" and not odds_shown else odds_read.get("state")),
            "tether_state": tether_state, "closes18": candles.get("geram18") or [],     # NIGHT's speed reads them (130.23)
            "news": picks, "headlines": headlines, "strikes": strikes, "deals": deals,
            "base": seed["base"], "first_case": min(c["date"] for c in seed["cases"]),
            "flags": read_flags(market, odds_shown, strikes)}
