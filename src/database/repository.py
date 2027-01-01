"""Database repository for market snapshot operations.

All database writes are wrapped in transactions.
Read operations return None / [] when the database is unavailable.
"""

from datetime import datetime, timedelta, timezone
from typing import Set

from sqlalchemy import func
from sqlalchemy.orm import Session

from database.connection import get_session
from database.models import (
    MarketSnapshot,
    PlatformPrice,
    MarketHypothesis,
    MarketState,
    IranNodeReading,
)
from tolerances import UNCHANGED_DEADBAND_PP


def save_market_snapshot(
    timestamp,
    fair_price,
    premium_percent,
    world_gold_usd=None,
    usd_irr=None,
    signal=None,
    confidence=None,
    platform_prices=None,
    collection_mode="unknown",
):
    """Save a market snapshot and associated platform prices.

    collection_mode records whether the reading came from a scheduled run or a
    user-triggered update. Irregular user-triggered calls must not be treated as the
    canonical technical time series, and without this the two are indistinguishable.
    """
    session = get_session()
    if session is None:
        raise RuntimeError("Database not configured (DATABASE_URL missing)")

    try:
        snapshot = MarketSnapshot(
            collection_mode=collection_mode,
            timestamp=timestamp,
            fair_price=fair_price,
            premium_percent=premium_percent,
            world_gold_usd=world_gold_usd,
            usd_irr=usd_irr,
            signal=signal,
            confidence=confidence,
        )
        session.add(snapshot)
        session.flush()

        if platform_prices:
            for pp in platform_prices:
                session.add(
                    PlatformPrice(
                        snapshot_id=snapshot.id,
                        platform_name=pp["platform_name"],
                        price_irr=pp["price_irr"],
                        change_irr=pp.get("change_irr"),
                        timestamp=timestamp,
                    )
                )

        session.commit()
        return snapshot.id
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_latest_market_snapshot():
    """Return the most recent market snapshot, or None if unavailable."""
    session = get_session()
    if session is None:
        return None
    try:
        return (
            session.query(MarketSnapshot)
            .order_by(MarketSnapshot.timestamp.desc())
            .first()
        )
    finally:
        session.close()


def get_snapshots(days=30):
    """Return market snapshots from the last N days."""
    session = get_session()
    if session is None:
        return []
    try:
        since = datetime.utcnow() - timedelta(days=days)
        return (
            session.query(MarketSnapshot)
            .filter(MarketSnapshot.timestamp >= since)
            .order_by(MarketSnapshot.timestamp.desc())
            .all()
        )
    finally:
        session.close()


# --- Daily Premium Stats (Task C) ---

def get_daily_premium_stats(target_date, session):
    """Return premium statistics for a given calendar day."""
    results = (
        session.query(MarketSnapshot)
        .filter(func.date(MarketSnapshot.timestamp) == target_date)
        .order_by(MarketSnapshot.timestamp.asc())
        .all()
    )
    if not results:
        return None
    premiums = [float(r.premium_percent) for r in results]
    return {
        "avg": round(sum(premiums) / len(premiums), 4),
        "min": round(min(premiums), 4),
        "max": round(max(premiums), 4),
        "count": len(premiums),
        "open": round(premiums[0], 4),
        "close": round(premiums[-1], 4),
    }


def get_premium_momentum_context(current_premium, session):
    """Return full momentum context comparing current premium to daily averages."""
    today = datetime.utcnow().date()
    yesterday = today - timedelta(days=1)
    today_stats = get_daily_premium_stats(today, session)
    yesterday_stats = get_daily_premium_stats(yesterday, session)

    context = {
        "premium_vs_today": None,
        "premium_vs_yesterday": None,
        "candlestick": None,
        "verbal_direction": "Neutral",
    }

    if today_stats:
        diff = round(current_premium - today_stats["avg"], 4)
        label, emoji = _label_premium_diff(diff)
        context["premium_vs_today"] = {
            "avg": today_stats["avg"],
            "diff": diff,
            "min": today_stats["min"],
            "max": today_stats["max"],
            "count": today_stats["count"],
            "label": label,
            "emoji": emoji,
        }
        context["candlestick"] = {
            "open": today_stats["open"],
            "high": today_stats["max"],
            "low": today_stats["min"],
            "close": today_stats["close"],
            "avg": today_stats["avg"],
        }

    if yesterday_stats:
        diff = round(current_premium - yesterday_stats["avg"], 4)
        label, _ = _label_premium_diff(diff)
        context["premium_vs_yesterday"] = {
            "avg": yesterday_stats["avg"],
            "diff": diff,
            "date": yesterday.strftime("%b %d"),
            "label": label,
        }

    if today_stats:
        diff = current_premium - today_stats["avg"]
    elif yesterday_stats:
        diff = current_premium - yesterday_stats["avg"]
    else:
        diff = 0.0

    context["verbal_direction"] = _verbal_direction(current_premium, diff)
    return context


def _label_premium_diff(diff):
    """Return (label, emoji) for a premium difference."""
    if diff < -UNCHANGED_DEADBAND_PP:
        return "Discount Deepening", "▼"
    elif diff > UNCHANGED_DEADBAND_PP:
        return "Premium Expanding", "▲"
    else:
        return "Stable", "→"


def _verbal_direction(premium, diff):
    """Return verbal momentum direction."""
    if abs(diff) < UNCHANGED_DEADBAND_PP:
        return "Neutral"
    if diff < 0:
        return "Toward Buy"
    return "Toward Sell"


# --- Input Directions (Refinement R1) ---

def get_recent_platform_prices(session, since):
    """Every stored platform price since `since` (naive UTC), oldest first.

    Returns (snapshot_id, timestamp, platform_name, price) tuples. Read by the
    stale-quote check in `validation.data`, which needs each platform's recent prices
    and its usual position against the other platforms (SP_C_HANDOFF.md section 39).
    """
    rows = (
        session.query(
            PlatformPrice.snapshot_id,
            MarketSnapshot.timestamp,
            PlatformPrice.platform_name,
            PlatformPrice.price_irr,
        )
        .join(MarketSnapshot, MarketSnapshot.id == PlatformPrice.snapshot_id)
        .filter(MarketSnapshot.timestamp >= since, PlatformPrice.price_irr.isnot(None))
        .order_by(MarketSnapshot.timestamp.asc())
        .all()
    )
    return [(snapshot_id, timestamp, name, float(price))
            for snapshot_id, timestamp, name, price in rows]


def get_node_rows(session, source, since):
    """Every OK reading of the Iran-side node from `source` observed at or after `since` (naive UTC),
    oldest first (SP_D_HANDOFF.md section 33: TSETMC's daily money flow of the gold funds)."""
    return (
        session.query(IranNodeReading)
        .filter(IranNodeReading.source == source, IranNodeReading.status == "OK",
                IranNodeReading.observed_at >= since)
        .order_by(IranNodeReading.observed_at.asc())
        .all()
    )


def get_latest_node_reading(session, source, instrument, since):
    """The newest OK reading of the Iran-side node at or after `since` (naive UTC), or
    None. Production reads what the owner's phone in Iran inserted (SP_D_HANDOFF.md
    section 30)."""
    return (
        session.query(IranNodeReading)
        .filter(IranNodeReading.source == source, IranNodeReading.instrument == instrument,
                IranNodeReading.status == "OK", IranNodeReading.observed_at >= since,
                IranNodeReading.bid.isnot(None), IranNodeReading.ask.isnot(None))
        .order_by(IranNodeReading.observed_at.desc())
        .first()
    )


def get_node_values_since(session, source, instruments, since, until=None):
    """The phone's OK readings of `instruments` from `source` observed at or after `since` (naive UTC) and, when given, at or
    before `until`, oldest first, as (instrument, value, detail, observed_at). Four columns, never the payload: the phone's rows
    are the fallback for a source the runner cannot read, and a fallback must not spend Neon's transfer cap (SP_D_HANDOFF.md
    130.11)."""
    query = (
        session.query(IranNodeReading.instrument, IranNodeReading.value, IranNodeReading.detail, IranNodeReading.observed_at)
        .filter(IranNodeReading.source == source, IranNodeReading.instrument.in_(list(instruments)),
                IranNodeReading.status == "OK", IranNodeReading.value.isnot(None), IranNodeReading.observed_at >= since)
    )
    if until is not None:
        query = query.filter(IranNodeReading.observed_at <= until)
    return query.order_by(IranNodeReading.observed_at.asc()).all()


