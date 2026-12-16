"""A shadow comparison of the headline judges (the owner, 2026-12-13; SP_D_HANDOFF.md 130.5): each night, beside
production, four models read the same headlines and their answers are recorded. Nothing is sent to anyone, and no
database is read or written.

The headlines are production's fetch (news_lens.day_headlines, the last 24 hours), one listing for all four. The four
are asked as production asks them, by news_lens.collect (the free ones in threads, held to the same 150 seconds), and
what they come to is news_lens.settle's, the same functions production runs:
- groq: Groq's two alone by the rule of 2026-11-04 (both agree, or one alone), summed up by gpt-oss;
- free: the two free models, combined by agree (strike and deal in Nemotron's lines, gold in Muse's), summed up by Muse;
- vote: the four by production's rule since 2026-12-16 (a pick stands when at least three put it on the same side).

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
OPENROUTER = news_lens.OPENROUTER
MUSE, NEMOTRON = news_lens.FREE_MODELS
NAMES = {news_lens.MODELS[0]: "qwen", news_lens.MODELS[1]: "gptoss", MUSE: "muse", NEMOTRON: "nemotron"}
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
    """A `post` that keeps each call: its model, prompt, seconds, finish_reason, reply and error. Threads call it."""

    def __init__(self, post):
        self.post, self.calls = post, []

    def __call__(self, url, **kwargs):
        body = kwargs["json"]
        call = {"model": body["model"], "system": body["messages"][0]["content"], "user": body["messages"][1]["content"],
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


def _judge(model, call, picks):
    """One judge's record. `picks` are what production's validate keeps, None when the judge did not answer."""
    call = call or {"seconds": 0.0, "pending": False, "finish_reason": None, "raw": "", "error": "not asked: no key"}
    error = call["error"]
    if picks is None and error is None:
        error = (f"not back in {news_lens.FREE_DEADLINE} s" if call["pending"] or not call["raw"]
                 else "the reply could not be read")
    return {"model": model, "answered": picks is not None, "error": None if picks is not None else error,
            "seconds": call["seconds"], "finish_reason": call["finish_reason"], "raw": call["raw"], "picks": picks}


def _sum_up(recorder, model, pair):
    """The record of the call that summed up this pair's lines, or None when there was none."""
    lines = [en for side in ("strike", "deal") for _, en in pair[side]]
    return recorder.of(model, news_lens.SUM_UP, "\n".join(f"- {en}" for en in lines)) if lines else None


def judge(heads, groq_key, openrouter_key, post=None, sleep=time.sleep):
    """The four judges and the three pairs for one list of headlines."""
    recorder = Recorder(post or requests.post)
    qwen, gptoss = news_lens.MODELS
    judged = news_lens.collect(heads, groq_key, openrouter_key, recorder, sleep)
    judges = {NAMES[m]: _judge(m, recorder.of(m, news_lens.SYSTEM), judged.get(m)) for m in (qwen, gptoss, MUSE, NEMOTRON)}

    groq = news_lens.settle(heads, {m: judged[m] for m in (qwen, gptoss) if m in judged}, groq_key, recorder) if groq_key else None
    vote = news_lens.settle(heads, judged, groq_key, recorder) if groq_key and judged else None

    free = None
    free_judged = {m: judged[m] for m in (MUSE, NEMOTRON) if m in judged}
    if len(free_judged) == 2:
        free = news_lens.agree(free_judged[MUSE], free_judged[NEMOTRON])
        lines = [en for side in ("strike", "deal") for _, en in free[side]]
        summed = (news_lens.ask_free(recorder, openrouter_key, MUSE, news_lens.SUM_UP, "\n".join(f"- {en}" for en in lines),
                                     sleep=sleep) if lines else None)
        picked = [h for side in ("strike", "deal") for h, _ in free[side]]
        free["read"] = news_lens._read((summed or {}).get("read") if isinstance(summed, dict) else None, picked)
        free["models"] = [MUSE, NEMOTRON]
    elif free_judged:
        model, got = next(iter(free_judged.items()))
        free = dict(got, models=[model])
    pairs = {"groq": groq, "free": free, "vote": vote}
    sums = {"groq": gptoss, "free": MUSE, "vote": gptoss}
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
