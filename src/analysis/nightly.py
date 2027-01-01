"""The nightly message, computed (SP_D_HANDOFF.md sections 102.1, 105.4, 106.3 and 109): every number it prints that
the LENS does not. alerts/telegram_nightly.py only formats it. No clock, no network, no database here: main reads
them and passes them in.

- **The 3-day line.** The base is the 18K figure of the message's own NOW line. Its low edge is the 3-day range's
  (98.3): -1.11 x the calm model's daily volatility x the root of 3. The chance of a higher close is the record's long-run
  rate, one figure every night: the funds' zones barely moved it (102.1, 111.2), and a month of the zone's 58% saw 38%
  (113.5). The message says it is a past rate (owner, 2026-12-10: "1-ok"; SP_D_HANDOFF.md 115).
- **The funds' week,** Saturday to Wednesday: money, buyers and each side's ticket from TSETMC's individuals. The zone
  is the week's power (the buyers' ticket over the sellers') ranked in the 52 weeks before: registered in 89ae9f5 for
  the forward test (98.2). Once the week has closed the funds' line gives the record's rates by zone (100.3). They
  are past rates, corrected to tgju's true dates (SP_D_HANDOFF.md 120.1, 124): on those dates the zone's weekly
  verdict is describes only, not a forecast that passed its test.
  Those rates count a daily close at the level within 7 days of the week's last session; issued earlier in the week
  they do not hold (SP_D_HANDOFF.md 111.1).
- **The record:** what the 21:00 message showed is written down before its outcome, and judged on the same NOW line.
"""

import math
import statistics as st
from datetime import timedelta

VERSION = "v1"                            # the funds' week rows
# The 3-day rows are "v2" from 2027-01-01: "to close higher" (60%, a correct long-run rate of 59.6% that says little on a given
# night) is no longer printed, so no longer committed to and no longer recorded (the owner, 2027-01-01; SP_D_HANDOFF.md 130.21).
# The rows already written, "v1", are never rewritten; the floor's record goes on in both.
# "v3" from 2027-01-02: the block prints the range, floor and high (R&D's RD_PREDICTION 9.1: 83.3% of 2,186 days since 2018 inside, 81.6% on
# 2024-2026, 39 of our 49 nights), and the speed of the market; the floor's own 90% is no longer printed (SP_D_HANDOFF.md 130.23).
THREE_DAY_VERSION = "v3"
HORIZON_NIGHTS = 3
Q_LOW, Q_HIGH = -1.11, 1.89               # the 3-day range's edges, in units of the calm daily volatility x root 3
CHANCE_INSIDE = 80                        # printed as "8 times in 10": the range held 83.3% since 2018, 81.6% on 2024-2026 (9.1)
CHANCE_INSIDE_FAST = 70                   # in a fast week it held 75.7% and 71.0% in the two halves, described, not a registered pass
# The market's speed: the root mean square of five daily log returns of 18K (tgju's last five closes to yesterday give four, tonight's
# NOW over yesterday's close the fifth), over the calm sigma, the root mean square not below SPEED_FLOOR sigmas. Fast is the top
# fifth of the training years' speeds (RD_PREDICTION 9.1, rd_dm_next3.py: the cut 1.635198).
SPEED_FLOOR, FAST_AT, SPEED_CLOSES, CLOSE_MAX_AGE_DAYS = 0.2, 1.635198, 5, 4
# Ended the next week lower, and the record's chance of reaching the level the line names (100.3), on production's
# own fetch of tgju with its true dates (SP_D_HANDOFF.md 120.1, 124)
WEEK_RECORD = {"SELLERS": (48, "drop", 23), "BUYERS": (35, "rise", 30), "CROWDED": (39, "drop", 19)}
TYPICAL_LOWER = 41                        # every week (100.3, corrected as above)
TRAIL, MIN_TRAIL = 52, 26                 # the weeks a week's power is ranked in, as research/rd_fund_week_classes.py
MIN_SESSIONS = 3                          # the zones were registered on weeks of 3 sessions or more (98.2, 105.4)
SELLERS_BELOW, BUYERS_BELOW = 40, 80      # the zones' ranks (98.2)
USUAL_LOW, USUAL_HIGH = 20, 80            # the buyers' count against the same sessions of the past year
WEDNESDAY = 2
FRIDAY = 4
SATURDAY = 5
FUND_DAYS = (5, 6, 0, 1, 2)               # Saturday to Wednesday, in date.weekday()


