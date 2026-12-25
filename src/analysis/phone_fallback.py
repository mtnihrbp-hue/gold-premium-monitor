"""The owner's phone as production's fallback for tgju's Tether and for etfbaz (owner, 2026-12-22: "tgju and etfbaz go on
the phone as a fallback"; SP_D_HANDOFF.md 130.11, 130.10).

GitHub's runner is refused by tgju now and then (12-20 and 12-21: "crypto-tether-irr not read: HTTPError") and by etfbaz
since 11-10; the phone in Iran reads both in every 15-minute run and inserts them as rows of iran_node_readings
(iran_node/node.py). Production asks for a row only when its own read has failed, and judges it before use:

  tgju_live   the latest Tether tick, `value` in rial, the tick's own time (UTC) in `detail`: used while it is at most
              TICK_MAX_AGE_MINUTES (60) old, the rule of production's own tick (collector/tgju.py);
  tgju_ticks  the day's ticks, saved once after 23:30 Tehran: its last tick stands in for the day's close when tgju's daily
              candle is refused. Two columns of one row are read, never the payload (Neon's transfer cap);
  etfbaz      the landing items under production's own names, the latest of the last hour.

A value more than BAND (10%) from the last known value of its series is refused, not used. Each reader says what it used;
none raises: a failed read is "the phone had nothing", and the message then prints what it printed without it.

  nobitex     the Tether's last trade on Nobitex (USDT/IRT, rial), read by the phone every 15 minutes (SP_D_HANDOFF.md 130.17):
              the last resort when tgju and the phone's copy of tgju both fail (tgju's API answered HTTP 500 to the runner,
              the phone and a workstation alike on 12-23 and 12-24). It is one source at both ends: Nobitex now, within
              NOBITEX_MAX_AGE_MINUTES, against Nobitex at the reference reading's own time, within NOBITEX_NEAR_MINUTES of
              it; never against a tgju close, whose price is another market's. Nobitex stops every night (HTTP 403, about
              23:30 to 11:30 Tehran), so the evening's reading is the one and the morning has none: that is not an error.
"""

from datetime import datetime, time, timedelta

from collector.tgju import TICK_MAX_AGE_MINUTES

TETHER = "crypto-tether-irr"
BAND = 0.10                       # a phone value this far (as a fraction) from the last known one of its series is refused
ETFBAZ_MAX_AGE_MINUTES = 60       # the phone's etfbaz row used for the room inputs is at most this old
ANCHOR_MAX_AGE_DAYS = 10          # an etfbaz close older than this is no longer a last known value to judge against
CLOCK_SLACK_MINUTES = 2           # a tick's own time may be this far ahead of the runner's clock
NOBITEX, NOBITEX_INSTRUMENT = "nobitex", "USDTIRT"
NOBITEX_MAX_AGE_MINUTES = 30      # tonight's Nobitex reading is at most this old (the phone reads every 15 minutes)
NOBITEX_NEAR_MINUTES = 20         # and the reference's is the nearest within this many minutes of the reference reading


def within_band(value, known):
    """Whether `value` is within BAND of `known`; True when there is nothing to judge it against."""
    if not known or known <= 0:
        return True
    return abs(value / known - 1) <= BAND


def pick_tick(rows, now):
    """The newest of `rows` ((instrument, value, detail, observed_at) as the repository returns them) whose own time
    (`detail`, naive UTC) is at most TICK_MAX_AGE_MINUTES before `now` and not ahead of it: {"price", "at"} or None."""
    best = None
    for _instrument, value, detail, _observed in rows:
        try:
            at = datetime.fromisoformat(str(detail))
        except (TypeError, ValueError):
            continue
        if at > now + timedelta(minutes=CLOCK_SLACK_MINUTES) or now - at > timedelta(minutes=TICK_MAX_AGE_MINUTES):
            continue
        if best is None or at > best["at"]:
            best = {"price": float(value), "at": at}
    return best


def pick_latest(rows, now, minutes):
    """The newest of `rows` ((instrument, value, detail, observed_at)) observed at most `minutes` before `now` and not ahead of
    it: {"price", "at"} or None."""
    best = None
    for _instrument, value, _detail, observed in rows:
        if observed > now + timedelta(minutes=CLOCK_SLACK_MINUTES) or now - observed > timedelta(minutes=minutes):
            continue
        if best is None or observed > best["at"]:
            best = {"price": float(value), "at": observed}
    return best


def pick_near(rows, at, minutes):
    """The row of `rows` observed nearest to `at`, at most `minutes` from it either side: {"price", "at"} or None."""
    best = None
    for _instrument, value, _detail, observed in rows:
        gap = abs(observed - at)
        if gap > timedelta(minutes=minutes):
            continue
        if best is None or gap < best[0]:
            best = (gap, {"price": float(value), "at": observed})
    return best[1] if best else None


