import json
import os
from datetime import datetime, timedelta
from dataclasses import replace

from collector.kitco import get_world_gold_price
from collector.bonbast import get_usd_sell_rate
from collector.goldika import _utc as goldika_utc
from collector.iran import get_market_prices
from analysis.snapshot_builder import build_analysis_snapshot
from collector.news.ingest import run_news_ingestion

from caluclator.gold import calculate_fair_price, find_lowest_market_price, premium_percent
from platforms import gram_markets
from caluclator.signal_state import build_signal_state
from caluclator.trends import get_trend_summary, get_market_spread
from caluclator.momentum import build_momentum_context
from persistence.state import load_state, save_state

from alerts.telegram_signal import build_buy_signal_message, send_buy_signal
from analysis.confirmation import SignalConfirmation, resolve_signal_confirmation
from caluclator.signals import DEFAULT_COOLDOWN_HOURS
from alerts.telegram import (
    send_alert as send_telegram_alert,
    send_manual_update as send_telegram_manual,
    send_data_unavailable as send_telegram_unavailable,
    send_processing as send_telegram_processing,
    send_daily_recap as send_telegram_recap,
)
from alerts.telegram_update_v1 import send_update_v1
from validation.data import validate_world_gold, validate_usd_rate, validate_market_prices, validate_fair_price, STALE_LOOKBACK_DAYS, MAX_QUOTE_AGE_HOURS
from database.connection import get_session
from database.repository import save_market_snapshot, save_market_state, save_price_observation, get_input_directions, get_recent_platform_prices, get_latest_node_reading
from intelligence.freshness import evaluate_freshness
from update.baseline_resolver import resolve_update_baselines
from analysis.bubble_position import (
    resolve_bubble_position,
    resolve_decision_valuation,
    resolve_bubble_trend,
    resolve_change_magnitude,
    resolve_relative_valuation,
    cheap_basis_price,
    signed_gap,
)


def load_config():
    with open("config/config.json", "r", encoding="utf-8") as f:
        return json.load(f)


def _fallback_world_from_history(history):
    """Cached world gold price and the time it was actually observed.

    The observation time is returned, not discarded, so the caller can record the
    value's real age. Without it the row is persisted as though it were collected
    now, and nothing downstream can tell a cached quote from a live one.
    """
    if not history:
        return None, None
    last = history[-1]
    ts_str = last.get("timestamp")
    if not ts_str:
        return None, None
    try:
        ts = datetime.fromisoformat(ts_str)
    except ValueError:
        return None, None
    now = datetime.utcnow()
    if (now - ts).total_seconds() / 3600 > 6:
        return None, None
    return last.get("world_gold"), ts


def _fallback_world_from_db(max_age_hours=6):
    """As above, from the persisted observation stream. Returns (price, observed_at)."""
    from database.models import PriceObservation
    from sqlalchemy import desc
    session = get_session()
    if session is None:
        return None, None
    try:
        obs = session.query(PriceObservation).filter(PriceObservation.instrument == "XAUUSD").order_by(desc(PriceObservation.timestamp)).first()
        if obs is None or obs.price is None:
            return None, None
        age_hours = (datetime.utcnow() - obs.timestamp).total_seconds() / 3600
        if age_hours > max_age_hours:
            return None, None
        return float(obs.price), obs.timestamp
    except Exception as e:
        print(f" World Gold DB fallback failed: {e}")
        return None, None
    finally:
        session.close()


def _generate_collection_run_id():
    return f"run_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"


def _read_session():
    """A session for the reads the record mirror can serve when Neon is out of reach
    (persistence/mirror.py, SP_D_HANDOFF.md section 37.12): the valuation rank, the platform
    history, the confirmation, UPDATE's context and baselines, momentum. Otherwise, and for
    every writer, `get_session()` as before."""
    from persistence import mirror
    if mirror.enabled() and not mirror.reachable() and mirror.built_at() is not None:
        return mirror.read_session()
    return get_session()


def _history_session(fallback):
    """The session for the reads of the price history every run repeats: the local copy, brought up to date, while
    Neon answers (persistence/mirror.history_session, SP_D_HANDOFF.md section 104); else `fallback()`, as before."""
    from persistence import mirror
    session = mirror.history_session() if mirror.enabled() and mirror.reachable() else None
    return session if session is not None else fallback()


def _resolve_decision_valuation(premium, thresholds):
    """The valuation leg, or an abstention.

    Non-blocking in the same way `_build_valuation_context` is: a database failure
    must degrade the decision to UNKNOWN, never prevent the run. UNKNOWN reaches the
    conflict matrix as an abstention, which is the fail-safe law -- on missing data,
    abstain rather than extrapolate.
    """
    from analysis.bubble_position import DecisionValuation
    try:
        session = _read_session()
        if session is None:
            return DecisionValuation(premium=premium)
        return resolve_decision_valuation(session, premium, thresholds)
    except Exception as e:
        print(f"Decision valuation failed, abstaining: {e}")
        return DecisionValuation(premium=premium)


# Rows re-read when a new trading day is due and history is stored: covers Fridays,
# holidays and a few missed days.
TGJU_WINDOW_ROWS = 10

# History is filled a page per run, oldest first, from where the stored history ends:
# 3,964 dollar days take four runs. The whole history in one request failed from the
# runner at 14:00 on 2026-09-30 (SP_C_HANDOFF.md section 43).
TGJU_BACKFILL_PAGE_ROWS = 1000

# An instrument whose newest stored candle is older than this pages forward rather than
# re-reading the newest days, so a long outage is filled from where it began.
TGJU_BACKFILL_AFTER_DAYS = 30


def _tgju_requests(coverage, today):
    """{tgju key: (start, rows, order)} from {name: (stored count, latest date)}.

    An instrument with no stored candle, or a latest one more than
    TGJU_BACKFILL_AFTER_DAYS old, asks for the next page of its history, oldest first,
    starting at its stored count. tgju's oldest-first offsets do not move, because new
    days only append; a skipped row can only make pages overlap, never leave a gap.
    Otherwise it asks for the newest days, enough to reach back past its latest candle.
    """
    from collector.tgju import INSTRUMENTS

    needed = {}
    for key, name in INSTRUMENTS.items():
        count, latest = coverage.get(name, (0, None))
        if latest is None or (today - latest).days > TGJU_BACKFILL_AFTER_DAYS:
            needed[key] = (count, TGJU_BACKFILL_PAGE_ROWS, "asc")
        else:
            needed[key] = (0, max(TGJU_WINDOW_ROWS, (today - latest).days + 5), "desc")
    return needed


def _tgju_last_trading_day(today, key="geram18"):
    """The newest candle tgju can have for `key` before `today`: the last earlier day its
    market trades (Iran: not Friday; world gold: not Saturday or Sunday). Public holidays
    are not known here; after one, runs simply keep asking until a newer candle appears."""
    from collector.tgju import CLOSED_WEEKDAYS
    closed = CLOSED_WEEKDAYS.get(key, (4,))
    day = today - timedelta(days=1)
    while day.weekday() in closed:
        day -= timedelta(days=1)
    return day


def _collect_tgju_candles(now=None):
    """Collect tgju's daily candles and store the completed days not stored yet.

    SP-D technical-analysis track (SP_C_HANDOFF.md sections 41.6, 43). Scheduled runs
    only. While an instrument's history is missing, each run stores one more page of
    it. After that tgju is asked only while the newest stored candle is older than the
    last trading day, so about once a day, and then for a short window. Today's candle is never stored, because
    it is not complete. A stored day that tgju has since changed is reported, not
    overwritten. Never raises, and the collector is bounded by its own deadline, so it
    cannot hold or fail a run.
    """
    session = None
    try:
        from datetime import date
        from collector.tgju import INSTRUMENTS, SOURCE, UNITS, collect_daily_candles
        from database.repository import get_daily_candle_coverage, save_daily_candles
        from timeutil import local_now
        from validation.data import classify_daily_candle

        session = get_session()
        if session is None:
            print("TGJU: database unavailable, nothing collected")
            return
        now = now or datetime.utcnow()
        today = local_now(now).date()
        coverage = get_daily_candle_coverage(session, SOURCE)
        latest = {name: last for name, (_, last) in coverage.items()}
        if all(latest.get(name) is not None and latest[name] >= _tgju_last_trading_day(today, key)
               for key, name in INSTRUMENTS.items()):
            print(f"TGJU: up to date, latest {max(latest.values())}")
            return
        plan = _tgju_requests(coverage, today)
        for key, result in collect_daily_candles(rows=plan).items():
            if result["status"] != "OK":
                print(f"TGJU {key}: {result['status']}")
                continue
            candles, invalid = [], 0
            for c in result["candles"]:
                trade_date = date.fromisoformat(c["date"])
                if trade_date >= today:
                    continue
                quality = classify_daily_candle(c)
                if quality == "INVALID":
                    invalid += 1
                    continue
                candles.append({**c, "trade_date": trade_date, "quality": quality})
            try:
                inserted, revised = save_daily_candles(
                    session, SOURCE, INSTRUMENTS[key], UNITS[key], candles, now)
            except Exception as e:
                session.rollback()
                print(f"TGJU {key}: store failed: {e}")
                continue
            line = f"TGJU {key}: {inserted} new"
            if plan[key][2] == "asc":
                line += f" (history page from row {plan[key][0]})"
            if candles:
                newest = max(candles, key=lambda c: c["trade_date"])
                line += f", latest {newest['date']} close {newest['close']:,.0f}"
            if revised:
                line += (f", {len(revised)} changed by tgju since stored, kept as first seen "
                         f"({', '.join(str(d) for d in revised[:3])})")
            if invalid:
                line += f", {invalid} without a valid price skipped"
            print(line)
    except Exception as e:
        print(f"TGJU collection failed: {e}")
    finally:
        if session is not None:
            session.close()


ROOM_INPUTS = {  # stored name -> (source, unit): the room's daily readings (SP_D_HANDOFF.md section 27)
    "TSE_TEDPIX": ("tablokhani", "POINTS"), "AFRAN_LAST": ("tablokhani", "IRR"),
    "ETFBAZ_USDT_IRR": ("etfbaz", "IRR"), "ETFBAZ_USD_IRR": ("etfbaz", "IRR"), "ETFBAZ_MELTED_GOLD": ("etfbaz", "IRR"),
    "ETFBAZ_GOLD_18K": ("etfbaz", "IRR"), "ETFBAZ_XAU_USD": ("etfbaz", "USD"), "ETFBAZ_TEDPIX": ("etfbaz", "POINTS"),
}


def _phone_etfbaz(now, today, names):
    """etfbaz's items the runner could not read, from the phone's rows (analysis/phone_fallback.py; SP_D_HANDOFF.md 130.11):
    {name: value}, each within 10% of its series' last stored close, and what was used, refused or not judged is printed.
    Empty when the phone had none. Never raises."""
    from analysis.phone_fallback import Phone

    got = Phone(get_session).etfbaz_today(now, names, today)
    if got is None:
        print("ROOM inputs: etfbaz not read by the runner, and the phone's rows not read")
        return {}
    kept, refused, unchecked = got
    print("ROOM inputs: etfbaz not read by the runner; from the phone: " + (", ".join(f"{n} {v:,.0f}" for n, v in kept.items()) or "nothing")
          + (f"; refused, more than 10% from the last close: {', '.join(f'{n} {v:,.0f} (was {k:,.0f})' for n, (v, k) in refused.items())}" if refused else "")
          + (f"; not judged, no close in the last 10 days: {', '.join(unchecked)}" if unchecked else ""))
    return kept


def _collect_room_inputs(now=None):
    """The room's daily readings from the sources GitHub's runner reaches: from tablokhani, Afran's
    last close, and the stock index once the Tehran exchange has closed; from etfbaz, from 21:00,
    the day's Tether, dollar, melted-gold quote, 18K and world gold. One row a day per instrument in
    market_daily_candles, the first seen kept; TSETMC and fipiran wait for the Iran-side collector.
    Never raises."""
    from collector import etfbaz, tablokhani
    from database.repository import save_daily_candles
    from timeutil import local_date, local_now, to_jalali

    session = get_session()
    if session is None:
        return
    try:
        now = now or datetime.utcnow()
        day, hour = local_date(now), local_now(now).hour
        jy, jm, jd = to_jalali(day)
        readings = {}
        t = tablokhani.collect()
        if t["afran_close"]:
            readings["AFRAN_LAST"] = t["afran_close"]
        if t["tedpix"] and t["tse_state"] == "closed" and hour >= 13:
            readings["TSE_TEDPIX"] = t["tedpix"]
        errors = list(t["errors"])
        if hour >= 21:
            e = etfbaz.collect()
            failed = e.pop("errors")
            errors += failed
            readings.update(e)
            if failed:          # the runner is refused: the phone's rows of the last hour fill what is missing (130.11)
                readings.update(_phone_etfbaz(now, day, [n for n in ROOM_INPUTS if n.startswith("ETFBAZ_") and n not in e]))
        stored = []
        row = lambda value: {"trade_date": day, "jdate": f"{jy:04d}/{jm:02d}/{jd:02d}", "open": value, "high": value,
                             "low": value, "close": value, "quality": "LAST_KNOWN"}
        try:
            for name, value in readings.items():
                source, unit = ROOM_INPUTS[name]
                inserted, _ = save_daily_candles(session, source, name, unit, [row(value)], now)
                if inserted:
                    stored.append(f"{name} {value:,.0f}")
        except Exception as e:
            from persistence import spool
            if not (spool.unreachable(e) and readings):
                raise
            session.rollback()
            # one a day, as stored: the first value seen is the day's
            waiting = {(x["payload"]["instrument"], x["payload"]["candles"][0]["trade_date"])
                       for x in spool.held() if x["kind"] == "candles"}
            held = [name for name, value in readings.items() if (name, day) not in waiting and spool.hold("candles", {
                "source": ROOM_INPUTS[name][0], "instrument": name, "unit": ROOM_INPUTS[name][1],
                "candles": [row(value)], "collected_at": now})]
            print(f"ROOM inputs held for the database: {', '.join(held) or 'already held today'}")
            return
        print("ROOM inputs: " + (", ".join(stored) if stored else "nothing new today")
              + (f"; unavailable: {', '.join(errors)}" if errors else ""))
    except Exception as e:
        session.rollback()
        print(f"ROOM inputs failed: {e}")
    finally:
        session.close()


WRITE_BACK_KINDS = ("reading", "observation", "candles", "news", "forecast", "message")


def _write_back_kinds(config=None):
    """The kinds of held writes that go back to Neon by themselves (config spool.write_back): true for every
    kind, false for none, or a list of kinds. Held for review on 2026-10-30 (owner: "we should only write back
    the data we will use and is trustworthy ... clean up, and once confirmed move it to neon"; SP_D_HANDOFF.md
    section 70); the owner confirmed readings, observations and daily inputs, news kept locally (73). Without
    the key, every kind, as before."""
    try:
        value = (config if config is not None else load_config()).get("spool", {}).get("write_back", True)
    except Exception:  # noqa: BLE001 -- no config, the behaviour before the switch
        value = True
    if value is True:
        return set(WRITE_BACK_KINDS)
    if not value:
        return set()
    return {k for k in value if k in WRITE_BACK_KINDS}


