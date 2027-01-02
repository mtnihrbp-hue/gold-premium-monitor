"""The lens's news (SP_D_HANDOFF.md sections 84-86): the day's headlines from the owner's four channels, and
which of them point toward a strike or toward a deal, picked and translated by the AI model (Groq).

The model only picks and translates. It sees the headlines, never a price; it returns headline numbers and an
English line for each; nothing it writes is a claim of its own:
- a pick must be a headline it was given, at most five a side, none on both sides;
- a translation may carry no number the headline does not carry;
- anything else is dropped, and a reply that cannot be read leaves the news out.

The headline filter is research/label_news_days.py's, copied: that script is frozen while E-9 labels with it
(section 80), and kpi_lens holds the two equal. Never raises: the lens says the news was not read.
"""

import html
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta

import requests

import war

CHANNELS = ("khabarfouri", "betasahm1", "bourse24ir", "bidarbourse")
MAX_HEADLINES = 70
RELEVANT = re.compile(r"دلار|ارز|ریال|بانک مرکزی|فرزین|مرکز مبادله|نرخ|تورم|مذاکر|توافق|تفاهم|آتش‌بس|آتش بس|جنگ|حمله|"
                      r"موشک|تحریم|اسنپ|ماشه|نفت|تنگه|هرمز|ترامپ|عراقچی|آمریکا|اسرائیل|اروپا|آژانس|طلا|سکه|تتر")
MARKS = re.compile(r"[🔺🔹🔸🔻▪️⭕️✅❌📌📊📈📉🔴🟢🟠🟣⚡️🚨‼️❗️◀️↗️↘️💵🏆📺🔍🔝]")
# Qwen 3.8 sorted best on 13 Aban's headlines (SP_D_HANDOFF.md section 99): the same picks in both its rounds, the
# Democrats' war-powers headline toward a deal, no opinion piece toward a strike. Groq refused it once in three for
# capacity, so gpt-oss-120b, the model before it, answers whenever it cannot.
MODELS = ("qwen/qwen3.8-27b", "openai/gpt-oss-120b")
MODEL_OPTIONS = {"qwen/qwen3.8-27b": {"reasoning_format": "hidden"}, "openai/gpt-oss-120b": {"reasoning_effort": "low"}}
MODEL = MODELS[-1]                               # the fallback, as before
URL = "https://api.groq.com/openai/v1/chat/completions"
# Two judges on OpenRouter, both free, vote beside the two on Groq, and a pick stands when at least VOTE_MIN of the four put
# the headline on the same side (the owner, 2026-12-16: the two-judge agreement of 11-04 printed "No headline of 70
# pointed either way" on 12-13 and 12-14, because gpt-oss left out headlines Qwen, Muse and Nemotron all picked;
# SP_D_HANDOFF.md 130.6, the shadow's first three nights). Muse's free variant went (404) on 2026-12-16 and Nemotron 3
# Ultra took its place (2026-12-22), which its provider then refused (404 on 12-24); the decider has its seat since
# 2026-12-25. The free chat model thinks before it answers, so its allowance covers both (24,000 with the thinking capped
# at 10,000: at 12,000 Nemotron thought until the end, 130.6); the free ones are asked once the same way and are given
# FREE_DEADLINE seconds from the start, never longer: one that is late or fails has not answered. Fewer than VOTE_MIN
# answered: the rule of 11-04, as it was.
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
FREE_MODELS = ("nvidia/nemotron-3.5-super-vl:free",)
FREE_TOKENS = 24000
FREE_REASONING = {"max_tokens": 10000}
# The call's options a free chat model is given beyond the shared ones (temperature 0, FREE_TOKENS): its reasoning cap, unless
# the table says another. Nemotron 3 Ultra's provider (Nvidia) rejected the cap, which OpenRouter maps to `reasoning_budget`
# (HTTP 400 "Unsupported parameter(s)", 2026-12-22), and was asked without it: the table is how a model like it is told.
FREE_OPTIONS = {}
FREE_DEFAULT_OPTIONS = {"reasoning": FREE_REASONING}
# 240 seconds since 2026-12-22 (was 150): Nemotron 3.5 Super has taken 95-180 s, and NIGHT can go out a few minutes later.
FREE_DEADLINE = 240
FREE_RETRIES, FREE_WAIT = 2, 20         # a 429 or 503: asked again twice, 20 seconds apart, inside the deadline
VOTE_MIN = 3
# whose English line a kept pick carries: the first that picked it. gpt-oss, Qwen, Nemotron 3.5 Super. The decider writes no
# text, so it votes (VOTERS) and is never a source of a line, a gold pick or the sum-up (the owner, 2026-12-25).
LINE_ORDER = (MODELS[1], MODELS[0]) + FREE_MODELS
# The fourth judge, in the seat of Nemotron 3 Ultra (HTTP 404 from its provider on 12-24, uptime 0; SP_D_HANDOFF.md 130.16):
# Perplexity's decider, free on OpenRouter, which answers on another endpoint (Decisions) with a label and the probabilities
# of each label for every headline, and no text. 11 of 12 shadow nights tested: of 35 headlines that all, or all but one, of
# a night's judges picked it chose the same side for 31 and the opposite for 2. A headline it labels strike or deal is a vote
# for that side; of those it votes for its DECIDER_TOP most probable a side, the cap the other judges have (the replay of the
# stored nights also gave every headline it labels: SP_D_HANDOFF.md 130.17).
DECIDER = "perplexity/pplx-decider-v1.3:free"
DECISIONS = "https://openrouter.ai/api/v1/decisions"
DECIDER_TOP = 5                          # PER_SIDE, which is defined below
# A 429 or 503 (on 12-25 at 21:00 OpenRouter refused twice, 10 s apart, and the shadow's call minutes later was answered in
# 2.2 s: SP_D_HANDOFF.md 130.18) is asked again inside the deadline NIGHT already waits for Nemotron 3.5 Super. At most
# DECIDER_TRIES requests in all (the free account allows 20 a minute and 50 a day, shared by NIGHT, the shadow's two runs and
# the probes; whether a refused call counts against the 50 is not verified), DECIDER_WAIT seconds apart: 30, so that a
# per-minute window is likely to have moved on between two tries and the four tries span about 90 s of the 240. A Retry-After
# longer than that is honoured. A wait that would leave less than DECIDER_MIN_LEFT seconds before the deadline is not begun.
# A reply that says the day's quota is spent ends it at once (DECIDER_DAY_WORDS, lower case).
DECIDER_TRIES, DECIDER_WAIT, DECIDER_MIN_LEFT = 4, 30, 10
DECIDER_DAY_WORDS = ("per-day", "per day", "daily", "a day", "per_day", "day's")
DECIDER_ABOUT = "Numbered headlines from Iranian news channels (Persian), from the last day."
# The scope (the owner, 2026-12-31 and 2027-01-01; SP_D_HANDOFF.md 130.20-21): only a US or Israeli strike on Iran, or a deal
# between the US or Israel and Iran. On 12-30 "Aizenkot: Ready to talk to Syria" and "Damascus and Tel Aviv ready to resume
# talks" stood under "Toward a deal" and on 12-27 a strike in Lebanon stood under strike. One text for all four judges:
# SYSTEM (Groq's two and Nemotron) and the decider's criteria are built from these three.
SCOPE_STRIKE = "a US or Israeli strike on Iran, or the war with Iran resuming"
SCOPE_DEAL = "talks, a deal or de-escalation between the US or Israel and Iran"
SCOPE_NEITHER = ("Another country's war or talks (Lebanon, Syria, Gaza, Iraq, Yemen, Ukraine and the rest) is neither, whoever it "
                 "involves, unless the headline itself is about a strike on Iran or a deal with Iran.")
