"""A morning reading can carry the previous day's dollar, so its fair value and every gap measured from it are off
(SP_C_HANDOFF.md 34.3; SP_D_HANDOFF.md 125.2 #5; research/RD_DATA_MAP.md 3d). Such a reading stays stored and is
left out of the pools at read time (owner, 2026-12-11).

The dollar's hours are the signal check's too (analysis/confirmation.py).
"""

from datetime import datetime, time, timedelta

from database.models import MarketSnapshot
from timeutil import local_date, to_tehran, to_utc

DOLLAR_OPEN_HOUR = 11       # Tehran: before it a reading carries yesterday's dollar
DOLLAR_SETTLED_HOUR = 13    # from it an unmoved rate is the day's rate
LOOK_BACK_DAYS = 7          # reaches the day before the window's first day, over a gap in the record


def _still_yesterdays(hour, usd, yesterday):
    """Before 13:00 Tehran and still the rate the day before ended on."""
    return hour < DOLLAR_SETTLED_HOUR and usd == yesterday


def stale_readings(readings):
    """The timestamps of the readings that carry yesterday's dollar on a day whose live dollar is another.

    `readings` is (timestamp, usd) in time order. Yesterday's dollar is the last reading of the day before. The
    day's live dollar is the first reading from 11:00 and before 13:00 that differs from it, else the first from
    13:00. A reading before 13:00 that still equals yesterday's is stale when the live one differs."""
    days = {}
    for timestamp, usd in readings:
        days.setdefault(local_date(timestamp), []).append((to_tehran(timestamp).hour, timestamp, usd))
    stale, yesterday = set(), None
    for day in sorted(days):
        today = days[day]
        if yesterday is not None:
            live = next((usd for hour, _, usd in today
                         if DOLLAR_OPEN_HOUR <= hour < DOLLAR_SETTLED_HOUR and usd != yesterday), None)
            if live is None:
                live = next((usd for hour, _, usd in today if hour >= DOLLAR_SETTLED_HOUR), None)
            if live is not None and live != yesterday:
                stale |= {timestamp for hour, timestamp, usd in today if _still_yesterdays(hour, usd, yesterday)}
        yesterday = today[-1][2]
    return stale


def not_yet_updated(session, at, usd):
    """Whether the reading in hand, taken at `at` (UTC), still carries yesterday's dollar: the test stale_readings
    puts to a stored reading. The day's live dollar is not known yet, so a day the rate never moves reads the same
    until 13:00. False when there is no dollar or no earlier day to compare with."""
    if usd is None:
        return False
    day_start = to_utc(datetime.combine(local_date(at), time.min))
    before = (
        session.query(MarketSnapshot.usd_irr)
        .filter(
            MarketSnapshot.usd_irr.isnot(None),
            MarketSnapshot.timestamp >= day_start - timedelta(days=LOOK_BACK_DAYS),
            MarketSnapshot.timestamp < day_start,
        )
        .order_by(MarketSnapshot.timestamp.desc())
        .first()
    )
    return before is not None and _still_yesterdays(to_tehran(at).hour, float(usd), float(before[0]))


def stale_times(session, window_start, window_end):
    """stale_readings over the stored readings of a window."""
    rows = (
        session.query(MarketSnapshot.timestamp, MarketSnapshot.usd_irr)
        .filter(
            MarketSnapshot.usd_irr.isnot(None),
            MarketSnapshot.timestamp >= window_start - timedelta(days=LOOK_BACK_DAYS),
            MarketSnapshot.timestamp <= window_end,
        )
        .order_by(MarketSnapshot.timestamp.asc())
        .all()
    )
    return stale_readings([(timestamp, float(usd)) for timestamp, usd in rows])