def get_node_ticks_close(session, instrument, day, since):
    """The last tick of Tehran `day` (a date) the phone saved for `instrument` in its tgju_ticks row, as (value, detail), or
    None. The row is saved once after 23:30 Tehran, so it was observed from `since` (naive UTC) on. One row, two columns:
    the payload holds the day's every tick and is not read (SP_D_HANDOFF.md 121, 130.11)."""
    row = (
        session.query(IranNodeReading.value, IranNodeReading.detail)
        .filter(IranNodeReading.source == "tgju_ticks", IranNodeReading.instrument == instrument,
                IranNodeReading.status == "OK", IranNodeReading.value.isnot(None),
                IranNodeReading.observed_at >= since, IranNodeReading.detail.like(f"{day.isoformat()},%"))
        .order_by(IranNodeReading.observed_at.desc())
        .first()
    )
    return None if row is None else (float(row[0]), row[1])


def get_last_daily_close(session, source, instrument):
    """The latest stored daily close of one series as (trade_date, close), or None: the last known value a phone's reading
    is judged against. One row, two columns."""
    from database.models import MarketDailyCandle

    row = (
        session.query(MarketDailyCandle.trade_date, MarketDailyCandle.close)
        .filter(MarketDailyCandle.source == source, MarketDailyCandle.instrument == instrument)
        .order_by(MarketDailyCandle.trade_date.desc())
        .first()
    )
    return None if row is None else (row[0], float(row[1]))


def count_node_fund_days(session, day, since):
    """How many gold funds the phone has TSETMC's record of `day` (YYYYMMDD, as the node writes it in `detail`) for, among its
    OK readings observed at or after `since` (naive UTC): a COUNT of distinct instruments, no row and never a payload. The
    morning follow-up asks it each run until the session is in (SP_D_HANDOFF.md 130.12)."""
    return (
        session.query(func.count(func.distinct(IranNodeReading.instrument)))
        .filter(IranNodeReading.source == "tsetmc", IranNodeReading.status == "OK", IranNodeReading.detail == day,
                IranNodeReading.observed_at >= since)
        .scalar()
    ) or 0


def get_session_evidence(session, day, since):
    """The phone's evidence that the funds' bourse traded on `day` (a date; SP_D_HANDOFF.md 130.17), as (trades, answered, live):
    `trades` and `answered` from its "tsetmc_session" row of that day (the greatest trade count among the funds with a row of
    the day, and how many; None, 0 when the row is not there, and for a 0 written before 2027-01-01, which did not tell a
    count of 0 from a day missing in the list: its detail lacks the ":p" the phone now adds, SP_D_HANDOFF.md 130.21), `live` the count of its "tsetmc_live" rows whose own date is `day`
    (a fund that has traded that day, read in its session). Observed at or after `since` (naive UTC). Two counts and one
    two-column row, never a payload."""
    ymd = day.strftime("%Y%m%d")
    row = (
        session.query(IranNodeReading.value, IranNodeReading.detail)
        .filter(IranNodeReading.source == "tsetmc_session", IranNodeReading.status == "OK", IranNodeReading.value.isnot(None),
                IranNodeReading.detail.like(f"{ymd}:%"), IranNodeReading.observed_at >= since)
        .order_by(IranNodeReading.observed_at.desc())
        .first()
    )
    live = (
        session.query(func.count(IranNodeReading.instrument))
        .filter(IranNodeReading.source == "tsetmc_live", IranNodeReading.status == "OK", IranNodeReading.detail.like(f"{ymd}-%"),
                IranNodeReading.observed_at >= since)
        .scalar()
    ) or 0
    if row is None:
        return None, 0, live
    parts = str(row.detail).split(":")
    try:
        answered = int(parts[1])
    except (IndexError, ValueError):
        answered = 0
    if float(row.value) == 0 and not (len(parts) > 2 and parts[2] == "p"):
        return None, 0, live       # a 0 of the phone's first kind: a day absent from TSETMC's list was counted 0 (130.21)
    return float(row.value), answered, live


def get_latest_node_time(session):
    """When the phone in Iran last read anything (naive UTC), or None: its heartbeat (SP_D_HANDOFF.md section 104).
    Every run of the node writes a Daric row, a failed read included."""
    return (
        session.query(func.max(IranNodeReading.observed_at))
        .filter(IranNodeReading.source == "daric", IranNodeReading.instrument == "DARIC_18K")
        .scalar()
    )


def get_input_directions(world, usd, session):
    """Return direction indicators for world gold and USD."""
    if world is None or usd is None:
        return {
            "world": {"arrow": "→", "pct": 0.0, "stale_count": 0},
            "usd": {"arrow": "→", "pct": 0.0, "stale_count": 0},
        }

    recent = (
        session.query(MarketSnapshot)
        .filter(MarketSnapshot.world_gold_usd.isnot(None))
        .filter(MarketSnapshot.usd_irr.isnot(None))
        .order_by(MarketSnapshot.timestamp.desc())
        .limit(20)
        .all()
    )

    result = {
        "world": {"arrow": "→", "pct": 0.0, "stale_count": 0},
        "usd": {"arrow": "→", "pct": 0.0, "stale_count": 0},
    }

    if not recent:
        return result

    prev_world = float(recent[0].world_gold_usd) if recent[0].world_gold_usd else None
    if prev_world and prev_world != 0:
        pct = ((world - prev_world) / prev_world) * 100
        result["world"]["pct"] = round(pct, 2)
        if abs(pct) < 0.01:
            result["world"]["arrow"] = "→"
        elif pct > 0:
            result["world"]["arrow"] = "↑"
        else:
            result["world"]["arrow"] = "↓"

    prev_usd = float(recent[0].usd_irr) if recent[0].usd_irr else None
    if prev_usd and prev_usd != 0:
        pct = ((usd - prev_usd) / prev_usd) * 100
        result["usd"]["pct"] = round(pct, 2)
        if abs(pct) < 0.01:
            result["usd"]["arrow"] = "→"
        elif pct > 0:
            result["usd"]["arrow"] = "↑"
        else:
            result["usd"]["arrow"] = "↓"

    stale_world = 0
    for r in recent:
        if r.world_gold_usd is not None and abs(float(r.world_gold_usd) - world) < 0.01:
            stale_world += 1
        else:
            break

    stale_usd = 0
    for r in recent:
        if r.usd_irr is not None and abs(float(r.usd_irr) - usd) < 0.01:
            stale_usd += 1
        else:
            break

    result["world"]["stale_count"] = stale_world
    result["usd"]["stale_count"] = stale_usd

    return result


# --- Market Hypotheses (SP3 Foundation) ---

def save_hypothesis(
    session,
    hypothesis_type,
    description,
    expected_outcome=None,
    horizon_hours=None,
    basis_json=None,
    model_version=None,
    source=None,
):
    """Save a new market hypothesis."""
    hypothesis = MarketHypothesis(
        hypothesis_type=hypothesis_type,
        description=description,
        expected_outcome=expected_outcome,
        horizon_hours=horizon_hours,
        basis_json=basis_json,
        predicted_at=datetime.utcnow(),
        model_version=model_version,
        source=source,
    )
    session.add(hypothesis)
    session.flush()
    session.commit()
    return hypothesis.id


def resolve_hypothesis(session, hypothesis_id, actual_outcome, result, failure_reason=None):
    """Resolve a hypothesis with actual outcome."""
    hypothesis = (
        session.query(MarketHypothesis)
        .filter(MarketHypothesis.id == hypothesis_id)
        .first()
    )
    if not hypothesis:
        return False
    hypothesis.resolved_at = datetime.utcnow()
    hypothesis.actual_outcome = actual_outcome
    hypothesis.result = result
    hypothesis.failure_reason = failure_reason
    session.commit()
    return True