PROMPT_VERSION = 3       # 1: the prompts of 2026-12-25 and before; 2: the scope above and the sum-up's limits (2027-01-01);
                         # 3: up to five a side and the sum-up told as a friend would (the owner, 2027-01-02)
DECIDER_CRITERIA = {
    "strike": f"The headline reports a step that makes {SCOPE_STRIKE} MORE likely: military "
              "moves and deployments, threats and ultimatums, talks failing or broken off, attacks, sanctions snapping back.",
    "deal": f"The headline reports a step that makes {SCOPE_DEAL} more likely, or a strike on Iran LESS likely: talks "
            "under way, mediation, offers, a ceasefire kept, a vote, court, public opposition or ally that limits a war.",
    "neither": f"Commentary with no step either way, prices and markets alone, domestic news, or unsure. {SCOPE_NEITHER}"}
VOTERS = LINE_ORDER + (DECIDER,)
PER_SIDE = 5             # a ceiling (the owner, 2027-01-02: "you can add up to 5 from each side"): a pick still needs 3 votes of 4,
                         # which is the filter; the prompt does not ask for fewer (measured 2027-01-02: 13 kept on six nights
                         # against 14 for prompt 2 while it did, SP_D_HANDOFF.md 130.23)
READ_CHARS = 280         # the sum-up's length in the prompts; READ_LIMIT below is the bound that drops it
# How the sum-up is told (the owner, 2027-01-02: "be more human toned"), one text for SYSTEM and SUM_UP. @LINE@ is "headline" in
# SYSTEM and "line" in SUM_UP. The rules are the same as before: only what the printed lines say.
READ_HOW = """Tell it as a well-informed friend would tell you the evening's news: two to four short, plain sentences, at most
@CHARS@ characters in all. Say who did what, in the order of the @LINE@s. If the sentences already make the lean clear, stop there; if
you say which way it leans (toward a strike, toward a deal, or both), say it as one full sentence with a subject and a verb, never as
a fragment tacked on at the end. Only what the @LINE@s say: no number, name or claim that is not in them, no advice, nothing about prices or markets, and no
@LINE@ called a strong, major or significant move. Start with the news itself. Never write "the @LINE@s show", "the reports signal",
"mixed signals", "indicating", "diplomatic outreach", "suggests" or "hints". Never use the word "should": report a @LINE@ that
says someone should do something with "urges", "calls for" or "wants"."""
READ_HOW = READ_HOW.replace("@CHARS@", str(READ_CHARS))
READ_EXAMPLE = """An invented example, for the tone only; its names and facts belong to no real night and are never to be used:
- Freedonia's navy says it will escort tankers through the strait
- Ruritania's envoy says the talks restart next week
{"read": "Freedonia says its navy will escort tankers through the strait. Ruritania's envoy says the talks restart next week. Taken together, one step points toward a strike and one toward a deal."}"""
# Wartime (the owner, 2027-01-02; src/war.py, config lens.war): the two directions are "a longer war" and "a ceasefire or deal". The
# judges' definitions (SCOPE_*, DECIDER_CRITERIA, the sides of SYSTEM) are not changed: that would need a measurement.
READ_HOW_PEACE, READ_EXAMPLE_PEACE = READ_HOW, READ_EXAMPLE
READ_HOW_WAR = READ_HOW.replace("(toward a strike, toward a deal, or both)", "(toward a longer war, toward a ceasefire or deal, or both)")
READ_EXAMPLE_WAR = READ_EXAMPLE.replace("one step points toward a strike and one toward a deal.",
                                        "one step points toward a longer war and one toward a ceasefire or deal.")