def _write_back_on(config=None):
    """Whether any held write goes back to Neon by itself."""
    return bool(_write_back_kinds(config))


def _flush_spool(config=None):
    """Write back what was held while the database was out of reach (persistence/spool.py, SP-D
    section 35.4). Scheduled runs only, before the run takes its time and before the stale-quote check
    reads the platform history, so the check sees the held readings. Not while config spool.write_back is
    false (section 70): the writes stay held for review. Never raises."""
    from persistence import spool

    entries = spool.held()
    if not entries:
        return
    kinds = _write_back_kinds(config)
    if not kinds:
        print(f"SPOOL: {len(entries)} held writes kept for review, not written back (config spool.write_back)")
        return
    kept = [e for e in entries if e["kind"] not in kinds]
    entries = [e for e in entries if e["kind"] in kinds]
    if kept:
        print(f"SPOOL: {len(kept)} held writes of other kinds kept, not written back (config spool.write_back)")
    if not entries:
        return
    session = get_session()
    if session is None:
        return
    try:
        from database.repository import spool_writers
        entries, deferred = _recheck_held(session, entries)
        if deferred:
            print(f"SPOOL re-check: {deferred} held quotes deferred by the stale-quote rules")
        written, dropped, left = spool.flush(session, spool_writers(session, entries), entries, keep=kept)
        print(f"SPOOL: {written} held writes stored, {dropped} rejected, {left} still held")
        if written:
            _reevaluate_after_write_back(config)
    except Exception as e:
        session.rollback()
        print(f"SPOOL: {len(entries)} held writes wait: {str(e).strip().splitlines()[0][:160]}")
    finally:
        session.close()


def _reevaluate_after_write_back(config):
    """A write-back can bring the observation an evaluation was waiting for, however old its target: every
    unresolved horizon in the window is asked once more (SP_D_HANDOFF.md section 104). Never raises."""
    try:
        from analysis.outcome_evaluator import backfill_outcome_evaluations, outcome_backfill_on
        if not outcome_backfill_on(config):
            print("Outcome backfill after the write-back: parked by config (analysis_wing.outcome_backfill)")
            return
        print(f"Outcome backfill after the write-back: {backfill_outcome_evaluations(config=config, retry_all=True)} evaluation(s)")
    except Exception as e:  # noqa: BLE001
        print(f"Outcome backfill after the write-back failed: {e}")


def _recheck_held(session, entries):
    """The stale-quote rules for readings held while the database was out of reach (SP-D section 37.1).

    Held readings skipped the repeat and jump rules: those need the stored platform history, and the
    database was the thing missing. Before the write-back each held reading is judged as its run would
    have judged it with the database up -- validation.data.defer_stale_quotes, in time order, against
    the stored history and the held readings before it. A deferred quote leaves the reading with its
    price observations; the reading's premium and platform fields are recomputed from the quotes that
    remain, and a reading left with fewer than MIN_WORKING_SOURCES is dropped, as its run would have
    skipped it. Returns (entries, quotes deferred). Raises when the history cannot be read, so nothing
    is written unchecked."""
    from caluclator.gold import premium_percent
    from caluclator.structure import evaluate_structure
    from platforms import gram_markets
    from database.repository import get_recent_platform_prices
    from validation.data import MIN_WORKING_SOURCES, STALE_LOOKBACK_DAYS, defer_stale_quotes

    readings = sorted((e for e in entries if e["kind"] == "reading"), key=lambda e: e["payload"]["snapshot"]["timestamp"])
    if not readings:
        return entries, 0
    first = readings[0]["payload"]["snapshot"]["timestamp"]
    history = list(get_recent_platform_prices(session, first - timedelta(days=STALE_LOOKBACK_DAYS)))
    holds, out_quotes, out_runs, deferred_count, skipped = {}, set(), set(), 0, set()
    for k, e in enumerate(readings):
        p = e["payload"]
        snap, ts = p["snapshot"], p["snapshot"]["timestamp"]
        valid = {pp["platform_name"]: {"price": float(pp["price_irr"]), "status": "OK"} for pp in p["platform_prices"]}
        deferred = defer_stale_quotes(valid, history, ts, holds)
        for name, reason in deferred:
            print(f"SPOOL re-check {ts:%Y-%m-%d %H:%M}: deferred {name}: {reason}")
        if deferred:
            names = {name for name, _ in deferred}
            deferred_count += len(names)
            out_quotes |= {(name.lower(), ts) for name in names}
            if len(valid) < MIN_WORKING_SOURCES or not gram_markets(valid):
                out_runs.add(ts)
                skipped.add(id(e))
                print(f"SPOOL re-check {ts:%Y-%m-%d %H:%M}: {len(valid)} platforms remain; the reading is dropped")
                continue
            p["platform_prices"] = [pp for pp in p["platform_prices"] if pp["platform_name"] not in names]
            fair = snap["fair_price"]
            snap["premium_percent"] = premium_percent(fair, min(v["price"] for v in gram_markets(valid).values()))
            if p.get("state"):
                structure = evaluate_structure(valid, fair)
                p["state"].update({"structure_state": structure["state"],
                                   **{key: structure[key] for key in ("platform_average", "platform_high", "platform_low",
                                                                      "platform_spread", "platforms_below_fair",
                                                                      "platforms_above_fair")}})
        history.extend((f"held-{k}", ts, name, v["price"]) for name, v in valid.items())

    def keep(e):
        if e["kind"] == "reading":
            return id(e) not in skipped
        if e["kind"] == "observation":
            q = e["payload"]
            if q["timestamp"] in out_runs:
                return False
            return not (q["instrument"] == "REP_IRAN_GOLD" and (q["source"], q["timestamp"]) in out_quotes)
        return True
    return [e for e in entries if keep(e)], deferred_count


def _hold_reading(now, fair, premium, world, usd, signal_state, platform_prices, collection_mode):
    """Keep this run's reading -- its snapshot, platform prices and market state -- for when the
    database is back (SP-D section 35.4). The relative-valuation context is not computed: it reads
    the database, and the reading records what the run knew."""
    from database.repository import market_state_fields
    from persistence import spool

    from persistence import mirror

    snapshot = {"timestamp": now, "fair_price": fair, "premium_percent": premium, "world_gold_usd": world,
                "usd_irr": usd, "signal": signal_state.final_decision, "confidence": None,
                "collection_mode": collection_mode}
    held = spool.hold("reading", {"snapshot": snapshot, "platform_prices": platform_prices,
                                  "state": market_state_fields(signal_state)})
    if held:
        mirror.add_held(snapshot, platform_prices)      # so the next run's reads see it (section 37.12)
    return held


def _recent_platform_history(now):
    """Stored platform prices for the stale-quote check, or an empty list.

    Fails open: without history no quote is deferred, because dropping a price on a
    guess is worse than keeping it -- and the confirmation check below still fails
    closed, so a stale quote that slips through cannot carry a signal on its own.
    """
    session = _history_session(_read_session)
    if session is None:
        return []
    try:
        return get_recent_platform_prices(session, now - timedelta(days=STALE_LOOKBACK_DAYS))
    except Exception as e:
        print(f"Platform history unavailable, stale-quote check skipped: {e}")
        return []
    finally:
        session.close()


NODE_MAX_AGE_MINUTES = 30   # the node reads every 15 minutes: two missed readings and the platform stays out
# What the phone reads as a stand-by (owner, 2026-11-08; SP_D_HANDOFF.md section 105): platform, source, instrument, and
# whether both sides are published. WallGold's buy and sell answers are one number (64.3), so it stays one-sided as read.
NODE_STANDBY = (("WallGold", "wallgold", "WALLGOLD_18K", False), ("Goldika", "goldika", "GOLDIKA_18K", True))


def _quote_from_node(raw_markets, now, platform, source, instrument, two_sided=True):
    """Put `platform`'s newest OK reading from the Iran-side node into `raw_markets`. It enters validation like any
    platform's, the source's own price time where the node kept one and otherwise the read time as the quote's time, so
    the stale-quote rules apply to it. Fails open: without the database or a recent reading the platform stays as its
    collector left it."""
    session = get_session()
    if session is None:
        return
    try:
        row = get_latest_node_reading(session, source, instrument, now - timedelta(minutes=NODE_MAX_AGE_MINUTES))
        if row is None:
            print(f" {platform}: no node reading in the last {NODE_MAX_AGE_MINUTES} minutes")
            return
        ask, bid = float(row.ask), float(row.bid)
        quote = {"price": ask, "status": "OK", "quoted_at": goldika_utc(row.detail) or row.observed_at}
        if two_sided:
            quote.update(buy=ask, sell=bid)
        raw_markets[platform] = quote
        print(f" {platform}: from the Iran node ({row.node}, read {(now - row.observed_at).total_seconds() / 60:.0f} min ago)")
    except Exception as e:
        print(f" {platform}: node reading unavailable: {e}")
    finally:
        session.close()


def _daric_from_node(raw_markets, now):
    """Daric's quote from the Iran-side node when the runner is refused (SP_D_HANDOFF.md
    section 30). Daric answers 403 to GitHub's addresses; the owner's phone in Iran reads
    it every 15 minutes into iran_node_readings."""
    if raw_markets.get("Daric", {}).get("status") != "OK":
        _quote_from_node(raw_markets, now, "Daric", "daric", "DARIC_18K")


def _standby_from_node(raw_markets, now):
    """WallGold's and Goldika's quote from the phone when the runner has no live one (SP_D_HANDOFF.md section 105): the
    read failed, or the CDN served a copy older than validation accepts, as Goldika's did from 2026-10-01
    (SP_C_HANDOFF.md section 44)."""
    for platform, source, instrument, two_sided in NODE_STANDBY:
        info = raw_markets.get(platform, {})
        quoted = info.get("quoted_at")
        if info.get("status") != "OK" or (quoted is not None and now - quoted > timedelta(hours=MAX_QUOTE_AGE_HOURS)):
            _quote_from_node(raw_markets, now, platform, source, instrument, two_sided)


def _resolve_signal_confirmation(markets, fair, usd, world_from_fallback, thresholds):
    """The checks a BUY/SELL candidate must pass, or a failed set.

    Fails closed, unlike the valuation leg's abstention and the push's fail-open: a
    check that cannot run holds the signal, because a recommendation that cannot show
    its evidence must not be sent (SP_C_HANDOFF.md section 38).
    """
    session = _history_session(_read_session)
    if session is None:
        return SignalConfirmation(world_live=not world_from_fallback, status="NO_SESSION")
    try:
        return resolve_signal_confirmation(session, markets, fair, usd,
                                           world_from_fallback, thresholds)
    except Exception as e:
        print(f"Signal confirmation failed, holding any signal: {e}")
        return SignalConfirmation(world_live=not world_from_fallback, status="ERROR")
    finally:
        session.close()


def _send_buy_signal(markets, fair, premium, signal_state, confirmation, baselines,
                     thresholds):
    """Resolve UPDATE's presentation values for this reading and send the BUY message to Telegram, the
    only channel since the owner removed email on 2026-11-04 (SP_D_HANDOFF.md section 92)."""
    run_premium = baselines.run.premium_percent if baselines and baselines.run else None
    run_elapsed_hours = None
    if baselines and baselines.run and baselines.run.timestamp:
        run_elapsed_hours = (datetime.utcnow() - baselines.run.timestamp).total_seconds() / 3600.0
    _, _, _, valuation = _resolve_presentation_context(
        premium, run_premium, markets=markets, fair=fair,
        run_basis_gap=_basis_change(markets, fair, baselines),
        run_elapsed_hours=run_elapsed_hours,
    )
    text = build_buy_signal_message(
        fair=fair, markets=markets, signal_state=signal_state, confirmation=confirmation,
        valuation=valuation, baselines=baselines,
        cooldown_hours=thresholds.get("cooldown_hours", DEFAULT_COOLDOWN_HOURS),
    )
    try:
        send_buy_signal(text)
    except Exception as e:
        print(f"ERROR: Telegram BUY signal failed: {e}")


def _build_valuation_context(premium, markets=None, fair=None, thresholds=None):
    """Capture the relative valuation that accompanied this decision.

    Stored alongside the decision so the scorecard can later attribute an outcome
    to what the system knew at the time, rather than to whatever the logic would
    compute when the scoring runs.

    Non-blocking: returns None on any failure, since a missing context must never
    prevent a decision from being persisted.
    """
    session = _history_session(get_session)
    if session is None:
        return None
    try:
        position = resolve_bubble_position(session, current_bubble=premium,
                                           thresholds=thresholds)
        # Which sample the reader's valuation was drawn from. The message does not
        # say, because the line it qualifies claims only "the last 30 days" and that
        # is true on either path, but an audit needs to know whether a reading was
        # ranked against verified scheduled history or a mixed-provenance window.
        valuation = resolve_relative_valuation(session, markets=markets, fair_price=fair)
        sampling = {
            "basis": "cheap_3",
            "basis_gap": valuation.gap,
            "basis_price": valuation.basis_price,
            "bigger_than": valuation.bigger_than,
            "deep_at": valuation.deep_at,
            "sampling": valuation.sampling,
            "sample_size": valuation.sample_size,
            "coverage_days": valuation.coverage_days,
            "status": valuation.status,
        }
        if position.band == "INSUFFICIENT_DATA":
            return {"band": "INSUFFICIENT_DATA", "sample_size": position.sample_size,
                    "valuation": sampling}
        return {
            "valuation": sampling,
            "bubble": position.bubble,
            "percentile": position.percentile,
            "band": position.band,
            "cheap_below": position.cheap_below,
            "expensive_above": position.expensive_above,
            "window_days": position.window_days,
            "sample_size": position.sample_size,
            "coverage_days": position.coverage_days,
            "confidence": position.confidence,
            "drift": position.drift,
        }
    except Exception as e:
        print(f" Valuation context unavailable: {e}")
        return None
    finally:
        session.close()


def _last_alert_time(state):
    """When the last alert was actually sent, from the persisted alert history.

    The hysteresis gate needs this to tell a live cooldown from an expired one.
    Returns None when nothing has been alerted or the record cannot be parsed, which
    the gate treats as an expired cooldown rather than an indefinite suppression.
    """
    history = (state or {}).get("alert_history") or []
    for entry in reversed(history):
        stamp = entry.get("timestamp")
        if not stamp:
            continue
        try:
            return datetime.fromisoformat(stamp)
        except (TypeError, ValueError):
            continue
    return None


def _send_analyze_report():
    """Answer the Telegram Analyze command from persisted state.

    Reads only. Non-blocking in the same sense as the rest of the presentation layer:
    a failure here degrades to a message saying so rather than a silent absence.
    """
    from analysis.analyze_report import build_analyze_report
    from alerts.telegram_analyze import build_unavailable_message, send_analyze

    if not _database_reachable():
        from alerts.telegram import _send, tagged
        _send(tagged(build_unavailable_message(), "analyze"))
        print("REPORT: the database is out of reach; said so")
        return
    session = get_session()
    if session is None:
        print("REPORT: no database session")
        return
    try:
        report = build_analyze_report(session)
        send_analyze(report)
        print(f"REPORT sent. status={report.status} "
              f"readings={report.health.readings} cases={report.level.cases}")
    except Exception as e:
        print(f"REPORT failed: {e}")
    finally:
        session.close()


