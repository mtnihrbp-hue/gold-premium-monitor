"""The SERVICE message: a push when a service stops or comes back, and the line Telegram's Status shows
(SP-D, SP_D_HANDOFF.md section 37.15). The wording was previewed to the owner on 2026-10-16 ("go ahead
with the outage notice"): plain words, Tehran time, what still works and what waits.
"""

from datetime import datetime, timedelta

from timeutil import persian_day, to_tehran

TITLE = "<b>GOLDPremium: SERVICE</b>"
QUOTA = "data transfer quota"          # Neon's words when the free plan's monthly transfer is spent


def _at(value, now):
    """ "21:00" on the same Tehran day as `now`, else "21 Mehr, 21:00"."""
    local, today = to_tehran(value), to_tehran(now)
    clock = local.strftime("%H:%M")
    return clock if local.date() == today.date() else f"{persian_day(local.date())}, {clock}"


def _after(start, now):
    """How long it lasted, in words: "after 18 days", "after 3 hours"."""
    hours = (now - start).total_seconds() / 3600
    if hours >= 48:
        return f"after {round(hours / 24)} days"
    if hours >= 2:
        return f"after {round(hours)} hours"
    return "after about an hour"


def _first_of_next_month(now):
    """Neon's monthly allowance resets on the first of the month (UTC)."""
    year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    return datetime(year, month, 1)


def _count(n, one, many):
    return f"{n:,} {one if n == 1 else many}"


def _database_parts(config, mirror_built):
    """What a database outage leaves working, and what it pauses, read from the config: a part the owner parked, or a
    message another replaced, is never named (SP_D_HANDOFF.md 128.9). Returns (working, [(paused, note)])."""
    config = config or {}
    night = bool((config.get("nightly") or {}).get("send"))
    push = bool((config.get("push") or {}).get("deep_discount"))
    buy = bool((config.get("email") or {}).get("send_alerts")) and not mirror_built
    if night:
        working = ["UPDATE", "DIRECTION", "NIGHT", "ANALYZE"]
        paused = [("the GOLD FUNDS and THE ROOM blocks in NIGHT and ANALYZE", 'they show "Unknown tonight"')]
    else:
        working = ["UPDATE", "DIRECTION", "the 21:00 chart"]
        paused = [("ANALYZE", None), ("the room's report", None)]
    if push:
        paused.append(("the discount push", None))
    if buy:
        paused.append(("BUY signals", None))
    return working, paused


