"""A shadow comparison of the headline judges (the owner, 2026-12-13; SP_D_HANDOFF.md 130.5): each night, beside
production, four models read the same headlines and their answers are recorded. Nothing is sent to anyone, and no
database is read or written.

The headlines are production's fetch (news_lens.day_headlines, the last 24 hours), one listing for all four. The four
are asked as production asks them, by news_lens.collect (the free ones in threads, held to the same 240 seconds), and
what they come to is news_lens.settle's, the same functions production runs:
- groq: Groq's two alone by the rule of 2026-11-04 (both agree, or one alone), summed up by gpt-oss;
- free: production's free chat model alone (Nemotron 3.5 Super: Muse's free variant went on 2026-12-16, Nemotron 3 Ultra's
  provider on 2026-12-24), so it stands as one judge does, with no sum-up of its own;
- vote: production's four by its rule since 2026-12-16 (a pick stands when at least three put it on the same side): Qwen,
  gpt-oss, Nemotron 3.5 Super and, since 2026-12-25, the decider (Perplexity's, on OpenRouter's Decisions endpoint), which
  labels every headline and writes no text. It is recorded as "decider" with the raw labels and probabilities.
GLM 5.3 was a fifth judge from 2026-12-22 to 2026-12-25 (the owner: "if the glm is out, put it out"; it answered 429 on both
nights, SP_D_HANDOFF.md 130.16). The lines recorded in that time keep their "glm" key, and so do the "muse", "nemotron_ultra" and
"nemotron" of the nights before: nothing reads a recorded line but its date.

Beside that baseline, which is production's listing and results unchanged, each night the shadow judges an extended listing
(SP_D_HANDOFF.md 130.13): the same headlines plus up to 15 of Al Jazeera's Arabic channel's newest posts and up to 15 Axios items
about the region (research/shadow_sources.py), by the same four judges and the same vote, with the prompt's one phrase about the
channels widened and 300 seconds for the free models, which the shadow can wait for. It is recorded under "extended": the
sources' counts, which kept picks came from the new sources, which baseline picks the extended run no longer kept.

One JSON line a run, in the folder given (the branch llm-shadow's data/): llm_shadow.jsonl for the night's run, at most
one a Tehran date; llm_shadow_manual.jsonl for any other start, so a test never takes the night's slot.

    python research/llm_shadow.py <folder>        GROQ_API_KEY and OPENROUTER_API_KEY from the environment
"""

import json
import os
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import requests                                    # noqa: E402

import shadow_sources                              # noqa: E402
from intelligence import news_lens                 # noqa: E402
from timeutil import local_date                    # noqa: E402

NIGHTLY, MANUAL = "llm_shadow.jsonl", "llm_shadow_manual.jsonl"
NIGHT_TRIGGER = "workflow_run"
OPENROUTER = news_lens.OPENROUTER
NEMOTRON, = news_lens.FREE_MODELS                # Nemotron 3.5 Super
DECIDER = news_lens.DECIDER
NAMES = {news_lens.MODELS[0]: "qwen", news_lens.MODELS[1]: "gptoss", NEMOTRON: "nemotron", DECIDER: "decider"}
RAW_LIMIT = 20000
# The extended run's prompt: production's SYSTEM with the one phrase about its channels widened to the new sources; the
# translation rules are production's own, so an English headline is kept as it is. 300 seconds for the free models.
CHANNELS_PHRASE = "Iranian news channels (Persian)"
EXTENDED_PHRASE = "Iranian and regional news channels (Persian, Arabic or English)"
assert news_lens.SYSTEM.count(CHANNELS_PHRASE) == 1 and news_lens.DECIDER_ABOUT.count(CHANNELS_PHRASE) == 1
EXTENDED_SYSTEM = news_lens.SYSTEM.replace(CHANNELS_PHRASE, EXTENDED_PHRASE)
EXTENDED_ABOUT = news_lens.DECIDER_ABOUT.replace(CHANNELS_PHRASE, EXTENDED_PHRASE)      # the decider's own wording of the same
EXTENDED_DEADLINE = 300


def _clean(text):
    """A provider's error text without its account ids: the ledger's branch is kept for good."""
    return re.sub(r"\b(org|user)_[A-Za-z0-9]+", r"\1_…", str(text or ""))


def _labels(answers):
    """The decider's answers as one compact line: each headline's label and the probability of each label, 3 digits."""
    return json.dumps({k: [a.get("choice"), {s: round(float(p), 3) for s, p in (a.get("probabilities") or {}).items()}]
                       for k, a in answers.items() if isinstance(a, dict)}, separators=(",", ":"), ensure_ascii=False)