DIRECTION_SLOTS = (6, 13)       # Tehran hours: the first scheduled run from each computes the panel


def _direction_slot(now):
    """"06:00" or "13:00", the latest slot this Tehran hour has reached, or None before 06:00."""
    from timeutil import local_now

    hour = local_now(now).hour
    reached = [h for h in DIRECTION_SLOTS if hour >= h]
    return f"{reached[-1]:02d}:00" if reached else None


def _direction_precompute(markets, signal_state, now):
    """Compute and store the DIRECTION panel once per slot, after resolving the forecasts
    whose horizon has passed (SP-D, SP_D_HANDOFF.md section 4). Never raises: Direction is evidence,
    and a failure here must not cost the run its push or recap."""
    slot = _direction_slot(now)
    if slot is None:
        return
    from analysis.direction import resolve_direction
    from analysis.direction_ledger import apply_gate, assess, resolve_pending
    from database.repository import (direction_snapshot_exists, resolved_direction_snapshots,
                                     save_direction_snapshot)
    from timeutil import local_date

    session = get_session()
    if session is None:
        return
    try:
        day = local_date(now)
        if direction_snapshot_exists(session, day, slot):
            return
        resolved = resolve_pending(session, now)
        system = {"final_decision": signal_state.final_decision, "valuation": signal_state.valuation,
                  "candidate": signal_state.candidate_decision} if signal_state else {}
        panel = resolve_direction(session, markets=markets, system=system, now=now)
        if panel.status != "OK":
            print(f"DIRECTION: {panel.status}; the next run retries")
            return
        for alarm in apply_gate(panel, assess(resolved_direction_snapshots(session))):
            print(f"DIRECTION ALARM: {alarm}")
        panel.demand = _gold_demand(session)
        snapshot_id = save_direction_snapshot(session, panel, day, slot)
        print(f"DIRECTION: {slot} panel {snapshot_id} stored ({panel.stance.get('label')}, "
              f"{', '.join(panel.position.get('tags', [])) or 'no tags'}); {resolved} forecasts resolved")
    except Exception as e:
        session.rollback()
        print(f"DIRECTION failed: {e}")
    finally:
        session.close()


def _fund_days(session):
    """The gold funds' individuals by day: src/seed's daily totals, then the days the Iran node sent after them, a
    fund's latest copy of a day, a day counting when gold_demand.MIN_FUNDS of the seed's funds have it. Raises when
    the node's days cannot be read."""
    from datetime import date as _date, datetime as _dt
    from analysis import gold_demand
    from database.repository import get_node_rows
    seed = json.load(open(os.path.join(SEED_DIR, "gold_fund_daily.json"), encoding="utf-8"))
    totals = {_date.fromisoformat(k): v[:4] for k, v in seed["days"].items()}
    seed_end, funds = max(totals), set(seed["funds"])
    by_day = {}
    for row in get_node_rows(session, "tsetmc", _dt.combine(seed_end, _dt.min.time())):
        record, day = row.payload or {}, row.detail or ""
        code = str(record.get("insCode") or row.instrument.replace("CLIENTTYPE_", ""))
        if len(day) != 8 or code not in funds:
            continue
        day = _date(int(day[:4]), int(day[4:6]), int(day[6:]))
        if day > seed_end:
            by_day.setdefault(day, {})[code] = record
    for day, records in by_day.items():
        if len(records) >= gold_demand.MIN_FUNDS:
            totals[day] = [sum(float(r.get(k) or 0) for r in records.values())
                           for k in ("buy_I_Value", "buy_I_Count", "sell_I_Value", "sell_I_Count")]
    return totals


def _gold_demand(session):
    """The gold funds' last 7 trading days for Direction's GOLD DEMAND (analysis/gold_demand.py, SP-D
    section 35.11). {} on failure or without enough days: the section is then left out."""
    from analysis import gold_demand
    try:
        totals = _fund_days(session)
        days = sorted(totals)
        return gold_demand.assess(days, [totals[d] for d in days])
    except Exception as e:
        print(f"GOLD DEMAND unavailable: {e}")
        return {}


TABLOKHANI_WINDOW = 10      # tablokhani publishes 10-day averages only
FUNDS_KEPT = "funds_reading"  # state: the day's last complete tablokhani reading (SP-D section 54)


def _keep_funds_reading(state, now):
    """Keep this scheduled run's tablokhani reading when it is complete, so a later run whose own read times
    out -- 7 of 16 runs on 2026-10-21, the 21:00 one among them on three nights of four -- still has the
    day's funds (SP-D section 54). The run's one read is reused, nothing is asked again."""
    from analysis import gold_demand
    from collector import tablokhani
    flows = tablokhani.collect()["flows"]
    if len(flows) >= gold_demand.MIN_FUNDS:
        state[FUNDS_KEPT] = {"at": now.isoformat(), "flows": {s: list(v) for s, v in flows.items()}}


PULSES_KEPT = 30            # the pulses already sent, by "day:kind", so none is sent twice


def _chart_pulse(now, state):
    """The pulse (SP-D section 56; owner, 2026-10-22): a push when 18K's daily close breaks out of a box, up or
    down, or out of a flag. Once a Tehran day, at the first scheduled run (06:00): yesterday's candle is complete
    by then, while the 21:00 run cannot see the day's own close. The candles come from tgju in one request, the
    route for readers of the recent chart (persistence/candle_cache.direct); a failed read is tried again at the
    next run, and so is a message Telegram refused. Each event is sent once. Never raises."""
    try:
        import numpy as np
        from alerts.telegram_pulse import PUSHED, build_pulse_message, send_pulse
        from analysis.direction import GOLD
        from caluclator import patterns
        from persistence.candle_cache import direct
        from timeutil import local_date

        today = local_date(now).isoformat()
        if state.get("pulse_checked") == today:
            return
        rows = direct(GOLD, local_date(now))
        if len(rows) < 60:
            print(f"PULSE: {len(rows)} tgju candles, too few; tried again at the next run")
            return
        dates = [r.trade_date for r in rows]
        h, l, c = (np.array([float(getattr(r, k)) for r in rows]) for k in ("high", "low", "close"))
        found = patterns.read(dates, h, l, c)
        sent = state.setdefault("pulses", [])
        told, refused = [], []
        undone = {(d, k) for d, k, _back in found.get("back", [])}
        for day, kind, level, target, stop in found["events"]:
            key = f"{day.isoformat()}:{kind}"
            if kind not in PUSHED or day < dates[-2] or key in sent:
                continue          # only the last two closes: a run that missed a day still tells it, once
            if (day, kind) in undone:
                continue          # back inside the box by the next close: not a break to push (section 60)
            box = max(((s, e) for s, e, _lo, _hi, _run in found["ranges"] if e < day), key=lambda x: x[1], default=None)
            flag = found["flag"] if kind != "FLAG" else None
            if not send_pulse(build_pulse_message((day, kind, level, target, stop), c[dates.index(day)], now,
                                                  box=box, flag=flag)):
                refused.append(key)
                continue
            sent.append(key)
            told.append(key)
        state["pulses"] = sent[-PULSES_KEPT:]
        if refused:
            print(f"::warning title=PULSE::Telegram did not accept {', '.join(refused)}; tried again at the next run")
        else:
            state["pulse_checked"] = today
        print(f"PULSE: candles to {dates[-1]}; " + (f"sent {', '.join(told)}" if told else "no break"))
    except Exception as e:  # noqa: BLE001 -- a pulse must not cost the run
        print(f"PULSE failed: {e}")


def _funds_stand_in(now, state=None):
    """The gold funds' last 10 sessions while the phone's days cannot be read: tablokhani's reading now, else
    the last complete one kept today. Returns (reading, where it came from) or ({}, why there is none)."""
    from analysis import gold_demand
    from collector import tablokhani
    from timeutil import local_date, local_now
    t = tablokhani.collect()
    flows, source = t["flows"], "tablokhani now"
    if len(flows) < gold_demand.MIN_FUNDS:
        kept = (state or {}).get(FUNDS_KEPT) or {}
        at = datetime.fromisoformat(kept["at"]) if kept.get("at") else None
        if at is None or local_date(at) != local_date(now):
            return {}, f"tablokhani {', '.join(t['errors']) or 'gave too few funds'}, and no reading kept today"
        flows = {s: tuple(v) for s, v in kept["flows"].items()}
        source = f"tablokhani's reading of {local_now(at):%H:%M}"
    demand = _tablokhani_demand(flows)
    return (demand, source) if demand else ({}, f"{source} could not be read against the seed")


def _tablokhani_demand(flows):
    """The gold funds' last 10 sessions from tablokhani (collector/tablokhani.py's "flows"), read against the
    seed's history: the stand-in for the 7-day reading while the database, and with it the phone's days,
    is out of reach (owner, 2026-10-17; SP-D section 47). The seed's 19 funds, a reading only when
    gold_demand.MIN_FUNDS of them are there; {} otherwise or on failure."""
    from analysis import gold_demand
    try:
        if len(flows) < gold_demand.MIN_FUNDS:
            return {}
        seed = json.load(open(os.path.join(SEED_DIR, "gold_fund_daily.json"), encoding="utf-8"))
        days = sorted(seed["days"])
        latest = [sum(f[k] for f in flows.values()) * TABLOKHANI_WINDOW for k in range(4)]
        return gold_demand.assess(days, [seed["days"][d][:4] for d in days], window=TABLOKHANI_WINDOW,
                                  latest=latest)
    except Exception as e:
        print(f"GOLD FUNDS (tablokhani) unavailable: {e}")
        return {}


def _paper_run(markets, signal_state, now):
    """The PAPER portfolio's run (SP-D, SP_D_HANDOFF.md sections 9-10): evaluate the four
    accounts, trade where the contract allows, push the brave analyst's trades, and from
    21:00 write the day's report. Never raises: a hypothetical account must not cost the
    run its push, recap or history. With the nightly message on, returns the job that
    draws and sends the day's chart once NOW's figure is known (_night_chart), or None."""
    from analysis import paper
    from analysis.direction import GOLD, load_series
    from alerts.telegram_paper import build_trade_message, send_paper
    from database.repository import (ensure_paper_accounts, latest_direction_snapshot, paper_latest,
                                     paper_rows_on, save_paper_activity)
    from timeutil import local_date, local_now

    session = get_session()
    if session is None:
        return
    night_chart = None
    try:
        accounts = ensure_paper_accounts(session, paper.ACCOUNTS, paper.START_CASH_IRR, paper.VENUE_LABEL, now)
        day = local_date(now)
        quote = paper.venue_quote(markets)
        close = load_series(session, GOLD)[3]
        sig = paper.signals(close) if len(close) >= 260 else None
        final = getattr(signal_state, "final_decision", None)
        panel_row = latest_direction_snapshot(session)
        stance_score = ((panel_row.panel or {}).get("stance") or {}).get("score") if panel_row else None
        quote_json = {"venue": quote.venue, "buy": quote.buy, "sell": quote.sell} if quote else None
        engine = _quant_view(session, accounts, close, day)
        f_star = engine.get("f_star") if engine else None
        view = _room_view(session, accounts[paper.ROOM], engine, now) if paper.ROOM in accounts else None
        fund_day, fund_price = _room_series(session)[2] if paper.ROOM in accounts else (None, None)
        fund_estimated = bool(fund_day and (day - fund_day).days > paper.FUND_STALE_DAYS)

        for name, account in accounts.items():
            last = paper_latest(session, account.id)
            units = float(((last.inputs or {}).get("fund") or {}).get("units") or 0) if last else 0.0
            book = (paper.Book(float(last.cash), last.holding, units) if last
                    else paper.Book(float(account.start_cash), 0))
            traded = len(paper_rows_on(session, account.id, day, "TRADE"))
            prev = paper_latest(session, account.id, kinds=("EVAL", "TRADE"))
            state = (prev.inputs or {}) if prev is not None else {}
            found, out, swing, after = [], None, None, None
            if name == paper.ROOM:
                from analysis.room import ALL_GOLD
                posture = view["posture"] if view else ALL_GOLD
                decision, after = paper.room_trade(book, quote, posture, fund_price, traded)
                why = decision.reason
                if view and view.get("reasons"):
                    why = f"{'; '.join(view['reasons'])} ({decision.reason})"
                elif not view:
                    why = f"no room view: the default, all in gold ({decision.reason})"
            elif name == paper.ANALYST:
                decision = paper.brave(book, quote, state.get("swing"), day, traded, cap=f_star)
                why, swing = decision.reason, decision.swing
                found = paper.conflicts(stance_score, final, swing)
            else:
                share = book.share(quote.sell) if quote else 0.0
                band = paper.BAND
                if name == paper.QUANT:
                    from analysis.quant import cost_band
                    target = share if f_star is None else f_star
                    why = ("no quant view: hold" if f_star is None
                           else f"growth-optimal share {f_star:.0%} (drift {engine['mu'] * 300 * 100:+.0f}%/yr, "
                                f"volatility {(engine['variance'] * 300) ** 0.5 * 100:.0f}%/yr)")
                    band = cost_band(target, (quote.buy - quote.sell) / quote.buy * 100) if quote else 0.0
                elif name == paper.CAUTIOUS:
                    was_out = bool(state.get("out"))
                    target, out, why = (paper.analyst_target(sig, was_out) if sig is not None
                                        else (share, was_out, "not enough tgju history"))
                elif name == paper.HOLD:
                    target, why = 1.0, "buy and hold"
                else:
                    target, why = paper.system_target(final, share)
                decision = paper.decide(book, target, quote, traded, band=band)
            after = after if after is not None else paper.apply(book, decision)
            inputs = {"policy": account.policy, "quote": quote_json, "signals": sig, "final_decision": final,
                      "valuation": getattr(signal_state, "valuation", None), "stance_score": stance_score,
                      "conflicts": found, "out": out, "swing": swing, "plan": decision.plan,
                      "quant": engine}
            if name == paper.ROOM:
                inputs["room"] = view
                inputs["fund"] = {"name": paper.FUND, "units": after.units, "price": fund_price,
                                  "as_of": str(fund_day) if fund_day else None, "estimated": fund_estimated}
            value = after.value(quote.sell, fund_price) if quote else None
            if decision.action in ("BUY", "SELL"):
                save_paper_activity(session, account_id=account.id, at=now, local_date=day, kind="TRADE",
                                    action=decision.action, grams=decision.grams, price=decision.price,
                                    cash=after.cash, holding=after.grams, value=value, reason=why, inputs=inputs,
                                    trade_no=traded + 1)
                print(f"PAPER {name}: {decision.action} {decision.grams} g at {decision.price:,.0f} on {quote.venue} ({why})")
                if account.pushes and name == paper.ROOM:
                    from alerts.telegram_paper import build_room_trade_message
                    base = _quarter_base(session, account, day)
                    send_paper(build_room_trade_message(decision.action, decision.grams, decision.price, quote.venue,
                                                        now, view, after, fund_price, fund_estimated, quote.sell,
                                                        base, book.units))
                elif account.pushes:
                    send_paper(build_trade_message(decision.action, decision.grams, decision.price, quote.venue,
                                                   now, why, after.grams, after.cash, quote.sell, decision.plan))
            elif name in (paper.ROOM, paper.ANALYST, paper.QUANT, paper.CAUTIOUS):
                action = "UNDECIDED" if found else "HOLD"
                reason = why if name in (paper.ROOM, paper.ANALYST) else f"{why}; {decision.reason}"
                save_paper_activity(session, account_id=account.id, at=now, local_date=day, kind="EVAL",
                                    action=action, cash=book.cash, holding=book.grams, value=value,
                                    reason=reason, inputs=inputs)
                print(f"PAPER {name}: {action} ({reason})" + (f" -- {found}" if found else ""))

        if local_now(now).hour >= paper.REPORT_HOUR:
            night_chart = _paper_report(session, accounts, day, quote, sig, now, view=view,
                                        fund=(fund_day, fund_price, fund_estimated))
    except Exception as e:
        session.rollback()
        print(f"PAPER failed: {e}")
    finally:
        session.close()
    return night_chart