assert READ_HOW_WAR != READ_HOW and READ_EXAMPLE_WAR != READ_EXAMPLE
READ_HOW, READ_EXAMPLE = (READ_HOW_WAR, READ_EXAMPLE_WAR) if war.on() else (READ_HOW_PEACE, READ_EXAMPLE_PEACE)
# One headline alone (the master, 2027-01-02: the sum-up repeated the only headline word for word; both reviewers: print the line alone):
# no model call and no "In short": the headline stands by itself.
def _lone(sides):
    """True when exactly one strike or deal line is printed."""
    return sum(len(sides.get(side) or ()) for side in ("strike", "deal")) == 1


# The model copies a word from its input, so the input of the sum-up call says "is urged to" where a printed line says "should" (the
# master, 2027-01-02); the printed line itself is never changed, and the checks below still read the printed lines. A line that starts
# with "Should" is left as it is and is dropped as before.
SHOULD_NOT = re.compile(r"(?<=\S)\s+(?:should\s+not|shouldn't|shouldn\u2019t)\b", re.I)
SHOULD = re.compile(r"(?<=\S)\s+should\b", re.I)


# Wartime only (the master, 2027-01-02): the model copies "major" from "US and Israel launch major strikes on Iran" and STRONG then drops
# its sum-up, so the input of the sum-up call loses the intensifier where it directly describes a military noun ("Iran is serious
# about talks" stays whole). STRONG itself is unchanged: the model's own "major" is still dropped. The printed line is never changed.
_INTENSE = r"(?:major|massive|huge|significant|serious|strong|sharp|dramatic|decisive)"
_BETWEEN = (r"(?:(?:new|joint|air|missile|naval|ground|aerial|military|coordinated|combined|fresh|further|first|second|initial|"
            r"US|Israeli|American|Iranian)\s+)")
_MILITARY = r"(?:strikes?|attacks?|waves?|blasts?|explosions?|assaults?|offensives?|operations?|barrages?|bombings?|raids?|combat)"
WAR_INTENSE = re.compile(rf"(?:\b(?P<art>an?)\s+)?\b(?P<adj>{_INTENSE})\s+(?P<rest>{_BETWEEN}{{0,2}}{_MILITARY})\b", re.I)


def _plain_intensity(m):
    rest, art = m.group("rest"), m.group("art")
    if art:
        vowel = rest[0].lower() in "aeiou" and not rest.lower().startswith("us ")
        new = "an" if vowel else "a"
        return f"{new.capitalize() if art[0].isupper() else new} {rest}"
    return rest[0].upper() + rest[1:] if m.group("adj")[0].isupper() else rest


def _sum_input(lines):
    """What the sum-up call is given: the printed lines, a "should" after a word turned into "is urged to", and in wartime an
    intensifier taken off a military noun."""
    out = [SHOULD.sub(" is urged to", SHOULD_NOT.sub(" is urged not to", en)) for en in lines]
    if war.on():
        out = [WAR_INTENSE.sub(_plain_intensity, en) for en in out]
    return "\n".join("- " + en for en in out)


GOLD_PICKS = 2           # headlines about gold itself (the owner, 2026-11-04; SP_D_HANDOFF.md section 100)
# The translation rules as tested on 9 Aban, three rounds against the first prompt on one headline list
# (SP_D_HANDOFF.md section 87): the first dropped "Axios" in 3 of 3 and a threat's "if" in 2 of 3.
SYSTEM = """You read numbered headlines from Iranian news channels (Persian), from the last day. You never see
prices. Pick the headlines that point toward @STRIKE@ ("strike"),
and those that point toward @DEAL@ ("deal"): up to 5 a side, and only those that clearly qualify; none on both sides; a side may
be empty.
Each side, exactly:
- "strike": a step that makes @STRIKE@ MORE likely: military moves and
  deployments, threats and ultimatums, talks failing or broken off, attacks, sanctions snapping back.
- "deal": a step that makes @DEAL@ more likely, or a strike on Iran LESS likely: talks under way,
  mediation, offers, a ceasefire kept, and limits on a war: a vote, a court, public opposition, an election that
  weakens a hawk, an ally refusing to join.
- Neither: commentary with no step either way, prices and markets alone, domestic news. @NEITHER@
A headline that carries both steps goes to the side of its main step. When unsure, leave it out.
Translate each pick as a news editor would, into one plain English line of at most 90 characters:
- the meaning, not word for word: an idiom becomes the English term ("پل هوایی" is an airlift, "مذاکرات فشرده"
  are intensive talks);
- who says it stays: a headline that opens with a source opens with that source in English ("Axios:",
  "Foreign Policy:"); an outlet you cannot name with certainty is transliterated, never replaced by another;
- a condition stays a condition, a claim stays a claim;
- nothing that is not in the headline: no number, name or claim of your own.
Pick also, in "gold", at most 2 headlines about gold itself, in Iran (18K, the coin, the gold funds) or in the world, that
report a move or a fact, never a forecast; none of them on another side. Translated by the same rules; may be empty.
Then sum up the strike and deal picks in "read". @READ@ Empty when nothing was picked.
Answer with JSON only: {"strike": [{"id": <number>, "en": "<line>", "why": "<at most 12 words>"}],
"deal": [{"id": <number>, "en": "<line>", "why": "<at most 12 words>"}], "gold": [{"id": <number>, "en": "<line>"}],
"read": "<sentences>"}"""
SYSTEM_TEMPLATE = SYSTEM
SYSTEM_PEACE, SYSTEM_WAR = (SYSTEM_TEMPLATE.replace("@STRIKE@", SCOPE_STRIKE).replace("@DEAL@", SCOPE_DEAL).replace("@NEITHER@", SCOPE_NEITHER)
                            .replace("@READ@", how.replace("@LINE@", "headline")) for how in (READ_HOW_PEACE, READ_HOW_WAR))