def trading_nights_after(day, nights):
    """The Tehran day `nights` trading nights after `day`: Friday does not count (106.3)."""
    while nights:
        day += timedelta(days=1)
        if day.weekday() != FRIDAY:
            nights -= 1
    return day


def trading_nights_late(due, day):
    """How many trading nights after `due` a forecast is judged on `day`: 0 on its due night, and over a Friday.
    Above 0 the due night had no judging 21:00 run, so the horizon is longer than the one printed (111, F4)."""
    return sum((due + timedelta(days=k)).weekday() != FRIDAY for k in range(1, (day - due).days + 1))


def recent_closes(rows, today):
    """The last SPEED_CLOSES tgju daily closes of 18K before `today` (an ISO string or a date), oldest first, or None: fewer than that,
    a close that is not a number above 0, or a newest close more than CLOSE_MAX_AGE_DAYS before today. Never guessed."""
    today = today.isoformat() if hasattr(today, "isoformat") else str(today)
    got = sorted({str(r["date"]): r.get("close") for r in rows or () if r.get("date") and str(r["date"]) < today}.items())
    got = got[-SPEED_CLOSES:]
    if len(got) < SPEED_CLOSES or any(not isinstance(c, (int, float)) or not math.isfinite(c) or c <= 0 for _, c in got):
        return None                                   # one of the five days has no close: the speed is not guessed from the others
    if (timedelta_days(today, got[-1][0])) > CLOSE_MAX_AGE_DAYS:
        return None
    return [close for _, close in got]


def timedelta_days(later, earlier):
    from datetime import date
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


def speed(closes, tonight, sigma):
    """The market's speed in calm sigmas (see FAST_AT), or None when a close, tonight's price or sigma is missing."""
    if not closes or len(closes) < SPEED_CLOSES or not tonight or not sigma or tonight <= 0 or sigma <= 0:
        return None
    series = list(closes[-SPEED_CLOSES:]) + [tonight]
    if any(not x or x <= 0 or not math.isfinite(x) for x in series):
        return None
    returns = [math.log(series[k] / series[k - 1]) for k in range(1, len(series))]
    rv = math.sqrt(sum(r * r for r in returns) / len(returns))
    return max(rv, SPEED_FLOOR * sigma) / sigma


def three_day_line(base, sigma, zone, closes=None):
    """The line's numbers, or None without a base or the day's volatility. Unrounded: rounded at render. `closes`: recent_closes'
    answer; without it there is no speed and no fast line (`speed`, `fast` and `chance_inside_fast` are None)."""
    if not base or not sigma:
        return None
    root = math.sqrt(3)
    floor, high = base * math.exp(Q_LOW * sigma * root), base * math.exp(Q_HIGH * sigma * root)
    pace = speed(closes, base, sigma)
    fast = None if pace is None else pace >= FAST_AT
    return {"base": base, "sigma": sigma, "zone": zone, "chance_inside": CHANCE_INSIDE,
            "speed": pace, "fast": fast, "chance_inside_fast": CHANCE_INSIDE_FAST if fast else None,
            "floor": floor, "floor_pct": (floor / base - 1) * 100, "high": high, "high_pct": (high / base - 1) * 100}


def week_of(day):
    """The Saturday that opens `day`'s fund week."""
    return day - timedelta(days=(day.weekday() - SATURDAY) % 7)


def _stats(flows, days):
    bv, bc, sv, sc = (sum(flows[d][k] for d in days) for k in range(4))
    if not (bv and bc and sv and sc):
        return None
    return {"net": bv - sv, "buyers": bc / len(days), "buy_head": bv / bc, "sell_head": sv / sc,
            "power": (bv / bc) / (sv / sc)}