def get_hypothesis_accuracy(session, hypothesis_type=None, days=30):
    """Return accuracy stats for hypotheses."""
    since = datetime.utcnow() - timedelta(days=days)
    query = session.query(MarketHypothesis).filter(
        MarketHypothesis.resolved_at >= since,
        MarketHypothesis.result.isnot(None),
    )
    if hypothesis_type:
        query = query.filter(MarketHypothesis.hypothesis_type == hypothesis_type)

    results = query.all()
    if not results:
        return None

    total = len(results)
    correct = sum(1 for r in results if r.result == "Correct")
    partial = sum(1 for r in results if r.result == "Partially Correct")
    wrong = sum(1 for r in results if r.result == "Wrong")
    weighted = (correct + partial * 0.5) / total if total else 0

    return {
        "total": total,
        "correct": correct,
        "partially_correct": partial,
        "wrong": wrong,
        "accuracy_rate": round(weighted, 4),
    }


# --- SP-A: Market State Persistence ---

def save_market_state(state: "SignalState", valuation_context: dict = None) -> int:
    """Persist a SignalState to the market_states table.

    Args:
        state: populated SignalState dataclass
        valuation_context: relative valuation as it stood when this decision was
            made. Stored so the scorecard can attribute an outcome to what the
            system actually knew, rather than to whatever the logic computes later.

    Returns:
        id of persisted MarketState record
    """
    session = get_session()
    if session is None:
        raise RuntimeError("Database not configured (DATABASE_URL missing)")

    try:
        db_state = MarketState(snapshot_id=state.snapshot_id, **market_state_fields(state, valuation_context))
        session.add(db_state)
        session.commit()
        session.refresh(db_state)
        return db_state.id
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def market_state_fields(state, valuation_context=None):
    """A SignalState as market_states' columns, without the snapshot it belongs to: what
    save_market_state stores, and what the spool holds when the database is out of reach."""
    return {
        "valuation_state": state.valuation,
        "momentum_state": state.momentum,
        "premium_direction": state.premium_direction,
        "structure_state": state.structure,
        "platform_average": state.platform_average,
        "platform_high": state.platform_high,
        "platform_low": state.platform_low,
        "platform_spread": state.platform_spread,
        "platforms_below_fair": state.platforms_below_fair,
        "platforms_above_fair": state.platforms_above_fair,
        "conflict_state": state.conflict,
        "candidate_decision": state.candidate_decision,
        "final_decision": state.final_decision,
        "reason": state.reason,
        "timestamp": state.timestamp,
        "valuation_context_json": valuation_context,
    }


def get_latest_market_state():
    """Fetch the most recent market state.

    Returns:
        latest MarketState or None if table is empty
    """
    session = get_session()
    if session is None:
        return None
    try:
        return (
            session.query(MarketState)
            .order_by(MarketState.timestamp.desc())
            .first()
        )
    finally:
        session.close()



# --- SP-B.1: Historical Intelligence Queries ---

def get_market_states_by_criteria(
    valuation=None,
    momentum=None,
    structure=None,
    premium_min=None,
    premium_max=None,
    days=None,
    limit=100,
):
    """Query market_states with optional categorical + premium + date filters.

    Joins with market_snapshots to include premium_percent.
    Returns list of MarketState objects with .snapshot joined.
    Non-blocking: returns [] if DB unavailable.

    Args:
        valuation: CHEAP | FAIR | EXPENSIVE | None (no filter)
        momentum: IMPROVING | NEUTRAL | WEAKENING | None
        structure: DISCOUNT_DOMINANT | PREMIUM_DOMINANT | MIXED | None
        premium_min: minimum premium_percent (inclusive)
        premium_max: maximum premium_percent (inclusive)
        days: lookback window in days from now
        limit: max results to return

    Returns:
        List of MarketState objects (with joined snapshot for premium access)
    """
    session = get_session()
    if session is None:
        return []

    try:
        query = (
            session.query(MarketState)
            .join(MarketSnapshot, MarketState.snapshot_id == MarketSnapshot.id)
            .order_by(MarketState.timestamp.desc())
        )

        if valuation is not None:
            query = query.filter(MarketState.valuation_state == valuation)
        if momentum is not None:
            query = query.filter(MarketState.momentum_state == momentum)
        if structure is not None:
            query = query.filter(MarketState.structure_state == structure)
        if premium_min is not None:
            query = query.filter(MarketSnapshot.premium_percent >= premium_min)
        if premium_max is not None:
            query = query.filter(MarketSnapshot.premium_percent <= premium_max)
        if days is not None:
            since = datetime.utcnow() - timedelta(days=days)
            query = query.filter(MarketState.timestamp >= since)

        return query.limit(limit).all()
    except Exception as e:
        print(f"DB query failed (get_market_states_by_criteria): {e}")
        return []
    finally:
        session.close()


def get_similar_market_states(
    reference_state,
    premium_tolerance=1.0,
    days=90,
    max_results=20,
):
    """Fetch historical states similar to a reference SignalState.

    Deterministic similarity:
      1. Exact match on valuation, momentum, structure
      2. Premium within tolerance (via joined snapshot)
      3. Within lookback window
      4. Sorted by premium distance (asc), then recency (desc)

    Args:
        reference_state: SignalState-like object with
            valuation, momentum, premium_direction, structure, premium
        premium_tolerance: max premium difference for match (default 1.0%)
        days: lookback window in days (default 90)
        max_results: max results to return (default 20)

    Returns:
        HistoricalComparison with matched states
    """
    from intelligence.historical import build_historical_comparison

    try:
        # Fetch candidates with same categorical state
        candidates = get_market_states_by_criteria(
            valuation=getattr(reference_state, "valuation", None),
            momentum=getattr(reference_state, "momentum", None),
            structure=getattr(reference_state, "structure", None),
            days=days,
            limit=500,
        )

        # Build reference dict for similarity engine
        reference_dict = {
            "premium": getattr(reference_state, "premium", None),
            "valuation": getattr(reference_state, "valuation", None),
            "momentum": getattr(reference_state, "momentum", None),
            "structure": getattr(reference_state, "structure", None),
        }

        config = {
            "premium_tolerance": premium_tolerance,
            "lookback_days": days,
            "max_results": max_results,
        }

        comparison = build_historical_comparison(reference_dict, candidates, config)
        return comparison
    except Exception as e:
        print(f"DB query failed (get_similar_market_states): {e}")
        # Return empty comparison on failure
        from intelligence.historical import HistoricalComparison
        return HistoricalComparison(
            reference_premium=getattr(reference_state, "premium", 0.0),
            reference_valuation=getattr(reference_state, "valuation", "UNKNOWN"),
            reference_momentum=getattr(reference_state, "momentum", "UNKNOWN"),
            reference_structure=getattr(reference_state, "structure", "UNKNOWN"),
        )




# --- SP-B.2: News Intelligence Repository ---

def save_news_event(news_event: dict) -> int:
    """Save a classified news event to the database.

    Args:
        news_event: dict with keys matching NewsEvent model

    Returns:
        event id, or -1 on failure
    """
    from database.models import NewsEvent

    session = get_session()
    if session is None:
        print("DB unavailable — news event not saved")
        return -1

    try:
        event = NewsEvent(**_news_fields(news_event), processed_at=datetime.utcnow())
        session.add(event)
        session.commit()
        return event.id
    except Exception as e:
        session.rollback()
        from persistence.spool import unreachable
        if unreachable(e) and hold_news_event(news_event):
            return 0                # held for the write-back
        print(f"DB save failed (save_news_event): {e}")
        return -1
    finally:
        session.close()