def _quant_view(session, accounts, close, day):
    """The quant engine's view this run: its regime model fitted once per Persian quarter
    (the contract changes rules only at a quarter boundary) and filtered on the completed
    candles. The fitted parameters live in the quant account's last row. None on failure."""
    from analysis import paper, quant
    from database.repository import paper_latest
    from timeutil import persian_quarter

    try:
        quarter = persian_quarter(day)[2]
        prev = paper_latest(session, accounts[paper.QUANT].id, kinds=("EVAL", "TRADE"))
        stored = ((prev.inputs or {}).get("quant") or {}) if prev is not None else {}
        fitted = stored.get("fitted") if stored.get("quarter") == quarter else None
        view = quant.assess(close, fitted)
        if view is None:
            return None
        view["quarter"] = quarter
        return view
    except Exception as e:
        print(f"PAPER quant view unavailable: {e}")
        return None


SEED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed")


def _stored_daily(session, source, instrument):
    from database.models import MarketDailyCandle
    rows = (session.query(MarketDailyCandle.trade_date, MarketDailyCandle.close)
            .filter(MarketDailyCandle.source == source, MarketDailyCandle.instrument == instrument)
            .order_by(MarketDailyCandle.trade_date.asc()).all())
    return [(r[0], float(r[1])) for r in rows]


def _room_series(session):
    """(TEDPIX, the cost of money, Afran's last close and its date): src/seed's history, then the
    daily readings production stored (tablokhani; etfbaz's index as a fallback)."""
    from datetime import date as _date
    ted = json.load(open(os.path.join(SEED_DIR, "tedpix.json"), encoding="utf-8"))
    ted = {_date.fromisoformat(k): v for k, v in ted.items()}
    for source, name in (("etfbaz", "ETFBAZ_TEDPIX"), ("tablokhani", "TSE_TEDPIX")):
        for d_, v in _stored_daily(session, source, name):
            if d_ > max(ted):
                ted[d_] = v
            elif source == "tablokhani":
                ted.setdefault(d_, v)
    fi_seed = json.load(open(os.path.join(SEED_DIR, "fixed_income.json"), encoding="utf-8"))
    fi = {_date.fromisoformat(k): v for k, v in fi_seed["level"].items()}
    scale, seed_end = fi_seed["afran_scale"], max(fi)
    afran = _stored_daily(session, "tablokhani", "AFRAN_LAST")
    for d_, v in afran:
        if d_ > seed_end:
            fi[d_] = v * scale
    last_afran = afran[-1] if afran else (seed_end, fi[seed_end] / scale)
    return ted, fi, last_afran


def _room_flow(session):
    """The gold funds' buyer power by day, for the room's money-flow member (SP_D_HANDOFF.md section
    33): src/seed's history, then the days the Iran node sent after it. A fund's latest copy of a day
    is used, and a day counts when room.FLOW_MIN_FUNDS of the seed's funds have it."""
    from datetime import date as _date, datetime as _dt
    from analysis import room
    from database.repository import get_node_rows
    seed = json.load(open(os.path.join(SEED_DIR, "gold_fund_flows.json"), encoding="utf-8"))
    power = {_date.fromisoformat(k): v for k, v in seed["power"].items()}
    seed_end, funds = max(power), set(seed["funds"])
    by_day = {}
    for row in get_node_rows(session, "tsetmc", _dt.combine(seed_end, _dt.min.time())):
        record, day = row.payload or {}, row.detail or ""
        code = str(record.get("insCode") or row.instrument.replace("CLIENTTYPE_", ""))
        if len(day) != 8 or code not in funds:
            continue
        day = _date(int(day[:4]), int(day[4:6]), int(day[6:]))
        if day > seed_end:
            by_day.setdefault(day, {})[code] = record
    for day, records in by_day.items():
        if len(records) < room.FLOW_MIN_FUNDS:
            continue
        bv, bc, sv, sc = (sum(float(r.get(k) or 0) for r in records.values())
                          for k in ("buy_I_Value", "buy_I_Count", "sell_I_Value", "sell_I_Count"))
        if bc and sc and sv:
            power[day] = (bv / bc) / (sv / sc)
    days = sorted(power)
    return days, [power[k] for k in days]


def _room_state(session, account, engine):
    """Everything the room reads, on the completed tgju candles, with its posture replayed from the
    account's first day (analysis/room.py); None without enough history."""
    import numpy as np
    from analysis import room
    from analysis.direction import GOLD, USD, XAU, load_series
    from analysis.quant import growth_path
    from caluclator.chartist import Chartist
    from persistence.candle_cache import candles
    from timeutil import local_date

    rows = candles(session, "tgju", GOLD)              # the copy kept between runs (SP-D section 34)
    if len(rows) < 600:
        return None
    dates = [r.trade_date for r in rows]
    o, h, l, c = (np.array([float(getattr(r, k)) for r in rows]) for k in ("open", "high", "low", "close"))
    flat = (o == h) & (h == l) & (l == c)
    usable = np.array([r.source_quality == "COMPLETE" for r in rows]) & ~flat
    ud, _, _, uc = load_series(session, USD)
    xd, _, _, xc = load_series(session, XAU)
    ted, fi, afran = _room_series(session)
    td, fd = sorted(ted), sorted(fi)
    fitted = (engine or {}).get("fitted")
    f_star, mu = growth_path(c, fitted) if fitted else (np.full(len(c), np.nan), np.zeros(len(c)))
    start_day = local_date(account.started_at)
    start = min(next((i for i, x in enumerate(dates) if x >= start_day), len(dates) - 1), len(dates) - 1)
    chart = Chartist(h, l, c, usable=usable)
    try:
        flow = room.money_flow(dates, *_room_flow(session))
    except Exception as e:
        print(f"PAPER money flow unavailable, the member has no view: {e}")
        flow = None
    leans, stocks = room.member_leans(h, l, c, room.aligned(dates, ud, uc), room.aligned(dates, xd, xc),
                                      room.aligned(dates, fd, [fi[k] for k in fd], max_gap_days=10),
                                      room.aligned(dates, td, [ted[k] for k in td], max_gap_days=10),
                                      f_star, flat, chartist=chart, from_index=max(0, start - 1), flow=flow)
    return {"dates": dates, "close": c, "mu": mu, "chart": chart, "leans": leans, "stocks": stocks,
            "start": start, "start_day": start_day, "path": room.replay(leans, stocks, start, len(c) - 1),
            "fi": fi, "afran": afran}


def _room_view_at(state, i):
    """The room's view on day i of `state`: its posture, the evidence and the words for the messages."""
    from analysis import room
    from analysis.direction import trading_date
    from caluclator.chartist import PHASE_WORDS, describe
    from timeutil import persian_day

    dates, chart, leans = state["dates"], state["chart"], state["leans"]
    today = state["path"][i - state["start"]]
    share, opinion = room.share_for_fixed_income(leans, i)
    days_in = (i - state["start"]) % room.REVIEW_EVERY
    next_review = trading_date(dates[i], room.REVIEW_EVERY - days_in)
    read = chart.read(i)
    label = lambda j: persian_day(dates[j])
    known = chart.known(i)
    phase_line = None
    if read.get("phase") and known:
        pivot = known[-1]
        phase_line = (f"{PHASE_WORDS[read['phase']]}, {'up' if pivot[3] == 'L' else 'down'} from "
                      f"{pivot[2] / 1e7:.2f}M on {label(pivot[1])}")
    band = room.forecast_band(state["close"][:i + 1], state["mu"][:i + 1])
    afran_day, afran_close = state["afran"]
    return {
        "posture": today["posture"], "review": today["review"], "early": today["early"], "inner": today["inner"],
        "share": round(float(share), 3), "members": {m: int(leans[m][i]) for m in room.WEIGHTS},
        "stocks": int(state["stocks"][i]), "for_fixed_income": [m for m, v in opinion.items() if v == -1],
        "for_gold": [m for m, v in opinion.items() if v == 1],
        "reasons": (["the stock index turned up: back to gold early"] if today["early"]
                    else room.reasons(opinion, today["posture"])),
        "next_review": str(next_review), "candle_date": str(dates[i]), "start_day": str(state["start_day"]),
        "phase": read.get("phase"), "phase_line": phase_line, "chart": describe(chart, i, label),
        "band20": [round(x) for x in band] if band else None,
        "fund": {"name": "Afran", "price": afran_close, "as_of": str(afran_day)},
    }


def _room_view(session, account, engine, now):
    """The room's posture and its evidence this run, or None without enough history."""
    try:
        state = _room_state(session, account, engine)
        return _room_view_at(state, len(state["dates"]) - 1) if state else None
    except Exception as e:
        print(f"PAPER room view unavailable: {e}")
        return None


def _quarter_base(session, account, day):
    """(the account's value at the quarter's start, that day): the start cash in its first quarter."""
    from database.repository import paper_value_before
    from timeutil import local_date, persian_quarter
    base_day = max(persian_quarter(day)[0], local_date(account.started_at))
    return paper_value_before(session, account.id, base_day) or float(account.start_cash), base_day


def _paper_report(session, accounts, day, quote, sig, now, view=None, fund=(None, None, False)):
    """The day's REPORT rows and the front office's 21:00 message, once per Tehran day. The value
    is at the venue's sell price (without a fresh quote at this run, the day's last one), and the
    room's fixed income at Afran's last close."""
    from analysis import paper
    from alerts.telegram_paper import build_report_message, build_room_report_message, send_paper_report
    from database.repository import paper_latest, paper_rows_on, save_paper_activity
    from timeutil import persian_day, to_tehran

    front_name = paper.ROOM if paper.ROOM in accounts else paper.ANALYST
    front = accounts[front_name]
    if paper_rows_on(session, front.id, day, "REPORT"):
        return
    venue, sell, note = (quote.venue, quote.sell, "") if quote else (None, None, "")
    if sell is None:
        rows = sorted(paper_rows_on(session, front.id, day, "EVAL") + paper_rows_on(session, front.id, day, "TRADE"),
                      key=lambda r: r.id)
        for row in reversed(rows):
            q = (row.inputs or {}).get("quote")
            if q:
                venue, sell, note = q["venue"], q["sell"], f", last price at {to_tehran(row.at):%H:%M}"
                break
    if sell is None:
        print("PAPER report: no venue price today; skipped")
        return
    fund_day, fund_price, fund_estimated = fund
    lines = {}
    for name, account in accounts.items():
        last = paper_latest(session, account.id)
        holding, cash = (last.holding, float(last.cash)) if last else (0, float(account.start_cash))
        units = float(((last.inputs or {}).get("fund") or {}).get("units") or 0) if last else 0.0
        base, base_day = _quarter_base(session, account, day)
        value = cash + holding * sell + (units * fund_price if units and fund_price else 0.0)
        save_paper_activity(session, account_id=account.id, at=now, local_date=day, kind="REPORT",
                            action=None, price=sell, cash=cash, holding=holding, value=value, reason=None,
                            inputs={"base": base, "base_day": str(base_day), "sell_note": note,
                                    "fund": {"units": units, "price": fund_price, "as_of": str(fund_day) if fund_day else None,
                                             "estimated": fund_estimated} if units else None})
        lines[name] = (holding, cash, base, base_day, units, value)
    trades = [(t.action, t.grams, float(t.price), ((t.inputs or {}).get("quote") or {}).get("venue"),
               f"{to_tehran(t.at):%H:%M}") for t in paper_rows_on(session, front.id, day, "TRADE")]
    holding, cash, base, base_day, units, value = lines[front_name]
    if _nightly_on():
        # the words go in the nightly message (SP_D_HANDOFF.md 104.5, 105.4); the chart stays, as its own photo, and
        # the message draws it: its live mark is the 18K figure NOW prints (129.17)
        print(f"PAPER report stored: {holding} g + {units:,.0f} {paper.FUND} units + {cash:,.0f} cash at {sell:,.0f} ({venue})")
        front_id, name = front.id, front.name
        return lambda price: _night_chart(day, front_id, name, price)
    hold = lines.get(paper.HOLD)
    if front_name == paper.ROOM:
        text = build_room_report_message(day, venue, sell, note, holding, units, fund_price, fund_estimated, value,
                                         base, base_day, (hold[5], hold[2]) if hold else None, trades, view,
                                         demand=_gold_demand(session))
    else:
        prev = paper_latest(session, front.id, kinds=("EVAL", "TRADE"))
        plan = (prev.inputs or {}).get("plan") if prev is not None else None
        engine = lines.get(paper.QUANT)
        text = build_report_message(day, venue, sell, note, (holding, cash, base), hold[:3] if hold else None,
                                    base_day, trades, plan, quant=engine[:3] if engine else None)
    png = _paper_chart(session, front, sell, venue)
    send_paper_report(text, png)
    print(f"PAPER report sent: {holding} g + {units:,.0f} {paper.FUND} units + {cash:,.0f} cash at {sell:,.0f} ({venue}), "
          f"chart {'yes' if png else 'no'}")


def _night_chart(day, account_id, name, price):
    """NIGHT's chart, drawn and sent: `price` is the 18K figure NOW prints, None leaves the live mark out
    (SP_D_HANDOFF.md 129.17). Returns {"png", "accepted"} for the message's record, or None. Never raises."""
    try:
        from types import SimpleNamespace
        from alerts.telegram import _send_photo
        from timeutil import persian_day

        session = get_session()
        if session is None:
            print("PAPER chart: no database session")
            return None
        try:
            png = _paper_chart(session, SimpleNamespace(id=account_id, name=name), price,
                               night={"stored": _stored_levels(session)})
        finally:
            session.close()
        accepted = bool(_send_photo(png, f"18K daily · {persian_day(day)}")) if png else False
        print(f"PAPER chart {'yes' if png else 'no'}, live mark {'yes' if price else 'no'}")
        return {"png": png, "accepted": accepted} if png else None
    except Exception as e:  # noqa: BLE001 -- a picture must not cost the message
        print(f"PAPER chart failed: {type(e).__name__}")
        return None