def _rank(history, value):
    values = [x for x in history if x is not None and math.isfinite(x)]
    return 100 * sum(x < value for x in values) / len(values) if len(values) >= MIN_TRAIL and value is not None else None


def _zone(rank):
    return None if rank is None else "SELLERS" if rank < SELLERS_BELOW else "BUYERS" if rank < BUYERS_BELOW else "CROWDED"


def _buyers_word(rank):
    return None if rank is None else "more than usual" if rank >= USUAL_HIGH else "fewer than usual" if rank <= USUAL_LOW else "as usual"


SESSION_ANSWERED = 2          # funds whose list had a row of the day, and a count of 0, for the day to be a closed one
MISSING_DAYS = 3              # a session still unread this many days on is not asked again by the phone (iran_node/node.py
                              # NO_SESSION_AFTER_DAYS: "a holiday"), so it is named only inside them (SP_D_HANDOFF.md 130.21)


def session_state(trades, answered, live):
    """Whether the funds' bourse traded today, from the phone's evidence (database.repository.get_session_evidence): "traded"
    when any fund's trade count is above 0 or a fund was seen trading in its session; "closed" when at least SESSION_ANSWERED
    funds had a row of the day in TSETMC's list and every row counted 0 trades and no fund was seen trading; "unknown"
    otherwise. A day absent from the lists is not a 0, and a day the phone did not read is never closed (130.21: on 12-27,
    12-28 and 12-30, trading days, the row was written 0 at 19:00, and 12-29's phone was silent).
    SP_D_HANDOFF.md 130.17: 625 sessions and 81 closed days over 2024-2026 are told apart without a miss."""
    if (live or 0) > 0 or (trades or 0) > 0:
        return "traded"
    if trades is not None and (answered or 0) >= SESSION_ANSWERED:
        return "closed"
    return "unknown"


def funds_view(flows, today, session=None, earlier=None):
    """The funds' block. `flows`: {day: [buy value, buy count, sell value, sell count]} of the individuals. None
    when no week can be read. `session`: session_state's answer for `today` ("traded", "closed", "unknown"; None is unknown). A
    closed day is not a missing one: `today_missing` is false and, on a Wednesday, the week is over. Only on a traded day is
    the missing session one NIGHT promises for tomorrow (alerts/telegram_nightly, analysis/funds_followup). `earlier`:
    {day: the same answer} for the days before today; `missing`: every session of this week not read, today's and the
    MISSING_DAYS - 1 before it, less the days known closed (on 12-29 Monday's was missing too, and only Tuesday's was named)."""
    weeks = {}
    for day in sorted(d for d in flows or () if d <= today):
        weeks.setdefault(week_of(day), []).append(day)
    if not weeks:
        return None
    this_key = week_of(today)
    counted = [w for w in sorted(weeks) if len(weeks[w]) >= MIN_SESSIONS and _stats(flows, weeks[w])]
    past = [w for w in counted if w < this_key]
    if not past:
        return None

    def power_rank(days, before):
        return _rank([_stats(flows, weeks[w])["power"] for w in before[-TRAIL:]], _stats(flows, days)["power"])

    def per_head(days, before):
        """The sellers' per-head amount over the buyers' in `days`, and the middle of that ratio over the weeks the
        zone is ranked in (SP_D_HANDOFF.md 126.3)."""
        def ratio(of):
            stats = _stats(flows, of)
            return stats["sell_head"] / stats["buy_head"]
        return ratio(days), st.median(ratio(weeks[w]) for w in before[-TRAIL:])

    last = past[-1]
    last_zone = _zone(power_rank(weeks[last], past[:-1]))
    history = past[-TRAIL:]
    absent = today.weekday() in FUND_DAYS and today not in weeks.get(this_key, ())
    shut = absent and session == "closed"
    view = {"last_week": (weeks[last][0], weeks[last][-1]), "last_zone": last_zone, "chance_zone": last_zone,
            "today_missing": absent and not shut, "session": session or "unknown", "shut": shut,
            "today": today, "finished": today.weekday() not in FUND_DAYS, "sessions": [], "n": 0, "zone": None}
    view["closed"] = view["finished"] or (today.weekday() == WEDNESDAY and (today in weeks.get(this_key, ()) or shut))
    earlier = earlier or {}
    view["missing"] = [d for d in (today - timedelta(days=k) for k in range(MISSING_DAYS - 1, -1, -1))
                       if d.weekday() in FUND_DAYS and week_of(d) == this_key and d not in weeks.get(this_key, ())
                       and not (shut if d == today else earlier.get(d) == "closed")]
    if last_zone:
        view["last_ratio"], view["last_typical"] = per_head(weeks[last], past[:-1])
    sessions = weeks.get(this_key, [])
    now = _stats(flows, sessions) if sessions else None
    if now is None:
        return view
    n = len(sessions)
    first = [_stats(flows, weeks[w][:n]) for w in history]
    first = [s for s in first if s]
    view.update(now)
    view.update({"sessions": sessions, "n": n,
                 "usual_net": st.mean(s["net"] for s in first) if first else None,
                 "buyers_word": _buyers_word(_rank([s["buyers"] for s in first], now["buyers"]))})
    if view["closed"] and n >= MIN_SESSIONS:   # the record's rates are a whole week's: on the third session 36%, not 46% (111.1)
        view["zone"] = _zone(power_rank(sessions, past))
        if view["zone"]:
            view["ratio"], view["typical"] = per_head(sessions, past)
        if view["finished"]:            # the record's 3-day chance reads the last fund week that has ended (102.1)
            view["chance_zone"] = view["zone"]
    return view