SYSTEM = SYSTEM_WAR if war.on() else SYSTEM_PEACE
# The sides' definitions as tested on 13 Aban (SP_D_HANDOFF.md section 98), three rounds each on 70 headlines: without
# them the model put opinion pieces against a war toward a strike in 5 of 6 rounds; with them it left them out, and
# picked the same four in all three rounds. "why" is asked for the pick's discipline and is not shown.
# The read's limits (SP_D_HANDOFF.md section 97): the owner asked for the AI's conclusion on the event block; it
# may sum up the picks and nothing else, so a number they do not carry or a word of advice drops it.
READ_LIMIT = 300
ADVICE = re.compile(r"\b(buy|sell|invest|price|prices|market|markets|should|recommend|forecast)\w*", re.I)
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def headline(text):
    """A post's first line as the labelling reads it, or None when it is too short or off the topics."""
    head = " ".join(MARKS.sub("", (text or "").strip().split("\n")[0]).split())[:140]
    return head if len(head) >= 15 and RELEVANT.search(head) else None


# What the model reads: the whole first line, up to LINE_LIMIT. A Persian sentence ends on its verb and its negation,
# so the labelling's 140-character cut can turn "no sign of progress is seen" into "a sign of progr..." (SP_D_HANDOFF.md
# section 99). The selection stays the labelling's (`headline`, kpi_lens.test_03).
LINE_LIMIT = 300


def full_line(text):
    return " ".join(MARKS.sub("", (text or "").strip().split("\n")[0]).split())[:LINE_LIMIT]


def day_headlines(now=None, hours=24, fetch=None):
    """The last `hours` of the four channels' headlines, deduplicated, newest first, at most MAX_HEADLINES."""
    if fetch is None:
        from collector.news.telegram_channels import fetch_since as fetch
    since = (now or datetime.utcnow()) - timedelta(hours=hours)
    seen, out = set(), []
    for channel in CHANNELS:
        try:
            posts = fetch(channel, since, max_pages=15)
        except Exception as e:  # noqa: BLE001 -- one channel failing never stops the others
            print(f"LENS NEWS: {channel} not read: {type(e).__name__}")
            continue
        for p in posts:
            head = headline(p["text"])
            key = re.sub(r"\W", "", head or "")[:60]
            if head and key not in seen:
                seen.add(key)
                out.append((p["at"], full_line(p["text"])))
    return [h for _, h in sorted(out, reverse=True)][:MAX_HEADLINES]


def _numbers(text):
    return set(re.findall(r"\d+", re.sub(r"(?<=\d)[,.٬٫](?=\d)", "", (text or "").translate(DIGITS))))


def validate(reply, heads):
    """The model's picks that hold, as {"strike": [(headline, english)], "deal": [...]}; None when unreadable."""
    if not isinstance(reply, dict):
        return None
    out, used = {}, set()
    for side in ("strike", "deal", "gold"):
        picks = reply.get(side) if isinstance(reply.get(side), list) else []
        kept = []
        for p in picks:
            try:
                k, en = int(p["id"]), " ".join(str(p["en"]).split())
            except (KeyError, TypeError, ValueError):
                continue
            if not 1 <= k <= len(heads) or k in used or not 8 <= len(en) <= 120 or len(kept) == (GOLD_PICKS if side == "gold" else PER_SIDE):
                continue
            if not _numbers(en) <= _numbers(heads[k - 1]):       # a number the headline does not carry
                continue
            used.add(k)
            kept.append((heads[k - 1], html.escape(en, quote=False)))
        out[side] = kept
    out["read"] = None if _lone(out) else _read(reply.get("read"), [h for side in ("strike", "deal") for h, _ in out[side]],
                                                [en for side in ("strike", "deal") for _, en in out[side]])
    return out


STRONG = re.compile(r"\b(strong|strongly|stronger|strongest|significant|significantly|major|sharp|sharply|dramatic|dramatically|"
                    r"decisive|decisively|massive|huge|serious|seriously)\b", re.I)
NAME = re.compile(r"\b[A-Z][A-Za-z\-]*")
SCOPE_NAMES = {"iran", "iranian", "iranians", "us", "american", "americans", "israel", "israeli", "israelis"}   # what the scope names
ABBREVIATIONS = re.compile(r"\b(U)\.(S|N|K)\.(?:(A)\.)?")                        # U.S., U.S.A., U.N., U.K. read as US, USA, UN, UK


def _names(text, skip_first=False):
    """The capitalised words of `text` (lower case, without a possessive), the first word of each sentence apart when
    `skip_first`: a sentence's first word is capitalised whatever it is."""
    out = set()
    text = ABBREVIATIONS.sub(lambda m: "".join(g for g in m.groups() if g), " ".join(str(text or "").split()))
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        for i, m in enumerate(NAME.finditer(sentence)):
            if not (skip_first and m.start() == 0):
                out.add(m.group(0).lower().rstrip("-"))
    return out