def _usable(rows, o, h, l, c):
    """Candles whose range can be read: complete, and not a flat bar (tgju's placeholder days)."""
    return [r.source_quality == "COMPLETE" and not (o[j] == h[j] == l[j] == c[j]) for j, r in enumerate(rows)]


def _stored_levels(session):
    """The levels of the panel /Direction answers from, for NIGHT's chart (SP_D_HANDOFF.md 129.17): the nearest
    on each side with the line /Direction prints for it, the rest bare. Read, never built again, so the two cannot
    differ. None when no panel can be read: the chart then keeps its own swing lines, without words."""
    from alerts.telegram_direction import _levels
    from analysis.direction import DirectionPanel
    from database.repository import latest_direction_snapshot
    try:
        row = latest_direction_snapshot(session)
        if row is None:
            return None
        panel = DirectionPanel.from_json(row.panel)
        printed = (_levels(panel) or "").split("\n")
        out = {"levels": []}
        for kind in ("resistance", "support"):
            found = (panel.levels or {}).get(f"{kind}s") or []
            words = next((line for line in printed if line.startswith(f"{kind.title()} level ")), None)
            if words:
                out["levels"].append((found[0]["price"], kind, words))
            out[f"{kind}s"] = [x["price"] for x in found[1 if words else 0:]]
        return out
    except Exception as e:  # noqa: BLE001 -- the chart goes out with its own lines
        print(f"Chart levels unavailable: {str(e).strip().splitlines()[0][:160]}")
        session.rollback()
        return None


def _chart_png(rows, trades, live, title, live_label="now", trades_label=None, night=None):
    """The 21:00 chart from daily candles, oldest first: the last 120, EMA20 and EMA50, the swing
    supports and resistances, the trendlines, a rally's Fibonacci levels, `trades` and the live
    price. NIGHT's chart passes `night` (SP_D_HANDOFF.md 129.17): no Fibonacci; the stored panel's levels
    (_stored_levels, under "stored") in place of its own; the live figure NOW prints, named as NOW names it.
    None with fewer than 260 candles or on failure."""
    try:
        import numpy as np
        import talib
        from alerts.chart import render
        from caluclator.technical import fibonacci, rally_legs, split_levels, swing_levels, trendlines

        if len(rows) < 260:
            return None
        dates = [r.trade_date for r in rows]
        o, h, l, c = (np.array([float(getattr(r, k)) for r in rows]) for k in ("open", "high", "low", "close"))
        usable = _usable(rows, o, h, l, c)
        # without a live price the levels split at the last close: compared with None they raised, and the
        # 21:00 chart went out without its picture (SP-D section 48)
        supports, resistances = split_levels(swing_levels(h, l, upto=len(c) - 1, usable=usable),
                                             live if live else float(c[-1]))
        trend = trendlines(h, l, c, upto=len(c) - 1, usable=usable)
        direction, start = rally_legs(c)
        fib = fibonacci(c[start[-1]], c[start[-1]:].max()) if direction[-1] == "up" else []
        lines = {"supports": [x["price"] for x in supports[:3]],
                 "resistances": [x["price"] for x in resistances[:2]]}
        extra = {}
        if night is not None:
            fib, extra = [], {"live_note": "(market, tgju)"}
            if night.get("stored"):
                lines = {k: night["stored"][k] for k in ("supports", "resistances")}
                extra["levels"] = night["stored"]["levels"]
        return render(dates, o, h, l, c, ema20=talib.EMA(c, 20), ema50=talib.EMA(c, 50), **lines, **extra,
                      trades=trades, live=live, title=title, trend=trend, fib=fib, patterns=_pattern_overlay(dates, h, l, c),
                      live_label=live_label, trades_label=trades_label)
    except Exception as e:
        print(f"Chart unavailable: {e}")
        return None


def _pattern_overlay(dates, h, l, c):
    """The pattern reader's findings for the chart (caluclator/patterns.py, SP-D section 37.4): the last two
    ranges as boxes, the events since the first of them as markers, a live flag's target. {} on failure."""
    try:
        from caluclator import patterns
        from timeutil import persian_day
        r = patterns.read(dates, h, l, c)
        boxes = [(s, e, lo, hi, f"box since {persian_day(s)}" if running else f"box {persian_day(s)}-{persian_day(e)}")
                 for s, e, lo, hi, running in r["ranges"]]
        first = r["ranges"][0][0] if r["ranges"] else dates[-60]
        marks = [(day, level, patterns.name(kind)) for day, kind, level, _t, _s in r["events"]
                 if day >= first and patterns.shown(kind)]           # the caption's rule (section 48)
        targets = [(r["flag"][2], "flag target")] if r["flag"] else []
        return {"boxes": boxes, "marks": marks, "targets": targets}
    except Exception as e:
        print(f"Chart patterns unavailable: {e}")
        return {}


def _paper_chart(session, analyst, live_sell, venue=None, night=None):
    """The analyst's chart for the 21:00 report: tgju's stored candles, the analyst's trades and
    the venue's live sell price, named by the venue (_chart_png); on NIGHT's chart (`night`) `live_sell` is NOW's 18K
    figure instead. None on failure: the report then goes out as text."""
    try:
        from analysis import paper as paper_module
        from analysis.direction import GOLD
        from database.models import PaperActivity
        from persistence.candle_cache import candles
        from timeutil import to_tehran

        rows = candles(session, "tgju", GOLD)          # the copy kept between runs (SP-D section 34)
        if len(rows) < 260:
            return None
        trades = [(to_tehran(t.at).date(), t.action, float(t.price)) for t in
                  session.query(PaperActivity).filter(PaperActivity.account_id == analyst.id,
                                                      PaperActivity.kind == "TRADE").all()]
        whose = "the room's" if analyst.name == paper_module.ROOM else f"{analyst.name}'s"
        extra = {} if night is None else {"night": night}
        return _chart_png(rows, trades, live_sell, f"18K daily · PAPER {analyst.name}",
                          live_label=f"{venue} sell" if venue else "now", trades_label=f"B / S: {whose} trades", **extra)
    except Exception as e:
        print(f"PAPER chart unavailable: {e}")
        return None


# The outage under way began before the spool existed (SP-D sections 34, 35.4): Neon refused from
# 2026-10-13 21:00 Tehran, the spool held from 10-15. Its start is taken from the record, while no run has
# seen Neon answer since. Inert from 11-01; remove then (section 37.15).
NEON_SUSPENDED_AT = datetime(2026, 10, 13, 17, 30)


def _phone_last_seen():
    """When the phone in Iran last read anything, or None when that cannot be read (SP_D_HANDOFF.md section 104)."""
    session = get_session()
    if session is None:
        return None
    try:
        from database.repository import get_latest_node_time
        return get_latest_node_time(session)
    except Exception as e:  # noqa: BLE001
        print(f"Phone heartbeat unavailable: {e}")
        return None
    finally:
        session.close()


def _service_watch(state, now, world, world_from_fallback, usd, raw_markets):
    """See each service in this scheduled run, announce a change once two runs agree, and leave the line
    Telegram's Status shows (analysis/service.py, alerts/telegram_service.py, SP-D section 37.15). Runs
    right after collection, before anything that can end the run. Never raises: a notice must not stop
    the run it describes."""
    try:
        from alerts.telegram_service import build_message, send_service, status_line
        from analysis import service
        from persistence import mirror, spool

        held = spool.held()
        kinds = {}
        for e in held:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        # the outage's start, from what the spool holds; news is dated by its publisher, not by the run
        times = [e["payload"]["snapshot"]["timestamp"] if e["kind"] == "reading" else e["payload"].get("timestamp")
                 for e in held if e["kind"] in ("reading", "observation")]
        first = min((t for t in times if isinstance(t, datetime)), default=None)
        record = state.setdefault("service", {})
        reachable = mirror.reachable()
        if reachable:
            record.setdefault("database", {"ok": True, "since": None, "pending": 0, "pending_since": None})
            record["database"]["last_ok"] = now.isoformat()
        elif now < datetime(2026, 11, 1) and not record.get("database", {}).get("last_ok"):
            first = min(first, NEON_SUSPENDED_AT) if first else NEON_SUSPENDED_AT
        observed = service.observe(world, world_from_fallback, usd, raw_markets, reachable,
                                   mirror.unreachable_reason(), first,
                                   phone_last=_phone_last_seen() if reachable else None, now=now)
        changes = service.update(record, observed, now)
        database = record.get("database", {})
        if not observed["database"]["ok"]:
            database["kept"] = kinds          # all the spool holds while the database is out of reach
        for name, change, rec in changes:
            on_db = name == "database"
            send_service(build_message(name, change, rec, now, kept=database.get("kept") if on_db else None,
                                       left=kinds if on_db else None, mirror_built=mirror.built_at() is not None,
                                       held_for_review=on_db and not _write_back_on(),
                                       held_kinds=(set(WRITE_BACK_KINDS) - _write_back_kinds()) if on_db else (),
                                       config=load_config()))
            print(f"SERVICE: {name} {change}, announced")
            if on_db and change == "back":
                database.pop("kept", None)
        print(f"::notice title=service::{status_line(record, now)}")
        save_state(state)
    except Exception as e:  # noqa: BLE001
        print(f"SERVICE watch failed: {e}")


def _refresh_mirror(now):
    """Bring the record mirror up to date from Neon, after this run's writes (persistence/mirror.py,
    SP_D_HANDOFF.md section 37.12). Nothing when unset or when Neon is out of reach."""
    from persistence import mirror
    if not mirror.enabled() or not mirror.reachable():
        return
    session = get_session()
    if session is None:
        return
    try:
        copied = mirror.refresh(session, now)
        if copied is not None:
            print(f"MIRROR: {copied} rows copied (built {mirror.built_at():%Y-%m-%d %H:%M})")
    finally:
        session.close()


def _database_reachable():
    """True when the database answers a trivial query; the 21:00 fallback asks before it sends."""
    session = get_session()
    if session is None:
        return False
    try:
        from sqlalchemy import text
        session.execute(text("SELECT 1"))
        return True
    except Exception as e:
        print(f"DATABASE unreachable: {str(e).strip().splitlines()[0][:200]}")
        return False
    finally:
        session.close()


def _evening_reading(rows, live):
    """What the 21:00 fallback's caption says about the chart, or None without 260 candles: the
    price (live when there is one, else the last close), the chartist's phase, last swing and
    channel on the completed candles, and the distance from EMA20 and EMA50 now and at the last
    close, the live price taken as a provisional close as Direction does (analysis/direction.py)."""
    import numpy as np
    import talib
    from caluclator.chartist import Chartist

    if len(rows) < 260:
        return None
    o, h, l, c = (np.array([float(getattr(r, k)) for r in rows]) for k in ("open", "high", "low", "close"))
    chart = Chartist(h, l, c, _usable(rows, o, h, l, c))
    i = len(c) - 1
    read = chart.read(i)
    known = chart.known(i)
    series = np.append(c, float(live)) if live else c
    e20, e50 = talib.EMA(series, 20), talib.EMA(series, 50)
    dist = lambda e, k: float((series[k] / e[k] - 1) * 100)
    from caluclator import patterns
    from caluclator.technical import trendlines
    found = patterns.read([r.trade_date for r in rows], h, l, c)
    # the support and resistance trend lines the chart draws (_chart_png), so the caption describes the picture
    # (owner, 2026-10-22: "the representation on the chart needs to be aligned with the printed words")
    drawn = trendlines(h, l, c, upto=len(c) - 1, usable=_usable(rows, o, h, l, c))
    lines_at = {k: (v["at"] if v else None) for k, v in drawn.items() if k in ("support", "resistance")}
    return {"price": float(series[-1]), "live": bool(live), "as_of": rows[-1].trade_date, "patterns": found,
            "phase": read["phase"], "channel": read.get("channel"), "trend_lines": lines_at,
            "swing": (rows[known[-1][1]].trade_date, float(known[-1][2]), known[-1][3]) if known else None,
            "ema20": (dist(e20, -1), dist(e20, -2)), "ema50": (dist(e50, -1), dist(e50, -2))}


def _evening_fallback(markets, now, state):
    """The 21:00 chart when the database cannot be read (SP-D section 35.2). PAPER keeps its
    accounts in the database and sends nothing without it; the chart needs only 18K's daily
    candles, which tgju serves directly. Once per Tehran day, kept in state.json; with the
    database up, PAPER's own report carries the chart and this sends nothing. Never raises."""
    try:
        from analysis import paper
        from analysis.direction import GOLD, live_gold_price
        from timeutil import local_date, local_now

        if local_now(now).hour < paper.REPORT_HOUR:
            return
        day = local_date(now)
        if state is not None and state.get("evening_fallback_date") == day.isoformat():
            return
        if _database_reachable():
            return
        from alerts.gold_funds import block
        import re
        from alerts.telegram_paper import CAPTION_LIMIT, build_evening_message, send_paper, send_paper_report
        from alerts.telegram_service import QUOTA, _first_of_next_month
        from persistence.candle_cache import direct
        from timeutil import to_tehran

        rows = direct(GOLD, day)
        live = live_gold_price(markets)
        png = _chart_png(rows, (), live, "18K daily")
        reading = _evening_reading(rows, live)
        if png is None and reading is None:
            print(f"EVENING: {len(rows)} tgju candles, too few for the chart; nothing sent")
            return
        # the gold funds from tablokhani while the phone's days cannot be read (section 47); the expected
        # return as the SERVICE notice gives it, only when the outage is the free plan's monthly limit
        demand, source = _funds_stand_in(now, state)
        funds = block(demand, title=f"last {TABLOKHANI_WINDOW} sessions (tablokhani)")
        db = ((state or {}).get("service") or {}).get("database") or {}
        quota = QUOTA in (((db.get("last") or {}).get("reason")) or "")
        back_on = to_tehran(_first_of_next_month(now)).date() if quota else None
        text = build_evening_message(day, reading, funds, back_on)
        if png and funds and len(re.sub(r"</?[bi]>", "", text)) > CAPTION_LIMIT:
            # too long for the chart's caption: the chart with its reading, then the funds on their own,
            # rather than the text without the chart
            send_paper_report(build_evening_message(day, reading, None, back_on), png)
            send_paper("\n".join(funds))
        else:
            send_paper_report(text, png)
        if state is not None:
            state["evening_fallback_date"] = day.isoformat()
        print(f"EVENING sent without the database: {len(rows)} tgju candles to {rows[-1].trade_date}, "
              f"chart {'yes' if png else 'no'}, gold funds {('yes, ' + source) if funds else ('no: ' + source)}")
    except Exception as e:
        print(f"EVENING failed: {e}")