def _news_fields(news_event: dict) -> dict:
    """A classified news item as the columns of news_events (all but processed_at)."""
    return {
        "timestamp": news_event.get("published_at", datetime.utcnow()),
        "source": news_event.get("source", "unknown"),
        "url": news_event.get("url") or None,
        "dedup_key": news_event.get("dedup_key") or None,
        "raw_headline": news_event.get("title", ""),
        "raw_summary": news_event.get("summary") or None,
        "event_type": news_event.get("event_type", "UNKNOWN"),
        "topic": news_event.get("topic") or None,
        "relevance": news_event.get("relevance", "UNKNOWN"),
        "expected_usd_direction": news_event.get("expected_usd_direction") or None,
        "expected_gold_direction": news_event.get("expected_gold_direction") or None,
        "expected_duration": news_event.get("expected_duration") or None,
        "impact": news_event.get("impact") or None,
        "confidence": news_event.get("confidence") or None,
        "uncertainty_notes": news_event.get("uncertainty_notes") or None,
        "classification_method": news_event.get("classification_method", "KEYWORD"),
    }


def hold_news_event(news_event: dict) -> bool:
    """Keep a classified news item for the write-back while the database is out of reach
    (persistence/spool.py; the owner, 2026-10-16: "spool"; SP_D_HANDOFF.md section 37.13).
    The feeds keep only their latest items, so news not held is not recoverable. True when held."""
    from persistence import spool
    return spool.hold("news", _news_fields(news_event))


def news_event_exists(dedup_key: str) -> bool:
    """Check if a news event with the given dedup key already exists.

    Non-blocking: returns False if DB unavailable.
    """
    from database.models import NewsEvent

    session = get_session()
    if session is None:
        return False

    try:
        if dedup_key:
            since = datetime.utcnow() - timedelta(days=7)
            count = (
                session.query(NewsEvent)
                .filter(NewsEvent.created_at >= since)
                .filter(NewsEvent.dedup_key == dedup_key)
                .count()
            )
            return count > 0
        return False
    except Exception as e:
        print(f"DB query failed (news_event_exists): {e}")
        return False
    finally:
        session.close()

def get_stored_dedup_keys(keys) -> Set[str]:
    """Which of `keys` news_events already holds.

    Replaces the 24-hour window that ingestion used to load (get_recent_dedup_keys). The feeds keep items for
    days or weeks -- goldbroker's a median 26 days old when collected -- so an item older than the window was
    stored again: 330 of 2,294 rows from 09-22 (SP_C_HANDOFF.md 33.3, N1; SP_D_HANDOFF.md section 45). This
    asks only for the keys a run fetched, in chunks of 500, so the transfer is what matches, not a day's
    history.
    """
    from database.models import NewsEvent

    wanted = sorted({k for k in keys if k})
    if not wanted:
        return set()
    session = get_session()
    if session is None:
        return set()
    try:
        found = set()
        for i in range(0, len(wanted), 500):
            found |= {r[0] for r in session.query(NewsEvent.dedup_key)
                      .filter(NewsEvent.dedup_key.in_(wanted[i:i + 500]))}
        return found
    except Exception as e:
        print(f"DB query failed (get_stored_dedup_keys): {e}")
        return set()
    finally:
        session.close()

def get_recent_news_events(hours: int = 24, limit: int = 100) -> list:
    """Get recent news events ordered by timestamp desc.

    Non-blocking: returns [] if DB unavailable.
    """
    from database.models import NewsEvent

    session = get_session()
    if session is None:
        return []

    try:
        since = datetime.utcnow() - timedelta(hours=hours)
        return (
            session.query(NewsEvent)
            .filter(NewsEvent.timestamp >= since)
            .order_by(NewsEvent.timestamp.desc())
            .limit(limit)
            .all()
        )
    except Exception as e:
        print(f"DB query failed (get_recent_news_events): {e}")
        return []
    finally:
        session.close()


def get_news_events_by_type(event_type: str, hours: int = 24, limit: int = 100) -> list:
    """Get news events filtered by event type.

    Non-blocking: returns [] if DB unavailable.
    """
    from database.models import NewsEvent

    session = get_session()
    if session is None:
        return []

    try:
        since = datetime.utcnow() - timedelta(hours=hours)
        return (
            session.query(NewsEvent)
            .filter(NewsEvent.event_type == event_type)
            .filter(NewsEvent.timestamp >= since)
            .order_by(NewsEvent.timestamp.desc())
            .limit(limit)
            .all()
        )
    except Exception as e:
        print(f"DB query failed (get_news_events_by_type): {e}")
        return []
    finally:
        session.close()


# --- PRE-SP-C.1: Price Observations --c14.a updated with quote_side parameter---

def save_price_observation(
    instrument: str,
    source: str,
    timestamp: datetime,
    price: float,
    freshness: str = "UNKNOWN",
    collection_run_id: str = None,
    quote_side: str = "SINGLE",
    collection_mode: str = "unknown",
) -> int:
    """Save a price observation to the canonical time-series layer.

    Non-blocking: returns -1 on DB failure so market execution continues.

    Args:
        instrument: XAUUSD | USD/IRR | PAXG | REP_IRAN_GOLD
        source: collector source name
        timestamp: observation timestamp
        price: observed price
        freshness: FRESH | STALE | UNKNOWN
        collection_run_id: traceable collection cycle ID
        quote_side: BUY | SELL | SINGLE

    Returns:
        observation id, or -1 on failure
    """
    from database.models import PriceObservation

    session = get_session()
    if session is None:
        print("DB unavailable — price observation not saved")
        return -1

    try:
        obs = PriceObservation(
            instrument=instrument,
            source=source,
            timestamp=timestamp,
            price=price,
            freshness=freshness,
            collection_run_id=collection_run_id,
            quote_side=quote_side,
            collection_mode=collection_mode,
        )
        session.add(obs)
        session.commit()
        return obs.id
    except Exception as e:
        session.rollback()
        from persistence import spool
        if spool.unreachable(e) and spool.hold("observation", {
                "instrument": instrument, "source": source, "timestamp": timestamp, "price": price,
                "freshness": freshness, "collection_run_id": collection_run_id, "quote_side": quote_side,
                "collection_mode": collection_mode}):
            print(f"DB unreachable: price observation held for later ({source} {instrument})")
        else:
            print(f"DB save failed (save_price_observation): {e}")
        return -1
    finally:
        session.close()


def get_price_observations(
    instrument: str = None,
    source: str = None,
    limit: int = 100,
    hours: int = None,
):
    """Get price observations with optional filtering.

    Non-blocking: returns [] if DB unavailable.

    Args:
        instrument: filter by instrument
        source: filter by source
        limit: max results
        hours: lookback window from now

    Returns:
        List of PriceObservation objects, ordered by timestamp DESC.
    """
    from database.models import PriceObservation

    session = get_session()
    if session is None:
        return []

    try:
        query = session.query(PriceObservation).order_by(
            PriceObservation.timestamp.desc()
        )

        if instrument is not None:
            query = query.filter(PriceObservation.instrument == instrument)
        if source is not None:
            query = query.filter(PriceObservation.source == source)
        if hours is not None:
            since = datetime.utcnow() - timedelta(hours=hours)
            query = query.filter(PriceObservation.timestamp >= since)

        return query.limit(limit).all()
    except Exception as e:
        print(f"DB query failed (get_price_observations): {e}")
        return []
    finally:
        session.close()


def get_latest_price_observation(instrument: str = None, source: str = None):
    """Return the most recent price observation, or None if unavailable.

    Args:
        instrument: optional instrument filter
        source: optional source filter

    Returns:
        Latest PriceObservation or None.
    """
    from database.models import PriceObservation

    session = get_session()
    if session is None:
        return None

    try:
        query = session.query(PriceObservation).order_by(
            PriceObservation.timestamp.desc()
        )
        if instrument is not None:
            query = query.filter(PriceObservation.instrument == instrument)
        if source is not None:
            query = query.filter(PriceObservation.source == source)
        return query.first()
    except Exception as e:
        print(f"DB query failed (get_latest_price_observation): {e}")
        return None
    finally:
        session.close()


def get_price_observations_by_instrument(instrument: str, limit: int = 100, hours: int = None):
    """Convenience wrapper: get observations for a specific instrument.

    Non-blocking: returns [] if DB unavailable.
    """
    return get_price_observations(
        instrument=instrument, limit=limit, hours=hours
    )


# --- PRE-SP-C.2: Analysis Snapshots ---