def _and(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def build_message(name, change, record, now, kept=None, left=None, mirror_built=False, held_for_review=False,
                  held_kinds=(), config=None):
    """The push for one service's change. `kept` and `left` count the spool's held writes by kind
    ({"reading": n, "news": n}): kept while the database was out of reach, and still to be written.
    `held_for_review`: none is written back by itself; `held_kinds`: these kinds are not (config
    spool.write_back, SP-D sections 70 and 73). `config`: what the owner has switched on, which decides what the
    database notices name."""
    local = to_tehran(now)
    lines = [f"{TITLE} · {persian_day(local.date())}, {local:%H:%M}"]
    since = datetime.fromisoformat(record["since"]) if record.get("since") else now
    if name == "database" and change == "down":
        quota = QUOTA in (record.get("reason") or "")
        lines.append(f"The database is out of reach since {_at(since, now)}"
                     + (" (its free monthly limit)." if quota else "."))
        working, paused = _database_parts(config, mirror_built)
        lines.append("Working: " + ", ".join(working) + ".")
        lines.append("Paused: " + ", ".join(p + (f" ({note})" if note else "") for p, note in paused) + ".")
        lines.append("Prices and news are still collected and kept.")
        if quota:
            lines.append(f"Expected back: {persian_day(to_tehran(_first_of_next_month(now)).date())}.")
    elif name == "database":
        start = datetime.fromisoformat(record["was_since"]) if record.get("was_since") else since
        lines.append(f"The database is back, {_after(start, now)}.")
        kept, left = kept or {}, left or {}
        readings, news = kept.get("reading", 0), kept.get("news", 0)
        if readings or news:
            what = ", ".join(x for x in (_count(readings, "reading", "readings") if readings else "",
                                         _count(news, "news item", "news items") if news else "") if x)
            waiting = sum(left.values())
            if held_for_review:
                lines.append(f"Kept meanwhile: {what}, held for a check before they are written.")
            elif "news" in held_kinds and news:
                if readings:
                    written = left.get("reading", 0)
                    lines.append(f"Kept meanwhile: {_count(readings, 'reading', 'readings')}, "
                                 + ("now written." if not written else f"{written} still being written."))
                lines.append(f"{_count(news, 'news item', 'news items').capitalize()} kept for a check, not written.")
            else:
                lines.append(f"Kept meanwhile, now written: {what}." if not waiting
                             else f"Kept meanwhile: {what}; {_count(waiting, 'more is', 'more are')} still being written.")
        again = _and([p for p, _ in _database_parts(config, mirror_built)[1]])
        lines.append(again[0].upper() + again[1:] + " work again.")
    elif name == "world gold" and change == "down":
        if record.get("reason") == "fallback":
            lines.append(f"World gold has not updated since {_at(since, now)}; its last price is used.")
            lines.append("The world price and the discount may be off until it updates.")
        else:
            lines.append(f"World gold is unavailable since {_at(since, now)}; the discount is not computed.")
    elif name == "world gold":
        start = datetime.fromisoformat(record["was_since"]) if record.get("was_since") else since
        lines.append(f"World gold is updating again, {_after(start, now)}.")
    elif name == "dollar" and change == "down":
        lines.append(f"The dollar rate is unavailable since {_at(since, now)}; the discount is not computed.")
    elif name == "dollar":
        start = datetime.fromisoformat(record["was_since"]) if record.get("was_since") else since
        lines.append(f"The dollar rate is updating again, {_after(start, now)}.")
    elif name == "wallgold" and change == "down":
        lines.append(f"WallGold's price is unavailable since {_at(since, now)}; the discount is not computed.")
    elif name == "wallgold":
        start = datetime.fromisoformat(record["was_since"]) if record.get("was_since") else since
        lines.append(f"WallGold's price is updating again, {_after(start, now)}.")
    elif name == "phone" and change == "down":
        lines.append(f"The data collector in Iran has sent nothing since {_at(since, now)}.")
        lines.append("Not arriving: Daric's price and the gold funds' data.")
        lines.append("The other platforms and prices are not affected.")
    elif name == "phone":
        start = datetime.fromisoformat(record["was_since"]) if record.get("was_since") else since
        lines.append(f"The data collector in Iran is working again, {_after(start, now)}.")
    elif name == "platforms" and change == "down":
        lines.append(f"The where-to-buy list is paused: only {record.get('count', 0)} of {record.get('total', 0)} "
                     f"platforms answered since {_at(since, now)} (it needs three).")
    else:
        start = datetime.fromisoformat(record["was_since"]) if record.get("was_since") else since
        lines.append(f"The where-to-buy list has its platforms again: {record.get('count', 0)} of "
                     f"{record.get('total', 0)}, {_after(start, now)}.")
    return "\n".join(lines)


def status_line(state, now):
    """The line Telegram's Status adds: every service working, or which are not and since when."""
    from analysis.service import down
    out = []
    for name, rec in down(state).items():
        since = _at(datetime.fromisoformat(rec["since"]), now) if rec.get("since") else "now"
        out.append({"database": "the database out of reach", "world gold": "world gold not live",
                    "dollar": "the dollar rate unavailable",
                    "wallgold": "WallGold's price unavailable",
                    "platforms": "too few platforms for the where-to-buy list",
                    "phone": "the data collector in Iran silent"}[name] + f" since {since}")
    return "Service: all working." if not out else "Service: " + "; ".join(out) + "."


def send_service(text):
    from alerts.telegram import _send
    _send(text)