def _lens_run(markets, world, usd, now, state, config=None):
    """The nightly LENS (SP_D_HANDOFF.md sections 84-86), once per Tehran day from 21:00, kept in state.json
    with the ceasefire's odds for tomorrow's "(was ...)". `usd` is bonbast's, in Tomans. Reads tgju, Polymarket,
    the channels and the AI model; needs no database. Never raises."""
    try:
        from analysis import paper
        from timeutil import local_date, local_now

        if not ((config or load_config()).get("lens") or {}).get("send", False):
            return
        if local_now(now).hour < paper.REPORT_HOUR:
            return
        day = local_date(now).isoformat()
        kept = (state or {}).get("lens") or {}
        if kept.get("date") == day:
            return
        from analysis.lens import build_view
        from alerts.telegram_lens import build_lens_message, send_lens

        view = build_view(markets, world, usd * 10 if usd else None, now, previous_odds=kept.get("odds"))
        send_lens(build_lens_message(view))
        if state is not None:
            state["lens"] = {"date": day, "odds": view["odds_state"]}
        news = view["news"]
        print(f"LENS sent: odds {len(view['odds'])}, headlines {view['headlines']}, picked "
              f"{'none: not read' if news is None else sum(len(news.get(k) or ()) for k in ('strike', 'deal', 'gold'))}")
    except Exception as e:
        print(f"LENS failed: {e}")


# -- the nightly message (SP_D_HANDOFF.md 104.5, 105.4, 106.3, 109) -------------------------------------------------

FORWARD_LEDGERS = tuple("https://raw.githubusercontent.com/mtnihrbp-hue/gold-premium-monitor/forward-ledger/data/"
                        f"shadow_ledger_{version}.jsonl" for version in ("v3", "v2"))   # version 3's first (RD_DATA_MAP.md 2.3)
CALM_MAX_AGE_DAYS = 5       # an older line is not tonight's risk: the 3-day line then says unknown


def _nightly_on(config=None):
    """Whether the nightly message has replaced the PAPER report's text, the LENS and the evening's fallback."""
    return bool(((config or load_config()).get("nightly") or {}).get("send", False))


def _calm_sigma(now):
    """18K's forecast daily volatility, the forward test's latest line (the branch forward-ledger, read from the
    public repository; PROJECT_OPERATIONS.md section 18): version 3's ledger once it exists, version 2's until then (its
    last line is a closing line, without a forecast, once version 3 has started). None when unread or too old."""
    from datetime import date as _date
    import requests
    from timeutil import local_date
    try:
        for url in FORWARD_LEDGERS:
            try:
                response = requests.get(url, timeout=20)
                response.raise_for_status()
                break
            except Exception:  # noqa: BLE001 -- the other version's ledger
                if url == FORWARD_LEDGERS[-1]:
                    raise
        line = json.loads(response.text.strip().splitlines()[-1])
        if (local_date(now) - _date.fromisoformat(line["date"])).days > CALM_MAX_AGE_DAYS:
            print(f"NIGHTLY: the forward test's last line is {line['date']}, too old")
            return None
        return float(line["calm_daily_vol"])
    except Exception as e:  # noqa: BLE001 -- the line says unknown
        print(f"NIGHTLY: the forward test's line not read: {type(e).__name__}")
        return None


def _nightly_room(session):
    """The room as how much: gold, Afran, the total, the last trade's day. None when it cannot be read."""
    from analysis import paper
    from database.models import PaperAccount
    from database.repository import paper_latest
    account = session.query(PaperAccount).filter(PaperAccount.name == paper.ROOM).first()
    last = paper_latest(session, account.id, kinds=("REPORT", "EVAL", "TRADE")) if account else None
    if last is None or last.value is None:
        return None
    fund = (last.inputs or {}).get("fund") or {}
    afran = float(fund.get("units") or 0) * float(fund.get("price") or 0)
    total, cash = float(last.value), float(last.cash or 0)
    trade = paper_latest(session, account.id, kinds=("TRADE",))
    return {"total": total, "afran": afran, "gold": total - afran - cash, "cash": cash, "grams": last.holding,
            "since": trade.local_date.isoformat() if trade is not None else None}


def _stored_reference(day):
    """NOW's reference (analysis/lens.reference_from): our own last scheduled reading of Tehran day `day`, the one the
    discount's "then" reads too (SP_D_HANDOFF.md 128). None when it cannot be read: NOW then says it is tgju's."""
    from analysis import lens
    from analysis.direction import live_gold_price
    from database.repository import last_scheduled_reading
    from platforms import INDEX_PLATFORM
    session = _read_session()
    if session is None:
        return None
    try:
        return lens.reference_from(last_scheduled_reading(session, day, require=INDEX_PLATFORM), day, live_gold_price,
                                   INDEX_PLATFORM)
    except Exception as e:  # noqa: BLE001 -- NOW falls back to tgju's close, and says so
        print(f"NIGHTLY: the stored reference not read: {str(e).strip().splitlines()[0][:160]}")
        session.rollback()
        return None
    finally:
        session.close()


def _bourse_session(session, day):
    """Whether the funds' bourse traded on Tehran `day`: "traded", "closed" or "unknown", from the phone's own evidence of the
    day (SP_D_HANDOFF.md 130.17; analysis/nightly.session_state). Raises when Neon cannot be read: the caller says unknown."""
    from analysis import nightly
    from database.repository import get_session_evidence
    from timeutil import to_utc

    trades, answered, live = get_session_evidence(session, day, to_utc(datetime.combine(day, datetime.min.time())))
    state = nightly.session_state(trades, answered, live)
    print(f"NIGHTLY: the bourse on {day}: {state} (trades {'-' if trades is None else f'{trades:,.0f}'}, "
          f"{answered} fund{'s' if answered != 1 else ''} answered, {live} live reading{'s' if live != 1 else ''} of the day)")
    return state


def _bourse_sessions(session, today):
    """`_bourse_session` for today and the days before it that `nightly.funds_view` may name as not read (MISSING_DAYS, the
    fund days among them): {day: "traded" | "closed" | "unknown"}. Today's read raising is the caller's unknown; an earlier
    day's that raises is left out, which is unknown too (SP_D_HANDOFF.md 130.21)."""
    from analysis import nightly

    states = {}
    for k in range(nightly.MISSING_DAYS):
        day = today - timedelta(days=k)
        if day.weekday() not in nightly.FUND_DAYS:
            continue
        try:
            states[day] = _bourse_session(session, day)
        except Exception as e:  # noqa: BLE001 -- that day stays unknown
            if k == 0:
                raise
            print(f"NIGHTLY: the bourse's session of {day} not read: {str(e).strip().splitlines()[0][:160]}")
            session.rollback()
    return states


def _nightly_view(markets, world, usd, now, previous_odds=None, pull=False, previous_tether=None):
    """Everything the nightly message prints. `usd` is bonbast's, in Tomans. A part that cannot be read is None and
    the message says unknown: the fail-safe law, and the evening's fallback retired (104.5)."""
    from datetime import date as _date
    from analysis import lens, nightly
    from analysis.bubble_position import signed_gap
    from analysis.direction import live_gold_price
    from database.repository import index_gap_on
    from platforms import INDEX_PLATFORM, index_markets
    from timeutil import local_date

    today = local_date(now)
    reference = _stored_reference(today - timedelta(days=1))
    from analysis.phone_fallback import Phone
    view = lens.build_view(markets, world, usd * 10 if usd else None, now, previous_odds=previous_odds,
                           reference=reference, phone=Phone(get_session), previous_tether=previous_tether)
    market = view["market"]
    fair = calculate_fair_price(world, usd) * 10 if world and usd else None
    gap_now = signed_gap((index_markets(markets).get(INDEX_PLATFORM) or {}).get("price"), fair)
    then, flows, room, bourse = None, None, None, None
    session = _read_session()
    if session is not None:
        try:
            reads = (("the discount's last close", lambda: index_gap_on(session, _date.fromisoformat(market["ref_date"]), INDEX_PLATFORM)
                      if market and not reference else None),         # with a reference, "then" is read from its row
                     ("the funds' days", lambda: _fund_days(session)),
                     ("the room", lambda: _nightly_room(session)),
                     ("the bourse's session", lambda: _bourse_sessions(session, today)))
            found = []
            for label, read in reads:
                try:
                    found.append(read())
                except Exception as e:  # noqa: BLE001 -- that part says unknown
                    print(f"NIGHTLY: {label} not read: {str(e).strip().splitlines()[0][:160]}")
                    session.rollback()
                    found.append(None)
            then, flows, room, bourse = found
        finally:
            session.close()
    if reference:
        then = reference["index_gap"]            # the same row NOW is read against, even when the session was not
    funds = nightly.funds_view(flows, today, (bourse or {}).get(today), bourse) if flows else None
    price = market["price"] if market and market["price"] else live_gold_price(markets)
    three = nightly.three_day_line(price, _calm_sigma(now), funds["chance_zone"] if funds else None,
                                   nightly.recent_closes(view.get("closes18"), today))
    view.update({"discount": {"now": gap_now, "then": then, "index": INDEX_PLATFORM}, "three_day": three, "funds": funds,
                 "funds_line": nightly.funds_line(funds, three), "room": room, "pull": pull})
    return view


def _record_nightly(view, now):
    """Write down what tonight's message committed to, and judge what falls due: on the NOW line, one series at both
    ends (106.3). A row Neon cannot take is held in the spool. Never raises."""
    try:
        from analysis import nightly
        from database.repository import due_nightly_forecasts, nightly_prices, save_nightly_forecast
        from persistence import spool
        from timeutil import local_date

        day = local_date(now)
        rows = nightly.forecast_rows(day, view, now)
        session = get_session()
        if session is None:
            print("NIGHTLY: no database session; the forecasts not recorded")
            return
        try:
            written = sum(bool(save_nightly_forecast(session, **row)) for row in rows)
            price = (view.get("three_day") or {}).get("base")
            due = due_nightly_forecasts(session, day) if price else []
            for row in due:
                nights = nightly_prices(session, row.local_date, day)
                row.outcome = dict(nightly.score(row.forecaster, row.base_price, row.forecast, price, nights),
                                   late_nights=nightly.trading_nights_late(row.due_date, day))
                row.resolved_at = now
            session.commit()
            print(f"NIGHTLY: {written} forecast(s) recorded, {len(due)} resolved")
        except Exception as e:
            session.rollback()
            if spool.unreachable(e):
                held = [row["forecaster"] for row in rows if spool.hold("forecast", row)]
                print(f"NIGHTLY: the database is out of reach; held: {', '.join(held) or 'none'}")
            else:
                print(f"NIGHTLY: the record failed: {e}")
        finally:
            session.close()
    except Exception as e:  # noqa: BLE001 -- the record must not cost the run
        print(f"NIGHTLY: the record failed: {e}")


def _funds_followup(now, state, config=None):
    """The funds' morning follow-up (analysis/funds_followup.py; SP_D_HANDOFF.md 130.12): the first scheduled run of the day
    after a night that lacked a trading day's session, and the runs until 12:00 if it is still not there, send the funds'
    block alone, once. It asks a COUNT first and reads the days only when the session is in. Logged as NIGHT's sends are:
    lengths only. Never raises."""
    try:
        from datetime import date as _date
        from analysis import funds_followup, gold_demand, nightly
        from alerts.telegram_nightly import build_funds_followup, send_nightly
        from database.repository import count_node_fund_days
        from timeutil import to_utc

        if state is None or not _nightly_on(config):
            return
        action, pending = funds_followup.step(state, now)
        if action == "wait":
            return
        day = _date.fromisoformat(pending["day"])
        if action == "give_up":
            print(f"FUNDS follow-up: {day:%A} {day} still not published at 12:00; given up")
            return
        session = get_session()
        if session is None:
            print("FUNDS follow-up: no database session; the next run asks again")
            return
        try:
            have = count_node_fund_days(session, day.strftime("%Y%m%d"), to_utc(datetime.combine(day, datetime.min.time())))
            if have < gold_demand.MIN_FUNDS:
                print(f"FUNDS follow-up: {day} has {have} funds, {gold_demand.MIN_FUNDS} needed; the next run asks again")
                return
            flows = _fund_days(session)
        finally:
            session.close()
        funds = nightly.funds_view(flows, day) if day in flows else None
        if funds is None or funds["today_missing"]:
            print(f"FUNDS follow-up: {day} counted but not readable as a session; the next run asks again")
            return
        text = build_funds_followup(funds, day)
        sent = send_nightly(text)
        if not sent:
            print(f"::warning title=FUNDS::the follow-up of {day} was not accepted by Telegram; the next run sends it")
            return
        funds_followup.mark_sent(state, sent, datetime.utcnow())
        print(f"FUNDS follow-up sent: {day:%A} {day}, {len(text)} characters, message {sent if type(sent) is int else 'accepted'}")
    except Exception as e:  # noqa: BLE001 -- a follow-up must not cost the run
        print(f"FUNDS follow-up failed: {type(e).__name__}: {str(e).strip().splitlines()[0][:160] if str(e).strip() else ''}")


def _keep_night(now, text, sent, chart):
    """What the reader was sent at night, kept in Neon with its chart, refused or not (SP_D_HANDOFF.md 116.3, 117).
    `sent`: send_nightly's answer. Held in the spool when Neon is out of reach. Never raises, and prints lengths
    only: neither the text nor the picture, nor a database error that could quote them."""
    try:
        from database.repository import save_nightly_message
        from persistence import spool
        from timeutil import local_date

        png = (chart or {}).get("png")
        row = {"local_date": local_date(now), "sent_at": datetime.utcnow(), "accepted": bool(sent),
               "telegram_message_id": sent if type(sent) is int else None, "text": text, "chart_png": png,
               "chart_accepted": (chart or {}).get("accepted")}
        size = f"{len(text)} characters, chart {len(png or b'')} bytes"
        session = get_session()
        if session is None:
            print(f"NIGHTLY: no database session; the message not kept ({size})")
            return
        try:
            written = save_nightly_message(session, **row)
            print(f"NIGHTLY: the message {'kept' if written else 'already kept'} ({size})")
        except Exception as e:
            session.rollback()
            if spool.unreachable(e):
                held = spool.hold("message", row)
                print(f"NIGHTLY: the database is out of reach; the message {'held' if held else 'not held'} ({size})")
            else:
                print(f"NIGHTLY: the message not kept: {type(e).__name__}")
        finally:
            session.close()
    except Exception as e:  # noqa: BLE001 -- the record must not cost the run
        print(f"NIGHTLY: the message not kept: {type(e).__name__}")