def save_analysis_snapshot(
    analysis_timestamp: datetime,
    source_run_id: str,
    market_snapshot_id: int = None,
    market_state_id: int = None,
    xau_usd: float = None,
    usd_irr: float = None,
    rep_gold_price: float = None,
    premium_percent: float = None,
    valuation_state: str = "UNKNOWN",
    momentum_state: str = "UNKNOWN",
    structure_state: str = "UNKNOWN",
    analysis_window: str = None,
    data_quality_json: dict = None,
    # PRE-SP-C.4 fields
    regime_state: str = "UNKNOWN",
    technical_state_json: dict = None,
    previous_regime: str = None,
    regime_candidate_state: str = None,
    regime_confirmation_count: int = 0,
    # Pre-SP-C.6 fileds:
    evidence_package_json: dict = None,
    # Pre-SP-C.7 fileds:
    intelligence_result_json: dict = None,
    # Pre-SP-C.8 fileds:
    features_json: dict = None,
    # Pre-SP-C.9 fileds:
    analysis_read_model_json: dict = None,

) -> int:
    """Save an analysis snapshot to the database.

    Non-blocking: returns -1 on DB failure.

    Args:
        analysis_timestamp: scheduled analysis timestamp
        source_run_id: deterministic unique run identifier
        market_snapshot_id: FK to market_snapshots
        market_state_id: FK to market_states
        xau_usd: world gold price at analysis time
        usd_irr: USD/IRR rate at analysis time
        rep_gold_price: representative Iranian gold price
        premium_percent: premium/discount percent
        valuation_state: CHEAP | FAIR | EXPENSIVE | UNKNOWN
        momentum_state: IMPROVING | NEUTRAL | WEAKENING | UNKNOWN
        structure_state: DISCOUNT_DOMINANT | PREMIUM_DOMINANT | MIXED | UNKNOWN
        analysis_window: descriptive window label
        data_quality_json: per-component quality tracking

    Returns:
        snapshot id, or -1 on failure
    """
    from database.models import AnalysisSnapshot

    session = get_session()
    if session is None:
        print("DB unavailable — analysis snapshot not saved")
        return -1

    try:
        existing = (
            session.query(AnalysisSnapshot)
            .filter(AnalysisSnapshot.source_run_id == source_run_id)
            .first()
        )
        if existing is not None:
            return existing.id

        snap = AnalysisSnapshot(
            snapshot_type="analysis",
            analysis_timestamp=analysis_timestamp,
            source_run_id=source_run_id,
            market_snapshot_id=market_snapshot_id,
            market_state_id=market_state_id,
            xau_usd=xau_usd,
            usd_irr=usd_irr,
            rep_gold_price=rep_gold_price,
            premium_percent=premium_percent,
            valuation_state=valuation_state,
            momentum_state=momentum_state,
            structure_state=structure_state,
            analysis_window=analysis_window,
            data_quality_json=data_quality_json,
            regime_state=regime_state,
            technical_state_json=technical_state_json,
            previous_regime=previous_regime,
            regime_candidate_state=regime_candidate_state,
            regime_confirmation_count=regime_confirmation_count,
            evidence_package_json=evidence_package_json,
            intelligence_result_json=intelligence_result_json,
            features_json=features_json,
            analysis_read_model_json=analysis_read_model_json,

        )
        session.add(snap)
        session.commit()
        return snap.id
    except Exception as e:
        print(f"DB save failed (save_analysis_snapshot): {e}")
        session.rollback()
        return -1
    finally:
        session.close()


def get_latest_analysis_snapshot():
    """Return the most recent analysis snapshot, or None if unavailable."""
    from database.models import AnalysisSnapshot

    session = get_session()
    if session is None:
        return None
    try:
        return (
            session.query(AnalysisSnapshot)
            .order_by(AnalysisSnapshot.analysis_timestamp.desc())
            .first()
        )
    except Exception as e:
        print(f"DB query failed (get_latest_analysis_snapshot): {e}")
        return None
    finally:
        session.close()


def get_analysis_snapshots(limit: int = 100, hours: int = None, columns=None):
    """Get analysis snapshots ordered by timestamp desc.

    `columns`: the attributes the caller reads, loaded alone. A snapshot row carries six JSON
    documents; callers that read one or two scalars pulled them all, every hourly run, and
    exhausted Neon's 5 GB monthly transfer on 2026-10-13 (SP_D_HANDOFF.md section 34).

    Non-blocking: returns [] if DB unavailable.
    """
    from sqlalchemy.orm import load_only
    from database.models import AnalysisSnapshot

    session = get_session()
    if session is None:
        return []

    try:
        query = session.query(AnalysisSnapshot)
        if columns:
            query = query.options(load_only(*(getattr(AnalysisSnapshot, c) for c in columns)))
        query = query.order_by(
            AnalysisSnapshot.analysis_timestamp.desc()
        )
        if hours is not None:
            since = datetime.utcnow() - timedelta(hours=hours)
            query = query.filter(AnalysisSnapshot.analysis_timestamp >= since)
        return query.limit(limit).all()
    except Exception as e:
        print(f"DB query failed (get_analysis_snapshots): {e}")
        return []
    finally:
        session.close()


def analysis_snapshot_exists(source_run_id: str) -> bool:
    """Check if an analysis snapshot with the given run ID already exists.

    Non-blocking: returns False if DB unavailable.
    """
    from database.models import AnalysisSnapshot

    session = get_session()
    if session is None:
        return False

    try:
        count = (
            session.query(AnalysisSnapshot)
            .filter(AnalysisSnapshot.source_run_id == source_run_id)
            .count()
        )
        return count > 0
    except Exception as e:
        print(f"DB query failed (analysis_snapshot_exists): {e}")
        return False
    finally:
        session.close()


# --- PRE-SP-C.5: Outcome Evaluations ---

def save_outcome_evaluation(
    analysis_snapshot_id: int,
    horizon_hours: int,
    reference_time: datetime,
    target_time: datetime,
    actual_observation_time: datetime = None,
    outcome_status: str = "PENDING",
    reference_rep_gold_price: float = None,
    reference_xau_usd: float = None,
    reference_usd_irr: float = None,
    reference_premium_percent: float = None,
    actual_rep_gold_price: float = None,
    actual_xau_usd: float = None,
    actual_usd_irr: float = None,
    actual_premium_percent: float = None,
    rep_gold_movement_percent: float = None,
    rep_gold_direction: str = None,
    xau_usd_movement_percent: float = None,
    xau_usd_direction: str = None,
    usd_irr_movement_percent: float = None,
    usd_irr_direction: str = None,
    premium_movement_percent: float = None,
    premium_direction: str = None,
) -> int:
    """Save or update an outcome evaluation. Idempotent by (snapshot, horizon)."""
    from database.models import OutcomeEvaluation

    session = get_session()
    if session is None:
        print("DB unavailable — outcome evaluation not saved")
        return -1

    try:
        existing = session.query(OutcomeEvaluation).filter(
            OutcomeEvaluation.analysis_snapshot_id == analysis_snapshot_id,
            OutcomeEvaluation.horizon_hours == horizon_hours,
        ).first()

        if existing:
            existing.reference_time = reference_time
            existing.target_time = target_time
            existing.actual_observation_time = actual_observation_time
            existing.outcome_status = outcome_status
            existing.reference_rep_gold_price = reference_rep_gold_price
            existing.reference_xau_usd = reference_xau_usd
            existing.reference_usd_irr = reference_usd_irr
            existing.reference_premium_percent = reference_premium_percent
            existing.actual_rep_gold_price = actual_rep_gold_price
            existing.actual_xau_usd = actual_xau_usd
            existing.actual_usd_irr = actual_usd_irr
            existing.actual_premium_percent = actual_premium_percent
            existing.rep_gold_movement_percent = rep_gold_movement_percent
            existing.rep_gold_direction = rep_gold_direction
            existing.xau_usd_movement_percent = xau_usd_movement_percent
            existing.xau_usd_direction = xau_usd_direction
            existing.usd_irr_movement_percent = usd_irr_movement_percent
            existing.usd_irr_direction = usd_irr_direction
            existing.premium_movement_percent = premium_movement_percent
            existing.premium_direction = premium_direction
            existing.updated_at = datetime.utcnow()
            session.commit()
            return existing.id

        ev = OutcomeEvaluation(
            analysis_snapshot_id=analysis_snapshot_id,
            horizon_hours=horizon_hours,
            reference_time=reference_time,
            target_time=target_time,
            actual_observation_time=actual_observation_time,
            outcome_status=outcome_status,
            reference_rep_gold_price=reference_rep_gold_price,
            reference_xau_usd=reference_xau_usd,
            reference_usd_irr=reference_usd_irr,
            reference_premium_percent=reference_premium_percent,
            actual_rep_gold_price=actual_rep_gold_price,
            actual_xau_usd=actual_xau_usd,
            actual_usd_irr=actual_usd_irr,
            actual_premium_percent=actual_premium_percent,
            rep_gold_movement_percent=rep_gold_movement_percent,
            rep_gold_direction=rep_gold_direction,
            xau_usd_movement_percent=xau_usd_movement_percent,
            xau_usd_direction=xau_usd_direction,
            usd_irr_movement_percent=usd_irr_movement_percent,
            usd_irr_direction=usd_irr_direction,
            premium_movement_percent=premium_movement_percent,
            premium_direction=premium_direction,
        )
        session.add(ev)
        session.commit()
        return ev.id
    except Exception as e:
        print(f"DB save failed (save_outcome_evaluation): {e}")
        session.rollback()
        return -1
    finally:
        session.close()


