"""A shadow comparison of the headline judges (the owner, 2026-12-13; SP_D_HANDOFF.md 130.5): each night, beside
production, four models read the same headlines and their answers are recorded. Nothing is sent to anyone, and no
database is read or written.

The headlines are production's fetch (news_lens.day_headlines, the last 24 hours), one listing for all four:
- Groq's two, through news_lens.read itself, so that side is exactly production's: its requests, its retry, the two
  picks combined and gpt-oss's sum-up;
- two free models on OpenRouter, asked with the same prompt and checked by the same validate, combined by the same
  agree (strike and deal in Nemotron's lines, gold in Muse's), summed up by Muse.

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

import requests                                    # noqa: E402

from intelligence import news_lens                 # noqa: E402
from timeutil import local_date                    # noqa: E402

NIGHTLY, MANUAL = "llm_shadow.jsonl", "llm_shadow_manual.jsonl"
NIGHT_TRIGGER = "workflow_run"
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
MUSE, NEMOTRON = "meta/muse-ember-1.1:free", "nvidia/nemotron-3.5-super-vl:free"
NAMES = {news_lens.MODELS[0]: "qwen", news_lens.MODELS[1]: "gptoss", MUSE: "muse", NEMOTRON: "nemotron"}
# The free models think before they answer, and the allowance covers both: at 2,000 they returned no text (130.5); at
# 12,000 Nemotron still thought until the end on 70 headlines (the first run by hand, 2026-12-13). The thinking is capped
# and the answer has room after it.
TOKENS = 24000
REASONING = {"max_tokens": 10000}
TIMEOUT = 180
RETRIES, WAIT = 2, 20            # a 429 or 503 from OpenRouter; Groq's retry is production's own
RAW_LIMIT = 20000


def _clean(text):
    """A provider's error text without its account ids: the ledger's branch is kept for good."""
    return re.sub(r"\b(org|user)_[A-Za-z0-9]+", r"\1_…", str(text or ""))


def _answer(response):
    """(content, finish_reason, error) of one HTTP answer."""
    if response.status_code != 200:
        return "", None, f"HTTP {response.status_code}: {_clean(response.text)[:300]}"
    try:
        choice = response.json()["choices"][0]
        content, finish = choice["message"].get("content") or "", choice.get("finish_reason")
    except Exception as e:  # noqa: BLE001
        return "", None, f"{type(e).__name__}: {_clean(response.text)[:300]}"
    return content, finish, None if content.strip() else f"no text (finish_reason {finish})"


class Recorder:
    """A `post` that keeps each call: its model, prompt, seconds, finish_reason, reply and error."""

    def __init__(self, post):
        self.post, self.calls = post, []

    def __call__(self, url, **kwargs):
        body = kwargs["json"]
        call = {"model": body["model"], "system": body["messages"][0]["content"], "seconds": 0.0,
                "finish_reason": None, "raw": "", "error": None}
        self.calls.append(call)
        started = time.monotonic()
        try:
            response = self.post(url, **kwargs)
        except Exception as e:  # noqa: BLE001 -- kept, then the caller's own handling
            call["error"] = f"{type(e).__name__}: {_clean(e)[:300]}"
            raise
        finally:
            call["seconds"] = round(time.monotonic() - started, 1)
        content, call["finish_reason"], call["error"] = _answer(response)
        call["raw"] = content[:RAW_LIMIT]
        return response

    def of(self, model, system):
        """The last call of that model with that prompt, its seconds over all its attempts; None when never asked."""
        calls = [c for c in self.calls if c["model"] == model and c["system"] == system]
        if not calls:
            return None
        return {"seconds": round(sum(c["seconds"] for c in calls), 1),
                **{k: calls[-1][k] for k in ("finish_reason", "raw", "error")}}


def _openrouter(post, key, model, system, content, sleep):
    """The model's JSON reply, or None. A 429 or 503 is asked again twice, 20 seconds apart. Never raises."""
    body = {"model": model, "temperature": 0, "max_tokens": TOKENS, "reasoning": REASONING,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
    for attempt in range(1 + RETRIES):
        try:
            response = post(OPENROUTER, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=TIMEOUT)
            if response.status_code in (429, 503) and attempt < RETRIES:
                sleep(WAIT)
                continue
            text = _answer(response)[0]
            return json.loads(text[text.index("{"): text.rindex("}") + 1])
        except Exception as e:  # noqa: BLE001 -- the call is on record with why
            print(f"SHADOW: {model} did not answer: {type(e).__name__}")
            return None
    return None


def _judge(model, call, heads, reply=None):
    """One judge's record. `picks` are what production's validate keeps; answered when the reply could be read."""
    call = call or {"seconds": 0.0, "finish_reason": None, "raw": "", "error": "not asked: no key"}
    if reply is None and call["raw"]:
        try:
            reply = json.loads(call["raw"])
        except ValueError:
            reply = None
    picks = news_lens.validate(reply, heads) if reply is not None else None
    error = call["error"] or (None if picks is not None else "the reply could not be read")
    return {"model": model, "answered": picks is not None, "error": error, "seconds": call["seconds"],
            "finish_reason": call["finish_reason"], "raw": call["raw"], "picks": picks}


def judge(heads, groq_key, openrouter_key, post=None, sleep=time.sleep):
    """The four judges and the two pairs for one list of headlines."""
    recorder = Recorder(post or requests.post)
    qwen, gptoss = news_lens.MODELS
    groq = news_lens.read(heads, key=groq_key, post=recorder) if groq_key else None
    judges = {NAMES[m]: _judge(m, recorder.of(m, news_lens.SYSTEM), heads) for m in (qwen, gptoss)}

    listing = "\n".join(f"{i}. {h}" for i, h in enumerate(heads, start=1))       # news_lens.read's own listing
    free_judged = {}
    for model in (MUSE, NEMOTRON):
        reply = _openrouter(recorder, openrouter_key, model, news_lens.SYSTEM, listing, sleep) if openrouter_key else None
        judges[NAMES[model]] = record = _judge(model, recorder.of(model, news_lens.SYSTEM), heads, reply)
        if record["answered"]:
            free_judged[model] = record["picks"]

    free = None
    if len(free_judged) == 2:
        free = news_lens.agree(free_judged[MUSE], free_judged[NEMOTRON])
        lines = [en for side in ("strike", "deal") for _, en in free[side]]
        summed = (_openrouter(recorder, openrouter_key, MUSE, news_lens.SUM_UP, "\n".join(f"- {en}" for en in lines), sleep)
                  if lines else None)
        picked = [h for side in ("strike", "deal") for h, _ in free[side]]
        free["read"] = news_lens._read((summed or {}).get("read") if isinstance(summed, dict) else None, picked)
        free["models"] = [MUSE, NEMOTRON]
    elif free_judged:
        model, got = next(iter(free_judged.items()))
        free = dict(got, models=[model])
    if groq is not None:
        groq = dict(groq, sum_up=recorder.of(gptoss, news_lens.SUM_UP))
    if free is not None:
        free = dict(free, sum_up=recorder.of(MUSE, news_lens.SUM_UP))
    return judges, {"groq": groq, "free": free}


def _recorded(path, date):
    try:
        with open(path, encoding="utf-8") as f:
            return any(json.loads(line).get("date") == date for line in f if line.strip())
    except OSError:
        return False


def run(folder, trigger, now=None, post=None, fetch=None, sleep=time.sleep):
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
    judges, pairs = judge(heads, os.environ.get("GROQ_API_KEY"), os.environ.get("OPENROUTER_API_KEY"), post, sleep)
    line = {"date": date, "recorded_at": now.isoformat(timespec="seconds") + "Z", "trigger": trigger,
            "headlines": heads, "judges": judges, "pairs": pairs}
    os.makedirs(folder, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(f"SHADOW: {date}, {len(heads)} headlines; " + ", ".join(
        f"{name} {'answered' if j['answered'] else 'NO ANSWER'} {j['seconds']}s" for name, j in judges.items()))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(run(sys.argv[1], os.environ.get("GITHUB_EVENT_NAME", "local")))