def _nightly_run(markets, world, usd, now, state, config=None, night_chart=None):
    """The one nightly message, once per Tehran day from 21:00, kept in state.json with the ceasefire's odds for
    tomorrow's "(was ...)", under the LENS's key so the odds carry over. `night_chart` draws and sends the day's
    chart with NOW's 18K figure as its live mark; it is called once whatever happens to the message, without a
    mark when there is no figure. Never raises."""
    drawn, chart = False, None
    try:
        from analysis import paper
        from alerts.telegram_nightly import build_nightly_message, send_nightly
        from timeutil import local_date, local_now

        if not _nightly_on(config) or local_now(now).hour < paper.REPORT_HOUR:
            return
        day = local_date(now).isoformat()
        kept = (state or {}).get("lens") or {}
        if kept.get("date") == day:
            return
        view = _nightly_view(markets, world, usd, now, previous_odds=kept.get("odds"), previous_tether=[kept.get("tether"), kept.get("tether_prev")])
        if night_chart:
            drawn, chart = True, night_chart((view.get("market") or {}).get("price"))
        text = build_nightly_message(view)
        sent = send_nightly(text)
        _keep_night(now, text, sent, chart)
        if not sent:
            # unmarked and unrecorded: the day's next scheduled run, if there is one, sends it
            print(f"::warning title=NIGHTLY::the message of {day} was not accepted by Telegram; the day is not marked sent")
            return
        if state is not None:
            state["lens"] = {"date": day, "odds": view["odds_state"]}
            if view.get("tether_state"):         # tomorrow's Tether change is read against this one (130.21)
                state["lens"]["tether"] = view["tether_state"]
            if kept.get("tether"):               # and the night before's stays one more night, for a pull after 21:00
                state["lens"]["tether_prev"] = kept["tether"]
            from analysis import funds_followup
            if funds_followup.note(state, view.get("funds"), now):
                print(f"FUNDS follow-up: tonight's report lacks {view['funds']['today']:%A}'s session; its figures follow tomorrow morning")
        _record_nightly(view, now)
        print(f"NIGHTLY sent: 3-day line {'yes' if view['three_day'] else 'unknown'}, funds "
              f"{'yes' if view['funds'] else 'unknown'}, room {'yes' if view['room'] else 'unknown'}")
    except Exception as e:  # noqa: BLE001 -- a message must not cost the run
        print(f"NIGHTLY failed: {e}")
    finally:
        if night_chart and not drawn:        # no message this run: the picture still goes, without a live mark
            night_chart(None)


def _collect_read_only(now, state):
    """World gold, the dollar and the platforms, read and validated and stored nowhere, for a pull before night
    (104.5: read-only, as the report wing is). What cannot be read is None and the message says so."""
    world, usd, markets = None, None, {}
    try:
        world = get_world_gold_price()
        if world is not None:
            validate_world_gold(world)
    except Exception as e:  # noqa: BLE001
        print(f"PULL: world gold not read: {e}")
        world = None
    try:
        usd = get_usd_sell_rate()
        validate_usd_rate(usd)
    except Exception as e:  # noqa: BLE001
        print(f"PULL: the dollar not read: {e}")
        usd = None
    try:
        raw = get_market_prices()
        _daric_from_node(raw, now)
        _standby_from_node(raw, now)
        markets = validate_market_prices(raw, history=_recent_platform_history(now), now=now,
                                         holds=dict(state.get("quote_holds") or {}))
    except Exception as e:  # noqa: BLE001
        print(f"PULL: the platforms not read: {e}")
    return world, usd, markets


def _send_nightly_pull(state):
    """/Analyze: the nightly message now, with the time of the pull. Reads only: never recorded, never scored
    (SP_D_HANDOFF.md 104.5). A failure says so rather than leaving the reader without an answer."""
    from alerts.telegram import _send, tagged
    from alerts.telegram_analyze import build_unavailable_message
    from alerts.telegram_nightly import build_nightly_message, send_nightly
    now = datetime.utcnow()
    try:
        world, usd, markets = _collect_read_only(now, state)
        view = _nightly_view(markets, world, usd, now, previous_odds=(state.get("lens") or {}).get("odds"), pull=True,
                              previous_tether=[(state.get("lens") or {}).get("tether"),
                                              (state.get("lens") or {}).get("tether_prev")])
        if not send_nightly(tagged(build_nightly_message(view), "analyze")):
            print("::warning title=PULL::the message was not accepted by Telegram")
            return
        print(f"PULL sent: 3-day line {'yes' if view['three_day'] else 'unknown'}, funds {'yes' if view['funds'] else 'unknown'}")
    except Exception as e:  # noqa: BLE001
        print(f"PULL failed: {e}")
        _send(tagged(build_unavailable_message(), "analyze"))


def _send_direction_report():
    """Answer the Telegram Direction command from the stored panel. Writes nothing. When no stored
    panel can be read -- the database out of reach -- the panel is computed now from tgju's full
    histories and the platforms' prices (_direction_live, SP-D section 35.8)."""
    from alerts.telegram_direction import send_direction
    from analysis.direction import DirectionPanel
    from database.repository import latest_direction_snapshot

    panel, row = None, None
    session = get_session()
    if session is not None:
        try:
            row = latest_direction_snapshot(session)
            panel = DirectionPanel.from_json(row.panel) if row else None
        except Exception as e:
            print(f"DIRECTION: stored panel unavailable: {str(e).strip().splitlines()[0][:160]}")
        finally:
            session.close()
    if panel is None:
        now = datetime.utcnow()
        panel = _direction_live(now)
        print(f"DIRECTION: computed live from tgju ({panel.status})")
        # GOLD DEMAND from the evening's stand-in while the phone's days cannot be read (SP-D section 54)
        from persistence.state import load_state
        from timeutil import local_date
        demand, source = _funds_stand_in(now, load_state())
        if demand:
            demand.update(as_of=local_date(now).isoformat(), label=f"last {TABLOKHANI_WINDOW} sessions, tablokhani")
            panel.demand = demand
        print(f"DIRECTION gold demand: {('yes, ' + source) if demand else ('no: ' + source)}")
    try:
        send_direction(panel)
        print(f"DIRECTION sent. panel={row.id if row else 'live'}")
    except Exception as e:
        print(f"DIRECTION report failed: {e}")


def _direction_live(now):
    """Direction's panel computed now, without the database: tgju's full histories of 18K, the dollar
    and world gold, fetched from tgju (persistence/candle_cache.full_history), and the platforms'
    prices as the live price. Writes nothing. An empty panel (INSUFFICIENT_DATA) on failure."""
    from analysis.direction import GOLD, USD, XAU, DirectionPanel, build_panel, live_gold_price
    from collector.iran import get_market_prices
    from persistence.candle_cache import full_history
    from timeutil import local_date

    try:
        day = local_date(now)
        series = {}
        for name in (GOLD, USD, XAU):
            rows = full_history(name, day)
            series[name] = ([r.trade_date for r in rows], [float(r.high) for r in rows],
                            [float(r.low) for r in rows], [float(r.close) for r in rows])
        markets = get_market_prices()
        return build_panel(series[GOLD], series[USD], live_price=live_gold_price(markets), live_at=now,
                           markets=markets, now=now, xau=series[XAU])
    except Exception as e:
        print(f"DIRECTION live unavailable: {e}")
        return DirectionPanel()


PUSH_LOG_KEPT = 30      # the would-be pushes kept in state.json


def _evaluate_deep_discount_push(markets, fair, state):
    """Fire the deep-discount push if the level is reached and the trigger is armed.

    Scheduled runs only. The push exists because the deep zone typically closes
    inside five hours, which is shorter than the interval between a reader
    remembering to look.
    """
    from analysis.analyze_report import resolve_deep_zone
    from analysis.push_trigger import (
        resolve_push_thresholds, evaluate_push, gap_without_index, corroborate)
    from alerts.telegram_analyze import send_push
    from caluclator.gold import find_lowest_market_price

    session = _history_session(get_session)
    if session is None:
        return
    try:
        from platforms import index_markets
        # the index alone, as UPDATE and ANALYZE read the discount (platforms.py)
        prices = [
            float(info["price"]) for info in index_markets(markets).values()
            if info.get("status") == "OK" and info.get("price") is not None
        ]
        gap = signed_gap(cheap_basis_price(prices), fair)
        thresholds = resolve_push_thresholds(session)
        # None, not False: an absent key means the state was never written or the
        # cache was lost, and the gate treats unknown as armed.
        armed = state.get("deep_discount_armed") if state else None
        without = gap_without_index(markets, fair)
        # One platform cannot carry the push (SP_C_HANDOFF.md section 44; SP_D_HANDOFF.md 111, F3).
        decision = corroborate(evaluate_push(gap, thresholds, armed), without, thresholds, armed)
        print(f"PUSH: gap={gap if gap is None else round(gap, 2)} "
              f"without_index={without if without is None else round(without, 2)} "
              f"fire_at={thresholds.fire_at} rearm_at={thresholds.rearm_at} "
              f"armed={armed} -> {decision.reason}")

        if state is not None:
            state["deep_discount_armed"] = decision.armed_after

        if not decision.should_fire:
            return
        if state is not None:
            log = state.setdefault("push_log", [])
            log.append({"at": datetime.utcnow().isoformat(), "gap": gap, "without_index": without,
                        "fire_at": thresholds.fire_at})
            del log[:-PUSH_LOG_KEPT]
        if not (load_config().get("push") or {}).get("deep_discount", False):
            print(f"PUSH parked: would have fired at gap={round(gap, 2)} (SP_D_HANDOFF.md 104.5, 106)")
            return

        lowest = find_lowest_market_price(gram_markets(markets))
        low_name = None
        if lowest is not None:
            for name, info in gram_markets(markets).items():
                if info.get("status") == "OK" and info.get("price") == lowest:
                    low_name = name
                    break
        send_push(
            decision,
            resolve_deep_zone(session, current_gap=gap),
            lowest=lowest,
            low_name=low_name,
            basis_count=min(3, len(prices)),
            platform_count=len(prices),
        )
        print("PUSH sent: deep discount")
    except Exception as e:
        print(f"PUSH evaluation failed: {e}")
    finally:
        session.close()


def _basis_change(markets, fair, baselines):
    """Change in the trimmed gap against the last scheduled reading, in points.

    Both sides are rebuilt from platform prices. The baseline's stored premium is
    minimum-based, so subtracting it from a trimmed reading would report a change
    that is partly a change of definition.
    """
    run = baselines.run if baselines else None
    if run is None or not run.platform_prices or not run.fair_price or not fair:
        return None
    from platforms import index_markets, is_index
    prices = [
        float(info["price"]) for info in index_markets(markets).values()
        if info.get("status") == "OK" and info.get("price") is not None
    ]
    now_gap = signed_gap(cheap_basis_price(prices), fair)
    run_gap = signed_gap(cheap_basis_price(p for name, p in run.platform_prices.items() if is_index(name)), run.fair_price)
    if now_gap is None or run_gap is None:
        return None
    return abs(now_gap) - abs(run_gap)


def _dollar_is_yesterdays(now, usd):
    """UPDATE's question before 13:00 (SP_D_HANDOFF.md 129.8 #7). Non-blocking: unread, the line is not printed."""
    from analysis.morning_dollar import not_yet_updated
    session = _read_session()
    if session is None:
        return False
    try:
        return not_yet_updated(session, now, usd)
    except Exception as e:  # noqa: BLE001 -- the message goes without the line
        print(f"UPDATE: yesterday's dollar not read: {str(e).strip().splitlines()[0][:160]}")
        return False
    finally:
        session.close()


def _resolve_presentation_context(premium, run_premium=None, markets=None, fair=None,
                                  run_basis_gap=None, run_elapsed_hours=None):
    """Relative valuation, bubble trend and move size for the UPDATE message.

    These are reads against persisted observations, not an Analyze pipeline run, so
    they stay inside the Live Wing boundary. Non-blocking: a failure here degrades
    the message rather than preventing it.
    """
    session = _read_session()
    if session is None:
        # without the record: no ranks, but the discount stays on the three cheapest (SP-D section 54)
        return None, None, None, resolve_relative_valuation(None, markets=markets, fair_price=fair)
    try:
        # Percentage points of gap movement, which is what the magnitude resolver
        # ranks. A percent change of the premium would invert the sign, since the
        # premium is itself a percentage and negative throughout this market.
        change = (
            abs(premium) - abs(run_premium)
            if premium is not None and run_premium is not None
            else None
        )
        # The valuation is measured on the trimmed basis, so its own change has to
        # be measured on that basis too rather than on the minimum-based premium.
        # The move size is ranked against intervals of comparable length, so the
        # resolver has to know how much time this change actually covers. The RUN
        # baseline is the last scheduled reading, which on a user request is
        # anywhere from a few minutes to an hour old.
        valuation = resolve_relative_valuation(
            session, markets=markets, fair_price=fair, change_pp=run_basis_gap,
            change_hours=run_elapsed_hours,
        )
        return (
            resolve_bubble_position(session, current_bubble=premium),
            resolve_bubble_trend(session, current_bubble=premium),
            resolve_change_magnitude(session, change_pp=change),
            valuation,
        )
    except Exception as e:
        print(f" Presentation context unavailable: {e}")
        return None, None, None, None
    finally:
        session.close()


# The platforms whose two published sides are stored as BUY and SELL observations (SP_D_HANDOFF.md section
# 37.7): what a buyer pays and what a seller is paid. Ayyareh also has both (its price and its two fees) but
# stays one SINGLE row: the representative-price chain (Milli, Ayyareh, WallGold) reads each source's latest
# observation without a side, and two rows would move it from the published price to one side.
TWO_SIDED_OBSERVED = ("Goldika", "Daric", "Taline")


def _save_price_observations(markets, world, usd, now, stale_threshold, collection_run_id,
                             collection_mode="unknown", world_observed_at=None,
                             world_from_fallback=False):
    for name, info in markets.items():
        if info.get("status") != "OK":
            continue
        try:
            freshness = evaluate_freshness(now, now, stale_threshold)
            source = name.lower()
            if name in TWO_SIDED_OBSERVED and "buy" in info and "sell" in info:
                for side in ("buy", "sell"):
                    save_price_observation(instrument="REP_IRAN_GOLD", source=source, timestamp=now, price=info[side], freshness=freshness, collection_run_id=collection_run_id, quote_side=side.upper(), collection_mode=collection_mode)
            elif info.get("price") is not None:
                save_price_observation(instrument="REP_IRAN_GOLD", source=source, timestamp=now, price=info["price"], freshness=freshness, collection_run_id=collection_run_id, quote_side="SINGLE", collection_mode=collection_mode)
        except Exception as e:
            print(f" Price observation {name} failed: {e}")

    # World gold is the one input that can be served from cache, and both of its
    # provenance channels used to be inert: `source` was the literal "kitco_fallback"
    # whether the value was live or cached, and freshness was
    # evaluate_freshness(now, now, ...), which is FRESH by construction -- 3,316 of
    # 3,316 stored rows read FRESH. The reader got a warning in the message; nothing
    # downstream could tell the difference, and no stored row could be audited after
    # the fact. That is the fail-safe law satisfied for a human and not for the system.
    #
    # Platform observations keep (now, now) deliberately. They are fetched live at
    # `now`, and a platform does not disclose the age of its own quote, so anything
    # other than FRESH there would be invented precision.
    world_source = "kitco_cached" if world_from_fallback else "kitco"
    world_freshness = evaluate_freshness(world_observed_at or now, now, stale_threshold)
    for instrument, source, price, fresh in (
        ("XAUUSD", world_source, world, world_freshness),
        ("USD/IRR", "bonbast", usd, evaluate_freshness(now, now, stale_threshold)),
    ):
        if price is None:
            continue
        try:
            save_price_observation(instrument=instrument, source=source, timestamp=now, price=price, freshness=fresh, collection_run_id=collection_run_id, quote_side="SINGLE", collection_mode=collection_mode)
        except Exception as e:
            print(f" Price observation {instrument} failed: {e}")


