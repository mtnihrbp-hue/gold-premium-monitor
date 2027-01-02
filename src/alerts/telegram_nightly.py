"""GOLDPremium: NIGHT, the one nightly message (locked by the owner on 2026-11-08; SP_D_HANDOFF.md 105.4, 106.3 and 109).
Formats analysis/nightly and analysis/lens; computes nothing.

The day against our own last reading of the day before (tgju's close when it is missing), the next 3 days, the gold funds' week, the event as the LENS sends it, and the room
as how much. Replaces the PAPER report's text and the LENS; the chart goes as its own photo. /Analyze pulls the same
message with the time of the pull: never recorded, never scored. Persian dates only; the vocabulary of
skills/telegram-product.md. Only <b> and <i>; no bare "<", ">" or "&".
"""

from datetime import date

from alerts.helpers import format_m_tomans_short as _m
from alerts.telegram import _send
from alerts.telegram_lens import FOOTER, _day, _event, _signed, _tomans, _vs
from analysis.paper import REPORT_HOUR
from timeutil import persian_day, to_tehran

TITLE = "<b>GOLDPremium: NIGHT</b>"
MESSAGE_LIMIT = 4000                      # Telegram refuses a message over 4,096 characters
UNKNOWN = "<i>Unknown tonight.</i>"
# the funds' session NIGHT lacked, and the short message that follows it (SP_D_HANDOFF.md 130.11, 130.12; the owner, 2026-12-22)
PENDING = "<i>{}'s session is not published yet; its figures follow in a short message tomorrow morning.</i>"
FOLLOWUP = "<i>{}'s session is included here: it was not published when last night's report went out.</i>"
EARLY = "<i>Early look. Only the 21:00 report is recorded and scored.</i>"
LATER = "<i>These numbers are from now. Only the 21:00 report is recorded and scored.</i>"
# reviewed by the second AI (SP_D_HANDOFF.md 111.5), approved by the owner (115); after the funds, so the ceasefire's
# real-money odds below it are not called past rates
NOTE = "<i>The chances above are historical rates ({}), not tonight's forecast. We are tracking accuracy from 19 Aban.</i>"
# what the sellers' per-head amount against the buyers' says, for this week and for the week before; it measures the
# per-head amounts, not the money (SP_D_HANDOFF.md 126.3, reviewed in four rounds)
NOW_WORDS = {"SELLERS": "above usual, big holders are selling",
             "BUYERS": "near or a little below usual",
             "CROWDED": "well below usual, big buyers came in"}
LAST_WORDS = {"SELLERS": "above usual, big holders were selling",
              "BUYERS": "near or a little below usual",
              "CROWDED": "well below usual, big buyers came in"}


REPORT_AT = REPORT_HOUR               # Tehran: the hour of the recorded report


def _gap_words(value):
    return f"{abs(value):.1f}% {'above' if value > 0 else 'below'}"


def _reading_of(m):
    """'19 Azar, 21:01': the day and the Tehran time of our own reading NOW is read against."""
    return f"{_day(m['ref_date'])}, {to_tehran(m['ref_at']):%H:%M}"


def _discount(d, m):
    if d is None or d.get("now") is None:
        return f"Discount not read ({(d or {}).get('index', 'WallGold')})"
    side = "Premium" if d["now"] > 0 else "Discount"
    line = f"{side} {_gap_words(d['now'])} world price"
    if d.get("then") is not None:
        at = _reading_of(m) if m.get("ref_source") == "reading" else f"the close of {_day(m['ref_date'])}"
        line += f" (was {_gap_words(d['then'])} at {at})"
    return line


def _now(v):
    m = v["market"]
    if not m:
        return ["<b>NOW</b>", "<i>tgju's closes could not be read.</i>"]
    head = (f"our reading of {_reading_of(m)}" if m.get("ref_source") == "reading"     # the words reviewed (SP-D 128.7)
            else f"tgju's close of {_day(m['ref_date'])} (our own reading not available)")
    lines = [f"<b>NOW</b> vs {head}",
             _vs(f"18K {_m(m['price'])} (market, tgju)", m["price_pct"]) if m["price"] else "18K: the platforms could not be read",
             _vs(f"World gold ${m['world']:,.0f}", m["world_pct"]) if m["world"] else "World gold: not read",
             _vs(f"USD/IRR {_tomans(m['usd'])}", m["usd_pct"]) if m["usd"] else "USD/IRR: not read"]
    if m["tether"]:
        lines.append(_vs(f"Tether {_tomans(m['tether'])}", m["tether_pct"]) + (", the highest on record" if m["tether_record"] else ""))
    lines.append(_discount(v.get("discount"), m))
    return lines


def _base_words(base, pull):
    return f"{_m(base)} now" if pull else f"tonight's {_m(base)}"