def _answer(response):
    """(content, finish_reason, error) of one HTTP answer: a chat completion's text, or the decider's labels."""
    if response.status_code != 200:
        return "", None, f"HTTP {response.status_code}: {_clean(response.text)[:300]}"
    try:
        body = response.json()
        if "choices" not in body and "answers" in body:           # the Decisions API: labels, no text
            content, finish = _labels(body["answers"]), None
            return content, finish, None if body["answers"] else "no answers"
        choice = body["choices"][0]
        content, finish = choice["message"].get("content") or "", choice.get("finish_reason")
    except Exception as e:  # noqa: BLE001
        return "", None, f"{type(e).__name__}: {_clean(response.text)[:300]}"
    return content, finish, None if content.strip() else f"no text (finish_reason {finish})"


class Recorder:
    """A `post` that keeps each call: its model, prompt, seconds, finish_reason, reply and error. Threads call it."""

    def __init__(self, post):
        self.post, self.calls = post, []

    def __call__(self, url, **kwargs):
        body = kwargs["json"]
        if "messages" in body:
            system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        else:                                                       # the Decisions API has a state, not messages
            system = body["state"]["about"]
            user = "\n".join(f"{k[1:]}. {h}" for k, h in body["state"]["headlines"].items())
        call = {"model": body["model"], "system": system, "user": user,
                "started": time.monotonic(), "seconds": None, "finish_reason": None, "raw": "", "error": None}
        self.calls.append(call)
        try:
            response = self.post(url, **kwargs)
        except Exception as e:  # noqa: BLE001 -- kept, then the caller's own handling
            call["error"] = f"{type(e).__name__}: {_clean(e)[:300]}"
            raise
        finally:
            call["seconds"] = round(time.monotonic() - call["started"], 1)
        content, call["finish_reason"], call["error"] = _answer(response)
        call["raw"] = content[:RAW_LIMIT]
        return response

    def of(self, model, system, user=None):
        """The last call of that model with that prompt (and that content, when given), its seconds over all its
        attempts; None when never asked. A call not back yet has no seconds and no error: it is told as it stands."""
        calls = [c for c in list(self.calls) if c["model"] == model and c["system"] == system
                 and (user is None or c["user"] == user)]
        if not calls:
            return None
        last = dict(calls[-1])
        return {"seconds": round(sum(c["seconds"] or 0.0 for c in calls), 1), "pending": last["seconds"] is None,
                **{k: last[k] for k in ("finish_reason", "raw", "error")}}


def _judge(model, call, picks, deadline=news_lens.FREE_DEADLINE):
    """One judge's record. `picks` are what production's validate keeps, None when the judge did not answer."""
    call = call or {"seconds": 0.0, "pending": False, "finish_reason": None, "raw": "", "error": "not asked: no key"}
    error = call["error"]
    if picks is None and error is None:
        error = (f"not back in {deadline} s" if call["pending"] or not call["raw"]
                 else "the reply could not be read")
    return {"model": model, "answered": picks is not None, "error": None if picks is not None else error,
            "seconds": call["seconds"], "finish_reason": call["finish_reason"], "raw": call["raw"], "picks": picks}


def _sum_up(recorder, model, pair):
    """The record of the call that summed up this pair's lines, or None when there was none."""
    lines = [en for side in ("strike", "deal") for _, en in pair[side]]
    return recorder.of(model, news_lens.SUM_UP, "\n".join(f"- {en}" for en in lines)) if lines else None


def judge(heads, groq_key, openrouter_key, post=None, sleep=time.sleep, system=None, deadline=None):
    """The judges and the three pairs for one list of headlines: production's prompt and its 240 seconds unless the
    extended run says another. A judge that is gone (Muse's free variant, 404 since 2026-12-16) is only absent: its error is
    recorded. The decider is asked on its own endpoint, with the wording of the same prompt."""
    recorder = Recorder(post or requests.post)
    qwen, gptoss = news_lens.MODELS
    system = system or news_lens.SYSTEM
    deadline = deadline or news_lens.FREE_DEADLINE
    about = None if system == news_lens.SYSTEM else EXTENDED_ABOUT
    judged = news_lens.collect(heads, groq_key, openrouter_key, recorder, sleep, deadline, system, about=about)
    judges = {NAMES[m]: _judge(m, recorder.of(m, (about or news_lens.DECIDER_ABOUT) if m == DECIDER else system), judged.get(m), deadline)
              for m in (qwen, gptoss, NEMOTRON, DECIDER)}

    groq = news_lens.settle(heads, {m: judged[m] for m in (qwen, gptoss) if m in judged}, groq_key, recorder) if groq_key else None
    vote = news_lens.settle(heads, judged, groq_key, recorder) if groq_key and judged else None

    free = None
    if NEMOTRON in judged:                           # production's one free chat model: it stands alone, as one judge does
        free = dict(judged[NEMOTRON], models=[NEMOTRON])
    pairs = {"groq": groq, "free": free, "vote": vote}
    sums = {"groq": gptoss, "free": NEMOTRON, "vote": gptoss}
    for name, pair in pairs.items():
        if pair is not None:
            pairs[name] = dict(pair, sum_up=_sum_up(recorder, sums[name], pair))
    return judges, pairs