def main():
    config = load_config()
    thresholds = config["thresholds"]
    email_cfg = config["email"]
    state = load_state()
    history = state["history"]
    last_alert = state["last_alert"]
    is_scheduled = os.environ.get("SCHEDULED_RUN", "false").lower() == "true"
    report_only = os.environ.get("REPORT_ONLY", "false").lower() == "true"
    direction_only = os.environ.get("DIRECTION_ONLY", "false").lower() == "true"
    print(f"MODE: {'DIRECTION' if direction_only else 'REPORT' if report_only else ('ANALYZE' if is_scheduled else 'UPDATE')}")

    if direction_only:
        # Read-only like the report: the panel was computed by a scheduled run.
        _send_direction_report()
        return
    if report_only:
        # The Live Wing boundary: a reader's pull must not create a snapshot or produce an outcome. The nightly
        # message reads prices now and stores nothing (SP_D_HANDOFF.md 104.5); the old report reads only the record.
        if _nightly_on(config):
            _send_nightly_pull(state)
        else:
            _send_analyze_report()
        return
    collection_run_id = _generate_collection_run_id()
    if is_scheduled:
        _flush_spool(config)    # before this run's time is taken: a write-back can last minutes
    now = datetime.utcnow()
    stale_threshold = config.get("freshness", {}).get("stale_threshold_minutes", 15)

    previous_markets = {}
    if history:
        previous_markets = {k: float(v) for k, v in history[-1].get("markets", {}).items() if v is not None}

    if not is_scheduled:
        try:
            send_telegram_processing()
        except Exception as e:
            print(f"ERROR: Telegram processing heartbeat failed: {e}")

    print("\nCOLLECT")
    print("-" * 40)
    world = get_world_gold_price()
    if world is not None:
        try:
            validate_world_gold(world)
        except Exception as e:
            print(f" World Gold validation failed: {e}")
            world = None
    world_from_fallback = False
    world_observed_at = now
    if world is None:
        # Not `a or b`: both fallbacks return a (price, observed_at) pair, and a
        # (None, None) tuple is truthy.
        world, world_observed_at = _fallback_world_from_history(history)
        if world is None:
            world, world_observed_at = _fallback_world_from_db(max_age_hours=6)
        world_from_fallback = world is not None
        if world_from_fallback:
            age = (now - world_observed_at).total_seconds() / 3600 if world_observed_at else None
            suffix = f", {age:.1f}h old" if age is not None else ""
            print(f" World Gold: using cached fallback value (degraded provenance){suffix}")

    try:
        usd = get_usd_sell_rate()
        validate_usd_rate(usd)
    except Exception as e:
        print(f" USD Rate FAILED: {e}")
        usd = None

    raw_markets = get_market_prices()
    _daric_from_node(raw_markets, now)
    _standby_from_node(raw_markets, now)
    for name, info in raw_markets.items():
        status = info.get("status", "UNKNOWN")
        print(f" {name:<15} {status.replace('ERROR: ', '') if status.startswith('ERROR: ') else status}")
    if is_scheduled:
        _service_watch(state, now, world, world_from_fallback, usd, raw_markets)
    try:
        markets = validate_market_prices(raw_markets, history=_recent_platform_history(now), now=now,
                                         holds=state.setdefault("quote_holds", {}))
    except Exception as e:
        print(f"\nERROR: Market data invalid: {e}. Skipping.")
        return

    collection_mode = "scheduled" if is_scheduled else "user"
    _save_price_observations(markets, world, usd, now, stale_threshold, collection_run_id, collection_mode,
                             world_observed_at=world_observed_at, world_from_fallback=world_from_fallback)

    if world is None:
        send_telegram_unavailable(usd=usd, markets=markets, reason="World gold price unavailable. All APIs failed and no recent cached data.",
                                  tag=None if is_scheduled else "update")
        return
    if usd is None:
        # Without the dollar there is no fair value. calculate_fair_price(world, None) raised here and
        # ended the run before anything was stored (SP-D section 37.15); the SERVICE notice tells the
        # reader, so a scheduled run says nothing more.
        print("\nERROR: Dollar rate unavailable. Skipping.")
        if not is_scheduled:
            send_telegram_unavailable(usd=usd, markets=markets, reason="Dollar rate unavailable.", tag="update")
        return

    # calculate_fair_price inherits its unit from usd_irr, which bonbast reports in
    # Tomans. The x10 converts to Rials, the unit every persisted price uses. This
    # conversion belongs in the collector per CLAUDE.md, not here; it is left in place
    # because relocating it changes where a stored-value semantic is applied.
    fair = calculate_fair_price(world, usd) * 10
    try:
        validate_fair_price(fair)
    except Exception as e:
        print(f"\nERROR: Fair price invalid: {e}. Skipping.")
        return

    # Lowest, spread and premium are the gram platforms'; the galleries are shown apart (SP_D_HANDOFF.md 65, 125.4 #4).
    lowest = find_lowest_market_price(gram_markets(markets))
    # With no gram platform there is no premium: no signal, and nothing of the reading is stored (its quotes already
    # are, as price observations). The scheduled run's other work needs none and still runs.
    premium = premium_percent(fair, lowest) if lowest is not None else None
    if premium is None:
        print("\nNo gram platform answered: no premium, no signal, no snapshot.")
    trends = get_trend_summary(history)
    spread, high_name, low_name = get_market_spread(gram_markets(markets))
    signal_state = signal = momentum = input_directions = baselines = snapshot_id = None
    if premium is not None:
        previous_premium = history[-1].get("premium") if history else premium
        if previous_premium is None:
            previous_premium = premium

        # The valuation leg is ranked against the reading's own settled window rather
        # than compared with a fixed line. Resolved here because it needs a session, and
        # a calculator must not open one. A failure returns UNKNOWN, which makes the
        # conflict matrix abstain -- never a guess, and never the old constant.
        decision_valuation = _resolve_decision_valuation(premium, thresholds)

        # Checked before a BUY/SELL candidate may become final: a second platform confirms
        # a discount, the dollar is today's, and world gold is live. Resolved here for the
        # same reason as the valuation leg -- it needs a session.
        confirmation = _resolve_signal_confirmation(markets, fair, usd, world_from_fallback, thresholds)

        signal_state = build_signal_state(premium=premium, fair_price=fair, lowest_price=lowest, markets=markets, previous_premium=previous_premium, thresholds=thresholds, last_alert=last_alert, snapshot_id=0, last_alert_at=_last_alert_time(state), valuation=decision_valuation.state, confirmation=confirmation)
        print(f"Valuation: {decision_valuation.state} "
              f"(rank {decision_valuation.percentile}, n={decision_valuation.sample_size}, "
              f"status={decision_valuation.status})")
        print(f"Confirmation: second={confirmation.second_platform} "
              f"rank={confirmation.second_percentile} confirms={confirmation.second_confirms} "
              f"dollar_live={confirmation.dollar_live} world_live={confirmation.world_live} "
              f"status={confirmation.status}")
        if signal_state.held_reason:
            print(f"HELD: {signal_state.candidate_decision} -- {signal_state.held_reason}")
        signal = None
        if signal_state.final_decision in ("BUY", "SELL"):
            signal = {"signal": signal_state.final_decision, "new_alert_type": signal_state.final_decision, "reason": signal_state.reason or f"Final decision: {signal_state.final_decision}."}

        momentum = None
        input_directions = None
        try:
            session = _read_session()
            if session:
                momentum = build_momentum_context(premium, session)
                if is_scheduled:
                    input_directions = get_input_directions(world, usd, session)
                session.close()
        except Exception as e:
            print(f"Momentum/Directions build failed: {e}")

        baselines = None
        # A scheduled BUY needs the RUN baseline too, for its message's move line. Resolved
        # here, before this reading is saved, so the baseline is the previous scheduled
        # reading rather than this one.
        if not is_scheduled or signal_state.final_decision == "BUY":
            try:
                baselines = resolve_update_baselines(current_platform_avg=signal_state.platform_average, current_premium=premium)
                print(f"UPDATE baselines: RUN={'OK' if baselines.run else 'N/A'} DAY={'OK' if baselines.day else 'N/A'}")
            except Exception as e:
                print(f"UPDATE baseline resolution failed: {e}")

        print("\nCALCULATE")
        print("-" * 40)
        for name in sorted(markets.keys()):
            print(f" {name:<15} {markets[name]['price']:>15,.0f}")
        print(" " + "-" * 32)
        print(f" Fair Price: {fair:,.0f}")
        print(f" Lowest: {lowest:,.0f}")
        print(f" Premium: {premium:.2f}%")
        if spread is not None:
            print(f" Spread: {spread:,.0f} ({high_name} vs {low_name})")

        history.append({"timestamp": now.isoformat(), "world_gold": world, "usd": usd, "fair_price": fair, "lowest_market": lowest, "premium": premium, "markets": {k: v["price"] for k, v in markets.items() if v["status"] == "OK"}})
        state["history"] = history[-thresholds.get("history_limit", 30):]
        if signal:
            state["last_alert"] = signal["new_alert_type"]
            state["alert_history"].append({"timestamp": now.isoformat(), "signal": signal["signal"], "premium": premium, "reason": signal["reason"]})
        save_state(state)

        snapshot_id = None
        try:
            platform_prices = [{"platform_name": name, "price_irr": info["price"], "change_irr": None} for name, info in markets.items() if info.get("status") == "OK"]
            snapshot_id = save_market_snapshot(timestamp=now, fair_price=fair, premium_percent=premium, world_gold_usd=world, usd_irr=usd, signal=signal_state.final_decision, confidence=None, platform_prices=platform_prices, collection_mode=collection_mode)
            print("\nDB: Snapshot saved")
        except Exception as e:
            from persistence.spool import unreachable
            if unreachable(e) and _hold_reading(now, fair, premium, world, usd, signal_state, platform_prices, collection_mode):
                print(f"\nDB unreachable: the reading is held for later ({str(e).strip().splitlines()[0][:120]})")
            else:
                print(f"\nDB ERROR (snapshot): {e}")

        if snapshot_id is not None:
            try:
                signal_state = replace(signal_state, snapshot_id=snapshot_id)
                save_market_state(signal_state, valuation_context=_build_valuation_context(
                    premium, markets=markets, fair=fair, thresholds=thresholds))
                print("DB: Market state saved")
            except Exception as e:
                print(f"DB ERROR (market state): {e}")

    if is_scheduled:
        try:
            news_result = run_news_ingestion(config)
            if news_result.get("status") == "OK":
                print(f"NEWS: {news_result.get('total_new', 0)} new events")
        except Exception as e:
            print(f"News ingestion failed: {e}")
        _collect_tgju_candles()
        _collect_room_inputs(now)
        _keep_funds_reading(state, now)
        _chart_pulse(now, state)
        _funds_followup(now, state, config)
        _direction_precompute(markets, signal_state, now)
        night_chart = _paper_run(markets, signal_state, now)
        if _nightly_on(config):
            _nightly_run(markets, world, usd, now, state, config, night_chart)
        else:
            _evening_fallback(markets, now, state)
            _lens_run(markets, world, usd, now, state, config)
        if snapshot_id is not None:
            try:
                analysis_snapshot_id = build_analysis_snapshot(config=config)
                if analysis_snapshot_id:
                    print(f"DB: Analysis snapshot {analysis_snapshot_id} created")
            except Exception as e:
                print(f"DB ERROR (analysis snapshot): {e}")
        if premium is not None:
            _evaluate_deep_discount_push(markets, fair, state)
        # state is saved above, before the analysis snapshot is built, so the armed
        # flag the push just set would be discarded without this. Left unsaved it
        # would read as unknown on every run, the gate would fail open every time,
        # and the push would fire on every reading above the level -- which is the
        # flicker the re-arm band exists to prevent.
        save_state(state)
        _refresh_mirror(now)

    if premium is None:
        return      # no reading to alert on or to show: /Update stays unanswered, as when no platform answers
    should_send_alert = bool(signal and signal["signal"] in ("BUY", "SELL") and email_cfg.get("send_alerts", False))
    if signal and signal["signal"] in ("BUY", "SELL") and not should_send_alert:
        # parked by the owner on 2026-10-18 (config email.send_alerts): computed and stored, not sent
        print(f"SIGNAL {signal['signal']} parked, not sent (premium {premium:.2f}%): {signal['reason']}")
    if should_send_alert and signal["signal"] == "BUY":
        _send_buy_signal(markets, fair, premium, signal_state, confirmation, baselines, thresholds)
    elif should_send_alert:
        try:
            send_telegram_alert(signal, world, usd, fair, lowest, premium, markets, trends=trends, momentum=momentum, previous_markets=previous_markets, signal_state=signal_state)
        except Exception as e:
            print(f"ERROR: Telegram alert failed: {e}")

    if is_scheduled:
        # The recap is a daily summary, not a per-run notification. Once the Analyze
        # wing runs on a real cadence there are dozens of scheduled runs a day, and
        # sending it from each one would bury the user in duplicates.
        today_key = now.date().isoformat()
        recap_already_sent = state.get("last_recap_date") == today_key
        if email_cfg.get("send_daily_recap", True) and not recap_already_sent:
            recap_delivered = False
            try:
                send_telegram_recap(world, usd, fair, lowest, premium, markets, trends=trends, momentum=momentum, previous_markets=previous_markets, input_directions=input_directions, signal_state=signal_state)
                recap_delivered = True
            except Exception as e:
                print(f"ERROR: Telegram daily recap failed: {e}")
            # Only mark the day done once something actually reached the user. If every
            # channel failed the next run retries, which costs nothing and self-heals,
            # whereas marking it sent would silently drop that day's recap.
            if recap_delivered:
                state["last_recap_date"] = today_key
                save_state(state)
        elif recap_already_sent:
            print("Daily recap already sent today — skipping.")
    else:
        try:
            # Resolve highest price for UPDATE v1 MARKET section
            highest_price = markets[high_name]["price"] if high_name in markets else None
            run_premium = baselines.run.premium_percent if baselines and baselines.run else None
            run_basis_gap = _basis_change(markets, fair, baselines)
            run_elapsed_hours = None
            if baselines and baselines.run and baselines.run.timestamp:
                run_elapsed_hours = (
                    datetime.utcnow() - baselines.run.timestamp
                ).total_seconds() / 3600.0
            position, trend, magnitude, valuation = _resolve_presentation_context(
                premium, run_premium, markets=markets, fair=fair,
                run_basis_gap=run_basis_gap, run_elapsed_hours=run_elapsed_hours,
            )
            send_update_v1(
                world=world,
                usd=usd,
                fair=fair,
                platform_avg=signal_state.platform_average,
                lowest=lowest,
                highest=highest_price,
                spread=spread,
                premium=premium,
                markets=markets,
                signal_state=signal_state,
                baselines=baselines,
                momentum=momentum,
                world_from_fallback=world_from_fallback,
                position=position,
                trend=trend,
                magnitude=magnitude,
                dollar_old=_dollar_is_yesterdays(now, usd),
                valuation=valuation,
            )
            print("UPDATE v1 sent.")
        except Exception as e:
            print(f"UPDATE v1 failed: {e}")
            try:
                send_telegram_manual(world, usd, fair, lowest, premium, markets, trends=trends, momentum=momentum, previous_markets=previous_markets, input_directions=input_directions, signal_state=signal_state)
                print("Fallback manual update sent.")
            except Exception as e2:
                print(f"Fallback manual update failed: {e2}")


if __name__ == "__main__":
    main()