def get_outcome_evaluation(analysis_snapshot_id: int, horizon_hours: int):
    from database.models import OutcomeEvaluation
    session = get_session()
    if session is None:
        return None
    try:
        return session.query(OutcomeEvaluation).filter(
            OutcomeEvaluation.analysis_snapshot_id == analysis_snapshot_id,
            OutcomeEvaluation.horizon_hours == horizon_hours,
        ).first()
    except Exception as e:
        print(f"DB query failed (get_outcome_evaluation): {e}")
        return None
    finally:
        session.close()


def get_outcome_evaluations_by_snapshot(analysis_snapshot_id: int):
    from database.models import OutcomeEvaluation
    session = get_session()
    if session is None:
        return []
    try:
        return session.query(OutcomeEvaluation).filter(
            OutcomeEvaluation.analysis_snapshot_id == analysis_snapshot_id,
        ).order_by(OutcomeEvaluation.horizon_hours.asc()).all()
    except Exception as e:
        print(f"DB query failed (get_outcome_evaluations_by_snapshot): {e}")
        return []
    finally:
        session.close()



# --- PRE-SP-C.14A: Platform Candles ---

def save_platform_candle(
    platform: str,
    instrument: str,
    timeframe: str,
    bucket_start: datetime,
    bucket_end: datetime,
    open_price: float,
    high_price: float,
    low_price: float,
    close_price: float,
    candle_type: str = "DERIVED_FROM_POINT_OBSERVATIONS",
    quote_side: str = "SINGLE",
    source_quality: str = "COMPLETE",
    observation_count: int = 0,
    collection_run_id: str = None,
) -> int:
    """Save a platform candle. Idempotent by identity constraint.

    Non-blocking: returns -1 on DB failure, existing id on duplicate.

    Returns:
        candle id, or -1 on failure
    """
    from database.models import PlatformCandle

    session = get_session()
    if session is None:
        print("DB unavailable — platform candle not saved")
        return -1

    try:
        existing = session.query(PlatformCandle).filter(
            PlatformCandle.platform == platform,
            PlatformCandle.instrument == instrument,
            PlatformCandle.timeframe == timeframe,
            PlatformCandle.bucket_start == bucket_start,
            PlatformCandle.quote_side == quote_side,
        ).first()

        if existing is not None:
            return existing.id

        candle = PlatformCandle(
            platform=platform,
            instrument=instrument,
            timeframe=timeframe,
            bucket_start=bucket_start,
            bucket_end=bucket_end,
            open=open_price,
            high=high_price,
            low=low_price,
            close=close_price,
            candle_type=candle_type,
            quote_side=quote_side,
            source_quality=source_quality,
            observation_count=observation_count,
            collection_run_id=collection_run_id,
        )
        session.add(candle)
        session.commit()
        return candle.id
    except Exception as e:
        print(f"DB save failed (save_platform_candle): {e}")
        session.rollback()
        return -1
    finally:
        session.close()


def get_platform_candles(
    platform: str = None,
    instrument: str = None,
    timeframe: str = None,
    quote_side: str = None,
    limit: int = 1000,
    hours: int = None,
):
    """Get platform candles with optional filtering.

    Non-blocking: returns [] if DB unavailable.
    """
    from database.models import PlatformCandle

    session = get_session()
    if session is None:
        return []

    try:
        query = session.query(PlatformCandle).order_by(
            PlatformCandle.bucket_start.desc()
        )

        if platform is not None:
            query = query.filter(PlatformCandle.platform == platform)
        if instrument is not None:
            query = query.filter(PlatformCandle.instrument == instrument)
        if timeframe is not None:
            query = query.filter(PlatformCandle.timeframe == timeframe)
        if quote_side is not None:
            query = query.filter(PlatformCandle.quote_side == quote_side)
        if hours is not None:
            since = datetime.utcnow() - timedelta(hours=hours)
            query = query.filter(PlatformCandle.bucket_start >= since)

        return query.limit(limit).all()
    except Exception as e:
        print(f"DB query failed (get_platform_candles): {e}")
        return []
    finally:
        session.close()


def get_latest_platform_candle(
    platform: str = None,
    instrument: str = None,
    timeframe: str = None,
    quote_side: str = None,
):
    """Return the most recent platform candle, or None."""
    from database.models import PlatformCandle

    session = get_session()
    if session is None:
        return None

    try:
        query = session.query(PlatformCandle).order_by(
            PlatformCandle.bucket_start.desc()
        )
        if platform is not None:
            query = query.filter(PlatformCandle.platform == platform)
        if instrument is not None:
            query = query.filter(PlatformCandle.instrument == instrument)
        if timeframe is not None:
            query = query.filter(PlatformCandle.timeframe == timeframe)
        if quote_side is not None:
            query = query.filter(PlatformCandle.quote_side == quote_side)
        return query.first()
    except Exception as e:
        print(f"DB query failed (get_latest_platform_candle): {e}")
        return None
    finally:
        session.close()


def platform_candle_exists(
    platform: str,
    instrument: str,
    timeframe: str,
    bucket_start: datetime,
    quote_side: str = "SINGLE",
) -> bool:
    """Check if a candle already exists for the given identity.

    Non-blocking: returns False if DB unavailable.
    """
    from database.models import PlatformCandle

    session = get_session()
    if session is None:
        return False

    try:
        count = session.query(PlatformCandle).filter(
            PlatformCandle.platform == platform,
            PlatformCandle.instrument == instrument,
            PlatformCandle.timeframe == timeframe,
            PlatformCandle.bucket_start == bucket_start,
            PlatformCandle.quote_side == quote_side,
        ).count()
        return count > 0
    except Exception as e:
        print(f"DB query failed (platform_candle_exists): {e}")
        return False
    finally:
        session.close()


def get_existing_candle_bucket_starts(
    platform: str,
    instrument: str,
    timeframe: str,
    quote_side: str,
    bucket_start_min: datetime,
    bucket_start_max: datetime,
) -> set:
    """Return bucket_start values already stored for one candle identity group.

    Batched counterpart to platform_candle_exists. Persisting a build issued one
    existence query per candidate candle, so the cost grew with total stored
    history rather than with the amount of new data.

    Non-blocking: returns an empty set if the database is unavailable. The caller
    then attempts the insert, which matches the behaviour of platform_candle_exists
    returning False on failure.
    """
    from database.models import PlatformCandle

    session = get_session()
    if session is None:
        return set()

    try:
        rows = session.query(PlatformCandle.bucket_start).filter(
            PlatformCandle.platform == platform,
            PlatformCandle.instrument == instrument,
            PlatformCandle.timeframe == timeframe,
            PlatformCandle.quote_side == quote_side,
            PlatformCandle.bucket_start >= bucket_start_min,
            PlatformCandle.bucket_start <= bucket_start_max,
        ).all()
        return {row[0] for row in rows}
    except Exception as e:
        print(f"DB query failed (get_existing_candle_bucket_starts): {e}")
        return set()
    finally:
        session.close()