def judge_etfbaz(values, known, today):
    """Each phone value against the last known one of its series: (kept, refused), `refused` {name: (value, known)}.
    `known` maps a name to (date, close) or None. A last known value older than ANCHOR_MAX_AGE_DAYS before `today` cannot
    judge (a series idle since 11-10 would otherwise refuse the phone for good), and a series with none cannot either: both
    are kept and said by the caller."""
    kept, refused = {}, {}
    for name, value in values.items():
        last = known.get(name)
        if last and (today - last[0]).days <= ANCHOR_MAX_AGE_DAYS and not within_band(value, last[1]):
            refused[name] = (value, last[1])
        else:
            kept[name] = value
    return kept, refused


def latest_by_instrument(rows):
    """The newest value of each instrument among `rows` (oldest first, as the repository returns them)."""
    return {instrument: float(value) for instrument, value, _detail, _observed in rows}


class Phone:
    """The phone's rows as production reads them: each call opens its own session, reads what it needs, closes, and never
    raises. `open_session` is main's `get_session` (the live database: the record mirror holds no phone rows)."""

    def __init__(self, open_session):
        self._open = open_session

    def _ask(self, what, read):
        session = None
        try:
            session = self._open()
            if session is None:
                return None
            return read(session)
        except Exception as e:  # noqa: BLE001 -- the phone had nothing
            lines = str(e).strip().splitlines()
            print(f"PHONE: {what} not read: {type(e).__name__}{': ' + lines[0][:120] if lines else ''}")
            try:
                session.rollback()
            except Exception:  # noqa: BLE001
                pass
            return None
        finally:
            if session is not None:
                session.close()

    def tether_tick(self, now):
        """The latest tgju Tether tick the phone read within TICK_MAX_AGE_MINUTES: {"price", "at"} or None."""
        from database.repository import get_node_values_since

        return self._ask("Tether tick", lambda s: pick_tick(
            get_node_values_since(s, "tgju_live", [TETHER], now - timedelta(minutes=TICK_MAX_AGE_MINUTES + 30)), now))

    def nobitex_now(self, now):
        """Nobitex's latest Tether reading of the last NOBITEX_MAX_AGE_MINUTES: {"price", "at"} or None."""
        from database.repository import get_node_values_since

        return self._ask("Nobitex Tether", lambda s: pick_latest(
            get_node_values_since(s, NOBITEX, [NOBITEX_INSTRUMENT], now - timedelta(minutes=NOBITEX_MAX_AGE_MINUTES + 5),
                                  now + timedelta(minutes=CLOCK_SLACK_MINUTES)), now, NOBITEX_MAX_AGE_MINUTES))

    def nobitex_at(self, at):
        """Nobitex's Tether reading nearest to `at` (naive UTC, the reference reading's time), within NOBITEX_NEAR_MINUTES
        either side: {"price", "at"} or None."""
        from database.repository import get_node_values_since

        margin = timedelta(minutes=NOBITEX_NEAR_MINUTES)
        return self._ask("Nobitex Tether at the reference", lambda s: pick_near(
            get_node_values_since(s, NOBITEX, [NOBITEX_INSTRUMENT], at - margin, at + margin), at, NOBITEX_NEAR_MINUTES))

    def tether_close(self, day):
        """tgju's last Tether tick of Tehran `day` (a date) from the phone's tgju_ticks row, in rial, or None."""
        from database.repository import get_node_ticks_close
        from timeutil import to_utc

        def read(session):
            got = get_node_ticks_close(session, TETHER, day, to_utc(datetime.combine(day, time.min)))
            return got[0] if got else None

        return self._ask("Tether close", read)

    def etfbaz_today(self, now, names, today):
        """The phone's etfbaz values of the last ETFBAZ_MAX_AGE_MINUTES, judged against each series' last stored close:
        (kept, refused, unchecked) or None. `unchecked` names the kept values with no recent last known value."""
        from database.repository import get_last_daily_close, get_node_values_since
        from timeutil import to_utc

        def read(session):
            since = max(now - timedelta(minutes=ETFBAZ_MAX_AGE_MINUTES), to_utc(datetime.combine(today, time.min)))
            values = latest_by_instrument(get_node_values_since(session, "etfbaz", names, since))
            known = {name: get_last_daily_close(session, "etfbaz", name) for name in values}
            kept, refused = judge_etfbaz(values, known, today)
            unchecked = [n for n in kept if not known.get(n) or (today - known[n][0]).days > ANCHOR_MAX_AGE_DAYS]
            return kept, refused, unchecked

        return self._ask("etfbaz items", read)