def _next(v):
    t = v.get("three_day")
    if not t:
        return ["<b>NEXT 3 DAYS</b>", UNKNOWN]
    # the owner, 2027-01-02, R&D's RD_PREDICTION 9.1: the range the last three-day moves made, 8 times in 10; the speed line only when
    # the market is fast. The base is named as it always was, so an /Analyze pull says "now" (SP_D_HANDOFF.md 130.23).
    lines = ["<b>NEXT 3 DAYS</b>",
             f"From {_base_words(t['base'], v.get('pull'))}, 18K usually lands between {_m(t['floor'])} ({_signed(t['floor_pct'])}) "
             f"and {_m(t['high'])} ({_signed(t['high_pct'])}) in 3 days: {t['chance_inside'] // 10} times in 10 since 2018."]
    if t.get("fast") and t.get("chance_inside_fast"):
        lines.append(f"18K is moving faster than usual this week. In weeks like this it stayed inside this range only "
                     f"{t['chance_inside_fast'] // 10} times in 10.")
    if v.get("pull") and v["at"].hour != REPORT_AT:
        # pulled at another hour: the rates were measured from the 21:00 close (SP_D_HANDOFF.md 128.13, 129.8 #11)
        lines.append("The rates are for the 21:00 close.")
    return lines


def _span(first, last):
    """'Sat 9 – Tue 12 Aban', the month once when both days share it."""
    a, b = persian_day(first), persian_day(last)
    if a.split()[1] == b.split()[1]:
        a = a.split()[0]
    return f"{first:%a} {a} – {last:%a} {b}"


def _plain_span(first, last):
    a, b = persian_day(first), persian_day(last)
    if a.split()[1] == b.split()[1]:
        a = a.split()[0]
    return f"{a}–{b}"


def _sessions(n):
    return f"{n} session{'' if n == 1 else 's'}"


def _money(f):
    def amount(rial):
        return f"{abs(rial) / 1e10:,.0f}B"
    line = f"Money: individuals {'put in' if f['net'] >= 0 else 'took out'} {amount(f['net'])} toman"
    usual = f.get("usual_net")
    if usual is None:
        return line
    n = f["n"]
    who = "a usual week" if n == 5 else "a usual first session" if n == 1 else f"the usual first {n} sessions"
    verb = ("brings" if usual >= 0 else "takes") if n in (1, 5) else ("bring" if usual >= 0 else "take")
    return f"{line}; {who} {verb} {amount(usual)} {'in' if usual >= 0 else 'out'}"


def _funds(v):
    f, line = v.get("funds"), v.get("funds_line")
    head = "<b>GOLD FUNDS</b>"
    if not f:
        return [head, UNKNOWN]
    if not f["n"]:
        lines = [f"{head} · no session of this week read yet"]
    else:
        days = f["sessions"]
        span = f"{days[0]:%a} {persian_day(days[0])}" if f["n"] == 1 else _span(days[0], days[-1])
        extra = _sessions(f["n"])
        if f["today_missing"]:
            extra += f"; {f['today']:%A}'s not read yet"
        lines = [f"{head} · this week{'' if f['closed'] else ' so far'}, {span} ({extra})",
                 _money(f)]
        buyers = f"Buyers: {f['buyers']:,.0f} a day"
        lines.append(buyers + (f", {f['buyers_word']}" if f.get("buyers_word") else ""))
        lines.append(f"Per head: sellers {f['sell_head'] / 1e7:,.0f}M toman, buyers {f['buy_head'] / 1e7:,.0f}M")
    if line:
        verb = f"{line['chance']}% to {line['side']} to {_m(line['level'])} ({_signed(line['level_pct'])})"
        lines.append(f"Sellers' per-head amount {f['ratio']:.2f} times the buyers' (typical {f['typical']:.2f} over the "
                     f"past year): {NOW_WORDS[line['zone']]}. "
                     f"Next trade week vs {_base_words(line['base'], v.get('pull'))}: "
                     f"{line['lower']}% to close lower (typical {line['typical_lower']}%); {verb}.")
    else:
        # "it closes Wednesday" only while it has not closed: a closed week can still have no call (under three
        # sessions, or no 3-day line)
        early = "Too early to call this week" + ("" if f["closed"] else " (it closes Wednesday)") + "."
        if f["last_zone"]:
            first, last = f["last_week"]
            early += (f" Last week ({_plain_span(first, last)}), sellers' per-head amount was {f['last_ratio']:.2f} "
                      f"times the buyers' (typical {f['last_typical']:.2f}): {LAST_WORDS[f['last_zone']]}.")
        lines.append(early)
    return lines


def _not_read(days):
    """"Monday's and Tuesday's not read yet": every session of the week that is not in, in the order of the week."""
    names = [f"{d:%A}'s" for d in days]
    return f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else names[0]


def _name_missing(lines, f, days):
    """The header's "; <Day>'s not read yet" for every session in `days` (funds_view's `missing`), in place of the one `_funds`
    prints for today alone: on 12-29 NIGHT said "Tuesday's not read yet" and Monday's was missing too (130.21). A week with no
    session yet has no parenthesis and says so in its own words. Mutates and returns `lines`."""
    head = lines[0].replace(f"; {f['today']:%A}'s not read yet", "")
    if days and head.endswith(")"):
        head = f"{head[:-1]}; {_not_read(days)} not read yet)"
    lines[0] = head
    return lines