# --- External daily candles (SP-D technical-analysis track) ---

def get_daily_candle_coverage(session, source):
    """{instrument: (stored candles, latest stored trade_date)} for one source; an
    instrument with no stored candle is absent. The count is where a history backfill
    resumes: tgju's oldest-first offsets do not move, because new days only append."""
    from database.models import MarketDailyCandle

    rows = (
        session.query(MarketDailyCandle.instrument, func.count(MarketDailyCandle.id),
                      func.max(MarketDailyCandle.trade_date))
        .filter(MarketDailyCandle.source == source)
        .group_by(MarketDailyCandle.instrument)
        .all()
    )
    return {instrument: (count, latest) for instrument, count, latest in rows}


def save_daily_candles(session, source, instrument, unit, candles, collected_at):
    """Store the candles not stored yet, in one transaction. Returns (inserted, revised).

    `candles` are dicts with trade_date (a date), jdate, open, high, low, close and
    quality. First-seen values are never overwritten: a candle already stored with
    different prices is left as it is and its trade_date is returned in `revised`, so
    the caller can report that the source changed its own history.
    """
    from database.models import MarketDailyCandle

    if not candles:
        return 0, []
    dates = [c["trade_date"] for c in candles]
    stored = {
        row.trade_date: row
        for row in session.query(MarketDailyCandle).filter(
            MarketDailyCandle.source == source,
            MarketDailyCandle.instrument == instrument,
            MarketDailyCandle.trade_date >= min(dates),
            MarketDailyCandle.trade_date <= max(dates),
        )
    }
    inserted, revised, seen = 0, [], set()
    for c in candles:
        if c["trade_date"] in seen:        # a repeated day would fail the whole batch
            continue
        seen.add(c["trade_date"])
        row = stored.get(c["trade_date"])
        if row is not None:
            if any(float(getattr(row, key)) != c[key] for key in ("open", "high", "low", "close")):
                revised.append(c["trade_date"])
            continue
        session.add(MarketDailyCandle(
            source=source,
            instrument=instrument,
            trade_date=c["trade_date"],
            trade_date_jalali=c.get("jdate") or None,
            open=c["open"],
            high=c["high"],
            low=c["low"],
            close=c["close"],
            unit=unit,
            source_quality=c["quality"],
            collected_at=collected_at,
        ))
        inserted += 1
    session.commit()
    return inserted, revised


# -- THE SPOOL (SP-D, SP_D_HANDOFF.md section 35.4) ----------------------------------------------

def spool_writers(session, entries):
    """{kind: fn(session, payload)} writing held entries (persistence/spool.py) as the run that
    collected them would have, with their original times. A reading or an observation already
    stored is skipped, so a flush that ended before its file was rewritten does not store it
    twice; a day's input keeps the first value seen (save_daily_candles)."""
    from database.models import MarketDailyCandle, PriceObservation  # noqa: F401 -- the stores written

    def span(kind):
        times = [e["payload"]["snapshot"]["timestamp"] if kind == "reading" else e["payload"]["timestamp"]
                 for e in entries if e["kind"] == kind]
        return (min(times), max(times)) if times else None

    readings, observations = span("reading"), span("observation")
    stored_readings = set()
    if readings:
        stored_readings = {(r[0], r[1]) for r in session.query(MarketSnapshot.timestamp, MarketSnapshot.collection_mode)
                           .filter(MarketSnapshot.timestamp >= readings[0], MarketSnapshot.timestamp <= readings[1])}
    stored_observations = set()
    if observations:
        stored_observations = {tuple(r) for r in session.query(
            PriceObservation.instrument, PriceObservation.source, PriceObservation.timestamp, PriceObservation.quote_side)
            .filter(PriceObservation.timestamp >= observations[0], PriceObservation.timestamp <= observations[1])}

    def reading(session, p):
        s = p["snapshot"]
        if (s["timestamp"], s["collection_mode"]) in stored_readings:
            return
        snapshot = MarketSnapshot(**s)
        session.add(snapshot)
        session.flush()
        for pp in p.get("platform_prices") or []:
            session.add(PlatformPrice(snapshot_id=snapshot.id, platform_name=pp["platform_name"],
                                      price_irr=pp["price_irr"], change_irr=pp.get("change_irr"), timestamp=s["timestamp"]))
        if p.get("state"):
            session.add(MarketState(snapshot_id=snapshot.id, **p["state"]))

    def observation(session, p):
        if (p["instrument"], p["source"], p["timestamp"], p["quote_side"]) in stored_observations:
            return
        session.add(PriceObservation(**p))

    def candles(session, p):
        save_daily_candles(session, p["source"], p["instrument"], p["unit"], p["candles"], p["collected_at"])

    # News already stored -- the same item fetched before the outage, or a flush that ended before its
    # file was rewritten -- is skipped by its dedup key, read once for every held item (section 37.13).
    from database.models import NewsEvent
    keys = sorted({e["payload"]["dedup_key"] for e in entries if e["kind"] == "news" and e["payload"].get("dedup_key")})
    stored_news = set()
    for k in range(0, len(keys), 500):
        stored_news |= {r[0] for r in session.query(NewsEvent.dedup_key).filter(NewsEvent.dedup_key.in_(keys[k:k + 500]))}

    def news(session, p):
        if p.get("dedup_key") in stored_news:
            return
        session.add(NewsEvent(**p, processed_at=datetime.utcnow()))

    def forecast(session, p):
        save_nightly_forecast(session, commit=False, **p)

    def message(session, p):
        save_nightly_message(session, commit=False, **p)

    return {"reading": reading, "observation": observation, "candles": candles, "news": news, "forecast": forecast,
            "message": message}


# -- the nightly message's forecasts (SP_D_HANDOFF.md section 109) ------------------------------

def save_nightly_forecast(session, local_date, forecaster, version, recorded_at, base_price, due_date, forecast,
                          commit=True):
    """One forecast the nightly message showed; a day and forecaster already stored stays as it is, and the funds'
    line is kept once a fund week, on the first night it is shown (SP_D_HANDOFF.md 111.1). True when written."""
    from analysis.nightly import week_of
    from database.models import NightlyForecast

    first_day = week_of(local_date) if forecaster == "funds_week" else local_date
    if (session.query(NightlyForecast.id)
            .filter(NightlyForecast.forecaster == forecaster, NightlyForecast.local_date >= first_day,
                    NightlyForecast.local_date <= local_date).first()):
        return False
    session.add(NightlyForecast(local_date=local_date, forecaster=forecaster, version=version, recorded_at=recorded_at,
                                base_price=base_price, due_date=due_date, forecast=forecast))
    if commit:
        session.commit()
    return True


def due_nightly_forecasts(session, today):
    """The forecasts due on or before Tehran day `today` and not yet resolved, oldest first."""
    from database.models import NightlyForecast

    return (session.query(NightlyForecast)
            .filter(NightlyForecast.resolved_at.is_(None), NightlyForecast.due_date <= today)
            .order_by(NightlyForecast.local_date.asc(), NightlyForecast.id.asc()).all())


def nightly_prices(session, after, through):
    """{day: the NOW line's 18K figure} for the nights after `after` through `through`, from the 3-day rows."""
    from database.models import NightlyForecast

    return {day: float(price) for day, price in
            session.query(NightlyForecast.local_date, NightlyForecast.base_price)
            .filter(NightlyForecast.forecaster == "three_day", NightlyForecast.local_date > after,
                    NightlyForecast.local_date <= through)}