def funds_line(funds, three):
    """The line of a week from its third session, or None: the zone's rates, at the 3-day line's own edges."""
    if not funds or not funds.get("zone") or not three:
        return None
    lower, side, chance = WEEK_RECORD[funds["zone"]]
    level, pct = (three["floor"], three["floor_pct"]) if side == "drop" else (three["high"], three["high_pct"])
    return {"zone": funds["zone"], "lower": lower, "typical_lower": TYPICAL_LOWER, "side": side, "chance": chance,
            "level": level, "level_pct": pct, "base": three["base"]}


def forecast_rows(day, view, recorded_at):
    """The rows the 21:00 message commits to, each ready for repository.save_nightly_forecast."""
    three = view.get("three_day")
    if not three:
        return []
    common = {"local_date": day, "version": VERSION, "recorded_at": recorded_at, "base_price": three["base"]}
    rows = [dict(common, forecaster="three_day", version=THREE_DAY_VERSION, due_date=trading_nights_after(day, HORIZON_NIGHTS),
                 forecast={k: three[k] for k in ("floor", "high", "sigma", "chance_inside", "speed", "fast", "chance_inside_fast")})]
    line = view.get("funds_line")
    if line:
        funds = view["funds"]
        last_session = funds["sessions"][-1]
        rows.append(dict(common, forecaster="funds_week", due_date=last_session + timedelta(days=7),
                         forecast={"zone": line["zone"], "lower": line["lower"], "side": line["side"], "chance": line["chance"],
                                   "level": line["level"], "n": funds["n"], "week": week_of(last_session).isoformat()}))
    return rows


def score(forecaster, base, forecast, price, nights):
    """A due forecast's outcome. `price`: tonight's NOW line; `nights`: {day: the NOW line} from the day after the
    forecast through tonight. Counted on the nightly figures alone, so one series stands at both ends."""
    base = float(base)
    out = {"price": price, "change_pct": (price / base - 1) * 100, "nights": len(nights)}
    if forecaster == "three_day":
        if "chance_inside" in forecast:               # a "v3" row: it committed to the range; the change and the direction are measured, unprinted
            out.update(inside=forecast["floor"] < price < forecast["high"], below=price <= forecast["floor"],
                       above=price >= forecast["high"], higher=price > base)
        else:
            out.update(above_floor=price > forecast["floor"])
        if "chance_higher" in forecast:               # a "v1" row: it committed to the close's direction too
            out.update(higher=price > base)
    elif forecaster == "funds_week":
        seen = list(nights.values()) or [price]
        out.update(lower=price < base, reached=min(seen) <= forecast["level"] if forecast["side"] == "drop"
                   else max(seen) >= forecast["level"])
    return out