def _recorded(path, date):
    try:
        with open(path, encoding="utf-8") as f:
            return any(json.loads(line).get("date") == date for line in f if line.strip())
    except OSError:
        return False


PICK_SIDES = ("strike", "deal", "gold")


def extended(heads, baseline_pairs, now, groq_key, openrouter_key, post=None, fetch=None, axios_get=None, sleep=time.sleep):
    """The extended record: the sources' counts, the tagged listing, the same judges' run on it, and what changed against
    the baseline. A source that fails is logged and left out, and named in "missing"; with no new headline there is no run."""
    seen = {shadow_sources._key(h) for h in heads}
    aj, aj_info = shadow_sources.al_jazeera(now, seen, fetch=fetch)
    ax, ax_info = shadow_sources.axios(now, seen, get=axios_get)
    listing, sources = shadow_sources.merge(heads, aj, ax)
    record = {"sources": {"baseline": len(heads), shadow_sources.AJ_CHANNEL: aj_info, "axios": ax_info},
              "missing": [name for name, info in ((shadow_sources.AJ_CHANNEL, aj_info), ("axios", ax_info)) if "missing" in info],
              "prompt": EXTENDED_PHRASE, "deadline": EXTENDED_DEADLINE,
              "headlines": [{"n": i, "source": s, "text": h} for i, (h, s) in enumerate(zip(listing, sources), start=1)]}
    if len(listing) == len(heads):
        record["skipped"] = "no headline from the new sources"
        return record
    judges, pairs = judge(listing, groq_key, openrouter_key, post, sleep, system=EXTENDED_SYSTEM, deadline=EXTENDED_DEADLINE)
    source_of = {}
    for h, s in zip(listing, sources):
        source_of.setdefault(h, s)
    record.update(judges=judges, pairs=pairs)
    record["new_source_picks"] = {name: [{"side": side, "source": source_of[h], "headline": h}
                                         for side in PICK_SIDES for h, _ in pair[side] if source_of.get(h) != "baseline"]
                                  for name, pair in pairs.items() if pair}
    record["baseline_dropped"] = {
        name: [{"side": side, "headline": h} for side in ("strike", "deal") for h, _ in baseline_pairs[name][side]
               if h not in {x for x, _ in pairs[name][side]}]
        for name in pairs if pairs[name] and baseline_pairs.get(name)}
    return record


def run(folder, trigger, now=None, post=None, fetch=None, sleep=time.sleep, axios_get=None):
    """One line in the folder's file for this trigger. 0: written, or the night is already there; 1: no headlines."""
    now = now or datetime.utcnow()
    date = local_date(now).isoformat()
    path = os.path.join(folder, NIGHTLY if trigger == NIGHT_TRIGGER else MANUAL)
    if trigger == NIGHT_TRIGGER and _recorded(path, date):
        print(f"SHADOW: {date} is already recorded")
        return 0
    heads = news_lens.day_headlines(now, fetch=fetch)
    if not heads:
        print("SHADOW: no headlines read; nothing recorded")
        return 1
    groq_key, openrouter_key = os.environ.get("GROQ_API_KEY"), os.environ.get("OPENROUTER_API_KEY")
    judges, pairs = judge(heads, groq_key, openrouter_key, post, sleep)
    line = {"date": date, "recorded_at": now.isoformat(timespec="seconds") + "Z", "trigger": trigger,
            "prompt_version": news_lens.PROMPT_VERSION,          # 2 from 2027-01-01 (the scope); a line without it is version 1
            "headlines": heads, "judges": judges, "pairs": pairs}
    if news_lens.war.on():
        line["war"] = True                                 # beside prompt_version: the wartime prompts (2027-01-02); peace lines are unchanged
    try:
        line["extended"] = extended(heads, pairs, now, groq_key, openrouter_key, post, fetch, axios_get, sleep)
    except Exception as e:  # noqa: BLE001 -- the baseline is the night's line whatever happens to the extra run
        print(f"SHADOW: the extended run failed: {type(e).__name__}")
        line["extended"] = {"failed": type(e).__name__}
    os.makedirs(folder, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(f"SHADOW: {date}, {len(heads)} headlines; " + ", ".join(
        f"{name} {'answered' if j['answered'] else 'NO ANSWER'} {j['seconds']}s" for name, j in judges.items()))
    ext = line["extended"]
    if "sources" in ext:
        counts = ", ".join(f"{name} {info if isinstance(info, int) else info.get('used', 'missing ' + info.get('missing', ''))}"
                           for name, info in ext["sources"].items())
        print(f"SHADOW extended: {counts}; " + ("skipped" if "skipped" in ext else ", ".join(
            f"{name} {'answered' if j['answered'] else 'NO ANSWER'} {j['seconds']}s" for name, j in ext["judges"].items())))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(run(sys.argv[1], os.environ.get("GITHUB_EVENT_NAME", "local")))