def save_nightly_message(session, local_date, sent_at, accepted, text, telegram_message_id=None, chart_png=None,
                         chart_accepted=None, commit=True):
    """The NIGHT message of one Tehran day (SP_D_HANDOFF.md sections 116.3, 117). A day already stored changes only
    for a later attempt that Telegram accepted; the stored chart stays when that attempt carried none. True when
    written."""
    from database.models import NightlyMessage

    values = {"sent_at": sent_at, "accepted": accepted, "telegram_message_id": telegram_message_id, "text": text}
    if chart_png is not None:
        values.update(chart_png=chart_png, chart_accepted=chart_accepted)
    # not the whole row: the stored chart is never read back by the run (Neon's transfer, SP_D_HANDOFF.md 34)
    found = (session.query(NightlyMessage.id, NightlyMessage.sent_at)
             .filter(NightlyMessage.local_date == local_date).first())
    if found is None:
        session.add(NightlyMessage(local_date=local_date, **values))
    elif accepted and sent_at >= found.sent_at:
        session.query(NightlyMessage).filter(NightlyMessage.id == found.id).update(values, synchronize_session=False)
    else:
        return False
    if commit:
        session.commit()
    return True


def last_scheduled_reading(session, day, require=None):
    """The last scheduled reading of Tehran day `day`: when it was taken (UTC), its fair price, the world gold and the
    dollar it stored (the dollar as stored, in Tomans), and the price of each platform it stored with a price.
    With `require` (a platform name), the last reading of the day that carries a price for it, since a platform
    deferred at the day's last reading is a reading without it, not a day without it; only when none does, the day's
    last reading, without that price. None when that day has no scheduled reading. Only the columns used (Neon's
    transfer cap)."""
    from timeutil import TEHRAN_UTC_OFFSET

    start = datetime(day.year, day.month, day.day) - TEHRAN_UTC_OFFSET
    columns = (MarketSnapshot.id, MarketSnapshot.timestamp, MarketSnapshot.fair_price,
               MarketSnapshot.world_gold_usd, MarketSnapshot.usd_irr)
    that_day = (MarketSnapshot.collection_mode == "scheduled", MarketSnapshot.timestamp >= start,
                MarketSnapshot.timestamp < start + timedelta(days=1))
    snap = None
    if require:
        carries = (session.query(PlatformPrice.id).filter(
            PlatformPrice.snapshot_id == MarketSnapshot.id, PlatformPrice.platform_name == require,
            PlatformPrice.price_irr > 0).exists())
        snap = session.query(*columns).filter(*that_day, carries).order_by(MarketSnapshot.timestamp.desc()).first()
    if snap is None:
        snap = session.query(*columns).filter(*that_day).order_by(MarketSnapshot.timestamp.desc()).first()
    if snap is None:
        return None
    prices = (session.query(PlatformPrice.platform_name, PlatformPrice.price_irr)
              .filter(PlatformPrice.snapshot_id == snap.id).all())
    return {"at": snap.timestamp, "fair": float(snap.fair_price) if snap.fair_price else None,
            "world": float(snap.world_gold_usd) if snap.world_gold_usd else None,
            "usd": float(snap.usd_irr) if snap.usd_irr else None,
            "prices": {name: float(price) for name, price in prices if price}}


def index_gap_on(session, day, index_name):
    """The gap on the index platform at the last scheduled reading of Tehran day `day`, in the sign of
    bubble_position.signed_gap; None when that day has no such reading. It reads the same row as NOW's reference
    (`last_scheduled_reading` with the same `require`, SP_D_HANDOFF.md 128)."""
    reading = last_scheduled_reading(session, day, require=index_name)
    price = ((reading or {}).get("prices") or {}).get(index_name)
    if not price or not reading["fair"]:
        return None
    return (price / reading["fair"] - 1) * 100


# -- DIRECTION (SP-D, SP_D_HANDOFF.md section 4) ------------------------------------------------

def direction_snapshot_exists(session, local_day, slot):
    from database.models import DirectionSnapshot

    return session.query(DirectionSnapshot.id).filter(
        DirectionSnapshot.local_date == local_day, DirectionSnapshot.slot == slot).first() is not None


def save_direction_snapshot(session, panel, local_day, slot):
    """Store a computed panel once per Tehran day and slot. Returns the id, or None when
    that slot is already stored (a second run in the same hour)."""
    from datetime import date as _date
    from database.models import DirectionSnapshot

    if direction_snapshot_exists(session, local_day, slot):
        return None
    data = panel.to_json()
    row = DirectionSnapshot(
        local_date=local_day, slot=slot, computed_at=datetime.fromisoformat(panel.computed_at),
        candle_date=_date.fromisoformat(panel.candle_date) if panel.candle_date else None,
        price=panel.price, price_source=panel.price_source, status=panel.status,
        model_version=panel.model_version, stance=(panel.stance or {}).get("label"),
        panel=data, forecasts=data.get("forecasts") or [])
    session.add(row)
    session.commit()
    return row.id


def latest_direction_snapshot(session):
    """The most recently computed stored panel row, or None."""
    from database.models import DirectionSnapshot

    return (session.query(DirectionSnapshot).filter(DirectionSnapshot.status == "OK")
            .order_by(DirectionSnapshot.computed_at.desc()).first())


def pending_direction_snapshots(session):
    """Stored panels whose forecasts are not all resolved yet, oldest first."""
    from database.models import DirectionSnapshot

    return (session.query(DirectionSnapshot)
            .filter(DirectionSnapshot.status == "OK", DirectionSnapshot.resolved_at.is_(None))
            .order_by(DirectionSnapshot.computed_at.asc()).all())


def resolved_direction_snapshots(session):
    """Stored panels with at least one resolved forecast, oldest first."""
    from database.models import DirectionSnapshot

    return (session.query(DirectionSnapshot)
            .filter(DirectionSnapshot.status == "OK", DirectionSnapshot.outcomes.isnot(None))
            .order_by(DirectionSnapshot.computed_at.asc()).all())


def save_direction_outcomes(session, row, outcomes, complete, now):
    """Record a panel's resolved outcomes; `complete` closes it once every forecast is in."""
    row.outcomes = outcomes
    if complete:
        row.resolved_at = now
    session.commit()


# -- PAPER portfolio (SP-D, SP_D_HANDOFF.md section 9) -------------------------------

def ensure_paper_accounts(session, accounts, start_cash, venue, now):
    """The paper accounts by name, creating any that do not exist yet (the first run after
    go-live starts them all together). `accounts`: (name, policy, pushes) tuples."""
    from database.models import PaperAccount

    existing = {a.name for a in session.query(PaperAccount.name).all()}
    for name, policy, pushes in accounts:
        if name not in existing:
            session.add(PaperAccount(name=name, policy=policy, venue=venue, start_cash=start_cash,
                                     started_at=now, pushes=pushes, status="ACTIVE"))
    session.commit()
    return {a.name: a for a in session.query(PaperAccount).all()}


def paper_latest(session, account_id, kinds=None):
    """The account's latest activity row (of `kinds`, when given), or None."""
    from database.models import PaperActivity

    query = session.query(PaperActivity).filter(PaperActivity.account_id == account_id)
    if kinds:
        query = query.filter(PaperActivity.kind.in_(kinds))
    return query.order_by(PaperActivity.id.desc()).first()


def paper_rows_on(session, account_id, local_day, kind):
    from database.models import PaperActivity

    return (session.query(PaperActivity)
            .filter(PaperActivity.account_id == account_id, PaperActivity.local_date == local_day,
                    PaperActivity.kind == kind)
            .order_by(PaperActivity.id.asc()).all())


def paper_value_before(session, account_id, day):
    """The account's last reported value before Tehran day `day`, or None."""
    from database.models import PaperActivity

    row = (session.query(PaperActivity)
           .filter(PaperActivity.account_id == account_id, PaperActivity.kind == "REPORT",
                   PaperActivity.local_date < day)
           .order_by(PaperActivity.local_date.desc(), PaperActivity.id.desc()).first())
    return float(row.value) if row is not None and row.value is not None else None


def save_paper_activity(session, **fields):
    from database.models import PaperActivity

    row = PaperActivity(**fields)
    session.add(row)
    session.commit()
    return row.id