# The first word of a sentence is capitalised whatever it is, so _names leaves it out; in a sum-up told as a friend would, the first word is
# often the name (2027-01-02), and the invented example's "Freedonia" would have passed there. A first word is allowed when it is a
# word of the printed lines, a name of the scope or one of these.
FUNCTION_WORDS = frozenset("""the a an one two three four five both all some many most it its this that these those there here so and but or
while as when after before now then also meanwhile still yet not no each either neither another other more less overall together
on in at to of for from with by if what who which how why where tonight today yesterday tomorrow
mixed toward towards talks strike strikes deal deals war tension tensions pressure news quiet nothing ceasefire sanctions threat threats
attack attacks warning warnings
he she they we you i his her their our him them us""".split())     # pronouns carry no fact: "He adds ..." opened a measured sum-up (2027-01-02)
WAR_FUNCTION_WORDS = frozenset(["taken", "longer"])      # "Taken together, ... a longer war": the wartime example's own words
FIRST_WORD = re.compile(r"(?:^|(?<=[.!?])\s+)([A-Za-z][A-Za-z'’\-]*)")


def _first_words_unknown(text, lines):
    """The first words of the sentences of `text` that are neither a word of the printed lines, a name of the scope nor a function word."""
    known = {w.lower() for l in lines for w in re.findall(r"[A-Za-z]+", ABBREVIATIONS.sub(lambda m: "".join(g for g in m.groups() if g), l))}
    known |= SCOPE_NAMES | FUNCTION_WORDS | (WAR_FUNCTION_WORDS if war.on() else frozenset())
    return {w.lower() for w in FIRST_WORD.findall(ABBREVIATIONS.sub(lambda m: "".join(g for g in m.groups() if g), text))
            if re.sub(r"['’]s$", "", w.lower()).rstrip("-") not in known}


def _drop_rule(text, picked, lines=None):
    """The name of the first rule that drops the sum-up `text`, or None: none picked, empty, length, advice, strong, number, name,
    first_word (and, when the printed `lines` are given, a name or a first word the printed lines do not carry)."""
    if not picked:
        return "none_picked"
    if not text:
        return "empty"
    if not 20 <= len(text) <= READ_LIMIT:
        return "length"
    if ADVICE.search(text):
        return "advice"
    if STRONG.search(text):
        return "strong"
    if not _numbers(text) <= set().union(*(_numbers(h) for h in picked)):
        return "number"
    if lines is not None and not _names(text, skip_first=True) <= (_names(" ".join(lines)) | SCOPE_NAMES
                                                                  | {w.lower() for l in lines for w in re.findall(r"[A-Za-z]+", ABBREVIATIONS.sub(lambda m: "".join(g for g in m.groups() if g), l))}):
        return "name"
    if lines is not None and _first_words_unknown(text, lines):
        return "first_word"
    return None


def _read(text, picked, lines=None, log=False):
    """The model's sum-up of its picks, or None: none picked, too long, a number the picks do not carry, advice, a line called a
    strong or major move, and (when the printed `lines` are given) a name the printed lines do not carry: "In short" says
    only what the printed headlines say (SP_D_HANDOFF.md 130.21). With `log`, a dropped sum-up prints one line with the rule's
    name and never any text (2027-01-02: a silent night could not be explained from the log)."""
    text = " ".join(str(text or "").split())
    rule = _drop_rule(text, picked, lines)
    if rule:
        if log and picked:
            print(f"LENS NEWS: the sum-up was dropped ({rule})")
        return None
    return html.escape(text, quote=False)


SUM_UP_PEACE = ("You read a few English news lines, sorted toward a US or Israeli strike on Iran or toward a deal with Iran. Sum them up in "
                '"read". ' + READ_HOW_PEACE.replace("@LINE@", "line") + "\n" + READ_EXAMPLE_PEACE + '\nAnswer with JSON only: {"read": "<sentences>"}')
SUM_UP_WAR = ("You read a few English news lines, sorted toward a longer war with Iran or toward a ceasefire or deal with Iran. Sum them up in "
              '"read". ' + READ_HOW_WAR.replace("@LINE@", "line") + "\n" + READ_EXAMPLE_WAR + '\nAnswer with JSON only: {"read": "<sentences>"}')
SUM_UP = SUM_UP_WAR if war.on() else SUM_UP_PEACE


