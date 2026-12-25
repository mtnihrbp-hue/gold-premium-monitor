"""The gold funds' morning follow-up (SP-D 130.11, 130.12; the owner, 2026-12-22): on a trading day (Saturday to Wednesday)
whose session TSETMC has not published when NIGHT is built, NIGHT says so, and the next morning's first scheduled run sends
the funds' block alone, once, as a short message. While the session is still missing the runs of that morning before 12:00
ask again; at 12:00 the follow-up is given up with a log line. Pure: it reads and writes the state dict it is given and sends
nothing. The state lives in state.json under "funds_followup" (no schema, no new cache file).

    {"day": "2026-12-20", "since": "<UTC>", "sent": false}

Only the dates and the hour are judged, in Tehran time, so the 06:00 and the 07:00 first run both work.
"""

from datetime import date, timedelta

from timeutil import local_date, local_now

KEY = "funds_followup"
GIVE_UP_HOUR = 12             # Tehran: the runs of the next day before this hour try again, the first one from it gives up


def note(state, funds, at):
    """After NIGHT was accepted by Telegram: remember the session it lacked. `funds` is analysis/nightly.funds_view's view,
    `at` the run's UTC time. A trading day whose session is in leaves what there is untouched, and so does a day the bourse was
    closed or one that the phone could not say it traded; a missing one replaces an
    older follow-up (the new night's block holds both sessions). Returns the pending record or None."""
    if state is None or not funds or not funds.get("today_missing") or funds.get("session") != "traded":
        return None          # a closed day, or one the phone could not tell, promises nothing (SP_D_HANDOFF.md 130.17)
    state[KEY] = {"day": funds["today"].isoformat(), "since": at.isoformat(timespec="seconds"), "sent": False}
    return state[KEY]


def step(state, now):
    """What this scheduled run does: ("wait", None), ("try", pending) or ("give_up", pending). A given-up follow-up is
    removed from the state, a sent one stays until the next night replaces it."""
    pending = (state or {}).get(KEY)
    if not pending or pending.get("sent"):
        return "wait", None
    today, session_day = local_date(now), date.fromisoformat(pending["day"])
    if today <= session_day:
        return "wait", None                       # the evening itself: tomorrow morning is the promise
    if today == session_day + timedelta(days=1) and local_now(now).hour < GIVE_UP_HOUR:
        return "try", pending
    state.pop(KEY, None)
    return "give_up", pending


def mark_sent(state, message_id, now):
    """The follow-up went: once, never again."""
    state[KEY].update(sent=True, sent_at=now.isoformat(timespec="seconds"), message_id=message_id if type(message_id) is int else None)