def _funds_block(v):
    """The funds' block as NIGHT prints it: `_funds`, with every session of the week not read named in the header, and
    today's, when the bourse traded that day, said once, as the last line, in place of the header's "; <Day>'s not read yet".
    On a closed day `funds_view` has no missing session and `_funds` says nothing of it; when the phone could not say, the
    header keeps "not read yet" and promises nothing (SP_D_HANDOFF.md 130.17, 130.21). (`_funds` itself is frozen under the
    claim funds_week_rates.)"""
    lines, f = _funds(v), v.get("funds")
    if not f:
        return lines
    promised = bool(f.get("today_missing") and f.get("session") == "traded")
    days = [d for d in f.get("missing", ()) if not (promised and d == f["today"])]
    if not f.get("missing"):
        days = [f["today"]] if f.get("today_missing") and not promised else []
    _name_missing(lines, f, days)
    if promised:
        lines.append(PENDING.format(f"{f['today']:%A}"))
    return lines


def build_funds_followup(funds, day):
    """The morning message: one italic line, then the funds' block as NIGHT would have printed it with `day`'s session in.
    No forecast sentence: NIGHT records its forecasts at 21:00 and a morning one would not be recorded. A closed week keeps
    the measured part of its sentence (the per-head amounts and what they say), not the chances."""
    lines = _name_missing(_funds({"funds": funds, "funds_line": None}), funds,
                          [d for d in funds.get("missing", ()) if d != funds["today"]])
    if funds.get("zone") and funds.get("ratio") is not None:
        lines[-1] = (f"Sellers' per-head amount {funds['ratio']:.2f} times the buyers' (typical {funds['typical']:.2f} over the "
                     f"past year): {NOW_WORDS[funds['zone']]}.")
    return "\n".join([FOLLOWUP.format(f"{day:%A}")] + lines)


ROOM_CASH_SHOWN = 1e6                 # rial: 0.1M toman, below which the room is "all in gold"


def _printed(rial):
    """The figure as _m prints it, in M toman, so a sum can be checked on what the reader sees."""
    return float(_m(rial, 1).rstrip("M").replace(",", ""))


def _room(r):
    head = "<b>THE ROOM</b> (PAPER)"
    if not r:
        return [head, UNKNOWN]
    since = f" since {persian_day(date.fromisoformat(r['since']))}" if r.get("since") else ""
    cash = r.get("cash") or 0
    cash_part = cash >= ROOM_CASH_SHOWN
    if r.get("afran"):
        # the gold is the residual of the printed figures (total - Afran - cash), so the line always adds up on
        # what the reader sees; it differs from the true value by at most 0.1M, inside the rounding shown
        shown = _printed(cash) if cash_part else 0.0
        gold = f"{round(_printed(r['total']) - _printed(r['afran']) - shown, 1):,.1f}M toman in gold ({r['grams']} g)"
        money = f"{_m(r['afran'], 1)} in Afran (fixed income)" + (f" and {_m(cash, 1)} cash" if cash_part else "")
        return [head, f"{gold}, {money}{since} · total {_m(r['total'], 1)}"]
    if cash_part:
        # the cash is part of the total (the PAPER row's value = gold + cash): named when it is 0.1M toman or more
        return [head, f"{_m(r['total'], 1)} toman: {r['grams']} g of gold and {_m(cash, 1)} cash"
                      + (f", {since.strip()}" if since else "")]
    return [head, f"{_m(r['total'], 1)} toman, all in gold ({r['grams']} g){since}"]


def _note(v):
    # both records start in 2018: the funds' zone rates from the week of 2018-01-27, their data from 2017-07
    # (measured, RD_DATA_MAP 2.3; the owner, 2026-12-11: "Fix it"; SP_D_HANDOFF.md 126)
    return [NOTE.format("since 2018")] if v.get("three_day") else []


def build_nightly_message(v):
    head = [f"{TITLE} · {persian_day(v['at'].date())}, {v['at']:%H:%M}"]
    if v.get("pull"):
        head.append(EARLY if v["at"].hour < REPORT_AT else LATER)
    blocks = [head, _now(v), _next(v), _funds_block(v), _note(v), _event(v), _room(v.get("room")), [FOOTER]]
    return "\n\n".join("\n".join(b) for b in blocks if b)


def parts(text):
    """The message in pieces Telegram will take, cut between its blocks: a night of many headlines must not be lost."""
    out, current = [], ""
    for block in text.split("\n\n"):
        candidate = f"{current}\n\n{block}" if current else block
        if current and len(candidate) > MESSAGE_LIMIT:
            out.append(current)
            current = block
        else:
            current = candidate
    return out + [current] if current else out


def send_nightly(text):
    """What _send answered for the first part: truthy (the message's id, or True) when Telegram accepted it. When it did not, the rest is not sent: the whole message is sent
    again by whatever tries next, and a lone second part would then arrive twice."""
    pieces = parts(text)
    first = _send(pieces[0]) if pieces else False
    if not first:
        return False
    for part in pieces[1:]:
        _send(part)
    return first