def _ask(post, key, model, system, content, max_tokens=2500):
    """One model's JSON reply, or None: asked again once after a per-minute 429, never after the day's quota is spent."""
    body = {"model": model, "temperature": 0, "max_completion_tokens": max_tokens, **MODEL_OPTIONS.get(model, {}),
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
    for attempt in range(2):
        try:
            r = post(URL, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=90)
            if r.status_code == 429 and attempt == 0 and "per day" not in r.text.lower():
                time.sleep(min(float(r.headers.get("retry-after", 20)), 30) + 1)
                continue
            r.raise_for_status()
            return json.loads(r.json()["choices"][0]["message"]["content"])
        except Exception as e:  # noqa: BLE001 -- the other judge, then the lens says the news was not read
            print(f"LENS NEWS: {model} did not answer: {type(e).__name__}: {str(e)[:120]}")
            return None
    return None


def agree(qwen, gptoss):
    """The two judges' picks combined (the owner, 2026-11-04; SP_D_HANDOFF.md section 101): a strike or deal pick
    stands when both put its headline on the same side, in gpt-oss's line, which dropped less; gold, the headlines
    both took first, then Qwen's, in Qwen's line, which picked better. Where they disagree it is left out."""
    side_of = lambda got: {h: (side, en) for side in ("strike", "deal") for h, en in got[side]}
    a, b = side_of(qwen), side_of(gptoss)
    out = _once({side: [(h, en) for h, en in gptoss[side] if a.get(h, (None,))[0] == side] for side in ("strike", "deal")})
    both = {h for h, _ in gptoss["gold"]}
    gold = [(h, en) for h, en in qwen["gold"] if h in both] + [(h, en) for h, en in qwen["gold"] if h not in both]
    out["gold"] = gold[:GOLD_PICKS]
    return out


def parse_reply(text):
    """The JSON object in a model's reply (a free model may fence it or speak first), or None."""
    try:
        reply = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except (ValueError, AttributeError, TypeError):
        return None
    return reply if isinstance(reply, dict) else None


def ask_free(post, key, model, system, content, until=None, sleep=time.sleep):
    """A free OpenRouter model's JSON reply, or None. A 429 or 503 is asked again twice, 20 seconds apart, and never past
    `until` (a time.monotonic() value): a call that cannot finish by then is not made. Never raises."""
    body = {"model": model, "temperature": 0, "max_tokens": FREE_TOKENS, **FREE_OPTIONS.get(model, FREE_DEFAULT_OPTIONS),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
    for attempt in range(1 + FREE_RETRIES):
        try:
            left = FREE_DEADLINE if until is None else until - time.monotonic()
            if left <= 0:
                print(f"LENS NEWS: {model} had no time left")
                return None
            r = post(OPENROUTER, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=(10, left))
            if r.status_code in (429, 503) and attempt < FREE_RETRIES:
                sleep(FREE_WAIT)
                continue
            r.raise_for_status()
            return parse_reply(r.json()["choices"][0]["message"].get("content") or "")
        except Exception as e:  # noqa: BLE001 -- not answered
            print(f"LENS NEWS: {model} did not answer: {type(e).__name__}: {str(e)[:120]}")
            return None
    return None


def decider_body(heads, about=None):
    """The Decisions request: every headline a `choice` question among strike, deal and neither."""
    return {"model": DECIDER, "state": {"about": about or DECIDER_ABOUT, "headlines": {f"h{i}": h for i, h in enumerate(heads, 1)}},
            "questions": {f"h{i}": {"type": "choice", "instructions": f"Which way does headline h{i} point?",
                                    "criteria": DECIDER_CRITERIA} for i in range(1, len(heads) + 1)}}


def decider_picks(answers, heads, top=None):
    """The decider's votes from its answers, as {"strike": [(headline, "")], "deal": [...], "gold": []}, or None when it
    labelled nothing readable. A headline labelled strike or deal is a vote for that side: the `top` most probable of
    each side (DECIDER_TOP by default; len(heads) for every headline it labels), ties in the listing's order."""
    top = DECIDER_TOP if top is None else top
    if not isinstance(answers, dict) or not answers:
        return None
    rows = {"strike": [], "deal": []}
    for i, head in enumerate(heads, start=1):
        a = answers.get(f"h{i}")
        if not isinstance(a, dict) or a.get("choice") not in rows:
            continue
        try:
            p = float((a.get("probabilities") or {}).get(a["choice"], 0.0))
        except (TypeError, ValueError):
            p = 0.0
        rows[a["choice"]].append((-p, i, head))
    return {"strike": [(h, "") for _, _, h in sorted(rows["strike"])[:top]],
            "deal": [(h, "") for _, _, h in sorted(rows["deal"])[:top]], "gold": []}


def _refusal(r, key):
    """A refused call's reply as one short line for the log: its body, whitespace joined, 160 characters, the key never in
    it. No header is ever logged."""
    text = " ".join(str(getattr(r, "text", "") or "").split())
    return text.replace(key, "***")[:160] if key and len(key) >= 8 else text[:160]


def _retry_after(r):
    """The Retry-After header in seconds, or None when it is absent or not a number (an HTTP date is not read)."""
    try:
        seconds = float((getattr(r, "headers", None) or {}).get("Retry-After"))
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def ask_decider(post, key, heads, until=None, sleep=time.sleep, about=None, clock=time.monotonic):
    """The decider's votes (decider_picks), or None. One call for all the headlines. A 429 or 503 is asked again,
    DECIDER_WAIT seconds on (the Retry-After header when it asks for longer), at most DECIDER_TRIES requests in all, and never
    past `until` (a time.monotonic() value; a wait that would leave under DECIDER_MIN_LEFT seconds before it is not begun,
    nor one that Retry-After makes longer than the time left). A reply that says the day's quota is spent ends it at once.
    Each refusal is logged with its status, its try and a short piece of the reply's body. Any other error ends it as before.
    Never raises."""
    body = decider_body(heads, about)
    until = clock() + FREE_DEADLINE if until is None else until
    for attempt in range(1, DECIDER_TRIES + 1):
        try:
            left = until - clock()
            if left <= 0:
                print(f"LENS NEWS: {DECIDER} had no time left")
                return None
            r = post(DECISIONS, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=(10, left))
            if r.status_code in (429, 503):
                piece = _refusal(r, key)
                print(f"LENS NEWS: {DECIDER} refused: HTTP {r.status_code}, try {attempt} of {DECIDER_TRIES}: {piece!r}")
                if r.status_code == 429 and any(w in piece.lower() for w in DECIDER_DAY_WORDS):
                    print(f"LENS NEWS: {DECIDER}'s quota for the day is spent; not asked again")
                    return None
                if attempt == DECIDER_TRIES:
                    return None
                wait = max(DECIDER_WAIT, _retry_after(r) or 0.0)
                if clock() + wait + DECIDER_MIN_LEFT > until:
                    print(f"LENS NEWS: {DECIDER}: a wait of {wait:.0f} s does not fit in the {until - clock():.0f} s left; not asked again")
                    return None
                sleep(wait)
                continue
            r.raise_for_status()
            return decider_picks(r.json().get("answers"), heads)
        except Exception as e:  # noqa: BLE001 -- not answered
            print(f"LENS NEWS: {DECIDER} did not answer: {type(e).__name__}: {str(e)[:120]}")
            return None
    return None


def _decider_judge(post, key, heads, until, sleep, results, about=None):
    try:
        got = ask_decider(post, key, heads, until, sleep, about)
        if got is not None:
            results[DECIDER] = got
    except Exception as e:  # noqa: BLE001 -- a thread never raises into the run
        print(f"LENS NEWS: {DECIDER} failed: {type(e).__name__}")


def _free_judge(post, key, model, listing, heads, until, sleep, results, system=None):
    try:
        reply = ask_free(post, key, model, system or SYSTEM, listing, until, sleep)
        got = validate(reply, heads) if reply is not None else None
        if got is not None:
            results[model] = got
        elif reply is not None:
            print(f"LENS NEWS: {model}'s reply could not be read")
    except Exception as e:  # noqa: BLE001 -- a thread never raises into the run
        print(f"LENS NEWS: {model} failed: {type(e).__name__}")


def collect(heads, key, free_key=None, post=None, sleep=time.sleep, deadline=None, system=None, about=None):
    """Every judge's validated picks as {model: picks}, the models that answered only. The free model and the decider are
    asked at once, in threads, while Groq's two are asked in turn as before; the free ones are waited for until `deadline`
    seconds from the start, and one that is not back has not answered (its thread is left to finish on its own). `system` is
    production's SYSTEM unless a caller says otherwise: the LLM shadow's extended run asks with a variant of it, and `about`
    is the decider's own wording of the same."""
    post = post or requests.post
    deadline = FREE_DEADLINE if deadline is None else deadline
    started = time.monotonic()
    listing = "\n".join(f"{i}. {h}" for i, h in enumerate(heads, start=1))
    free, threads = {}, []
    for model in FREE_MODELS if free_key else ():
        thread = threading.Thread(target=_free_judge, daemon=True, name=model,
                                  args=(post, free_key, model, listing, heads, started + deadline, sleep, free, system))
        thread.start()
        threads.append(thread)
    if free_key:
        thread = threading.Thread(target=_decider_judge, daemon=True, name=DECIDER,
                                  args=(post, free_key, heads, started + deadline, sleep, free, about))
        thread.start()
        threads.append(thread)
    judged = {}
    for model in MODELS if key else ():
        reply = _ask(post, key, model, system or SYSTEM, listing)
        got = validate(reply, heads) if reply is not None else None
        if got is not None:
            judged[model] = got
        elif reply is not None:
            print(f"LENS NEWS: {model}'s reply could not be read")
    for thread in threads:
        thread.join(max(0.0, started + deadline - time.monotonic()))
    late = [t.name for t in threads if t.is_alive()]
    if late:
        print(f"LENS NEWS: not back in {deadline} s: {', '.join(late)}")
    free = dict(free)                                  # as it stands now: a late thread writes into the other copy
    for model in FREE_MODELS + (DECIDER,):
        if model in free:
            judged[model] = free[model]
    return judged


# One story prints once (130.21: the same Ulianov statement stood twice on 12-27, in two channels' words). Two headlines are
# one story when at least SAME_SHARED of their words (three letters or more, numbers apart, Arabic letter forms unified) are
# common and the common words are at least SAME_SHARE of all the words of the two. On the 19 stored nights of the shadow
# that merges the three pairs of the same event (0.58, 0.44 and 0.44) and nothing else among the headlines any judge picked;
# two more pairs of one story (0.33, 0.32) are below it, because a lower bar would merge two different events.
SAME_SHARE, SAME_SHARED = 0.4, 3
UNIFY = str.maketrans({"ي": "ی", "ك": "ک", "ة": "ه", "ؤ": "و", "أ": "ا", "إ": "ا"})


def _words(text):
    return {w for w in re.sub(r"[^\w\s]", " ", (text or "").translate(UNIFY).translate(DIGITS)).split() if len(w) >= 3 and not w.isdigit()}


def same_story(a, b):
    """Whether two headlines are one story: at least SAME_SHARED words in common, and SAME_SHARE of their words together."""
    wa, wb = _words(a), _words(b)
    common = wa & wb
    return len(common) >= SAME_SHARED and len(common) / len(wa | wb) >= SAME_SHARE


def _once(sides, merged=None):
    """The picks of a rule without votes (two judges agreeing, one alone) with one story printed once, the first kept, and at
    most PER_SIDE a side."""
    chosen, out = [], {}
    for side in ("strike", "deal"):
        out[side] = []
        for h, en in sides[side]:
            twin = next((c for c in chosen if same_story(h, c)), None)
            if twin is not None:
                if merged is not None:
                    merged.append([twin, h])
            elif len(out[side]) < PER_SIDE:
                chosen.append(h)
                out[side].append((h, en))
    return out


def vote(heads, judged, merged=None):
    """The picks that stand when at least VOTE_MIN judges put a headline on the same side, as
    ({"strike": [(headline, english)], "deal": [...]}, votes), votes being {(side, headline): the models that picked it}
    for every headline picked, kept or not. Kept picks go by votes, then the listing's order, PER_SIDE a side; the
    English line is the first of gpt-oss, Qwen and Nemotron 3.5 Super that picked it: the decider's vote counts, and it
    is last in VOTERS and writes no line, so a kept pick (three votes, at most one of them its) always has a line."""
    votes = {}
    for model in VOTERS:
        for side in ("strike", "deal"):
            for h, en in (judged.get(model) or {}).get(side, []):
                votes.setdefault((side, h), []).append((model, en))
    place = {}
    for i, h in enumerate(heads):
        place.setdefault(h, i)
    # every candidate of both sides in one order, so that of two headlines of one story, on either side, the better voted (then the
    # earlier in the listing) is the one printed: a strike headline is not printed over its better-voted twin under deal
    stands = sorted(((side, h, who) for (side, h), who in votes.items() if len(who) >= VOTE_MIN),
                    key=lambda item: (-len(item[2]), place.get(item[1], len(heads)), item[0] != "strike"))
    chosen = []                                       # headlines printed so far: one story prints once
    out = {"strike": [], "deal": []}
    for side, h, who in stands:
        if len(out[side]) == PER_SIDE:
            continue
        twin = next((c for c in chosen if same_story(h, c)), None)
        if twin is not None:
            if merged is not None:
                merged.append([twin, h])
            continue
        chosen.append(h)
        out[side].append((h, who[0][1]))
    return out, {k: [m for m, _ in who] for k, who in votes.items()}


def _count(heads, votes):
    """The votes as one log line: headline number, side, how many judges, for each headline two or more picked."""
    place = {}
    for i, h in enumerate(heads, start=1):
        place.setdefault(h, i)
    many = sorted(((place.get(h, 0), side, len(who)) for (side, h), who in votes.items() if len(who) >= 2),
                  key=lambda item: (-item[2], item[0]))
    return ", ".join(f"#{n} {side} {k}" for n, side, k in many) or "no headline picked by two"


def _groq_rule(judged, key, post):
    """The rule of 2026-11-04 (SP_D_HANDOFF.md section 101), on Groq's two as they answered: both agree, or one alone."""
    groq = {m: judged[m] for m in MODELS if m in judged}
    if not groq:
        return None
    if len(groq) == 2:
        out = agree(groq[MODELS[0]], groq[MODELS[1]])
        lines = [en for side in ("strike", "deal") for _, en in out[side]]
        lone = _lone(out)
        summed = _ask(post, key, MODELS[1], SUM_UP, _sum_input(lines), 600) if lines and not lone else None
        out["read"] = None if lone else _read((summed or {}).get("read"), [h for side in ("strike", "deal") for h, _ in out[side]], lines, log=True)
        out["models"], out["rule"] = list(MODELS), "agree"
        return out
    model, got = next(iter(groq.items()))
    once = _once(got)
    return dict(got, **once, read=None if _lone(once) else got.get("read"), models=[model], rule="single")


def _voted(heads, judged, key, post):
    merged = []
    stands, votes = vote(heads, judged, merged)
    groq = {m: judged[m] for m in MODELS if m in judged}       # gold is the two on Groq's, as ever
    gold = (agree(groq[MODELS[0]], groq[MODELS[1]]) if len(groq) == 2 else next(iter(groq.values())))["gold"]
    lines = [en for side in ("strike", "deal") for _, en in stands[side]]
    lone = _lone(stands)
    summed = _ask(post, key, MODELS[1], SUM_UP, _sum_input(lines), 600) if lines and not lone else None
    out = dict(stands, gold=gold)
    out["read"] = None if lone else _read((summed or {}).get("read"), [h for side in ("strike", "deal") for h, _ in stands[side]], lines, log=True)
    out["models"] = [m for m in MODELS + FREE_MODELS + (DECIDER,) if m in judged]
    out["rule"] = "vote"
    out["votes"] = sorted([side, h, who] for (side, h), who in votes.items())      # plain lists: a record can hold it
    out["merged"] = merged                              # [printed headline, the headline of the same story left out]
    if merged:
        print(f"LENS NEWS: {len(merged)} headline{'s' if len(merged) != 1 else ''} left out as the same story as one printed")
    print(f"LENS NEWS: rule vote, {len(judged)} judges answered; {_count(heads, votes)}")
    return out


def _marked(record):
    """Beside prompt_version, "war": true when the war switch is on, so records made with the wartime prompts can be told from the
    others later (the master, 2027-01-02); a record made without the switch is unchanged byte for byte."""
    if war.on():
        record["war"] = True
    return record


def settle(heads, judged, key, post=None):
    """What the judges' answers come to, or None. At least VOTE_MIN judges answered: the vote. Fewer: the rule of
    2026-11-04 on Groq's two as it was (both agree, or one alone), whatever else answered. A vote that fails falls back to
    that rule too. Never raises."""
    post = post or requests.post
    try:
        if len(judged) >= VOTE_MIN:
            return _marked(dict(_voted(heads, judged, key, post), prompt_version=PROMPT_VERSION))
    except Exception as e:  # noqa: BLE001 -- the old rule stands in
        print(f"LENS NEWS: the vote failed ({type(e).__name__}); the two judges' rule instead")
    try:
        out = _groq_rule(judged, key, post)
    except Exception as e:  # noqa: BLE001
        print(f"LENS NEWS: the judges' rule failed ({type(e).__name__})")
        return None
    if out is not None:
        out["prompt_version"] = PROMPT_VERSION
        _marked(out)
        print(f"LENS NEWS: rule {out['rule']}, {len(judged)} judge{'s' if len(judged) != 1 else ''} answered")
    return out


def read(heads, key=None, post=None, free_key=None, sleep=time.sleep):
    """The judges' validated picks for the headlines, with a sum-up of what stands, or None: no Groq key, no headlines,
    nobody answering. Four judges when OpenRouter's key is set: Groq's Qwen and gpt-oss, the free Nemotron 3.5 Super and the decider; a
    pick stands when at least three of them put it on the same side (see `settle`)."""
    key = key or os.environ.get("GROQ_API_KEY")
    if not key or not heads:
        return None
    if free_key is None and post is None:           # a caller with a post of its own says whom to ask
        free_key = os.environ.get("OPENROUTER_API_KEY")
    post = post or requests.post
    judged = collect(heads, key, free_key, post, sleep)
    return settle(heads, judged, key, post) if judged else None
