"""A second model reviews a message line before the owner sees it (the owner, 2026-11-07; SP_D_HANDOFF.md section 102;
temporary probe). Reads research/review_input.json, a list of {"aim", "text"}; asks each reviewer to read each line as its
reader would; prints what each concluded, its scores, its problems and a better line.

Reviewers since 2026-12-13 (the owner: "go ahead", after SP_D_HANDOFF.md 130.5, where both Groq models missed a flaw the
free OpenRouter models caught): Muse Ember 1.1 first, Nemotron 3.5 Super second (both free on OpenRouter, both read
charts), gpt-oss-120b on Groq third. A reviewer that fails is reported and the others still answer.

    python research/review_message.py
"""

import json
import os
import sys
import time

import requests

sys.stdout.reconfigure(encoding="utf-8")
GROQ = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
# (name, url, model id, key's environment variable, options, reads images)
REVIEWERS = [
    ("Nemotron 3 Ultra", OPENROUTER, "nvidia/nemotron-3-ultra-550b-a55b:free", "OPENROUTER_API_KEY", {}, False),   # Muse Ember withdrawn from the free tier 2026-12-16 (404)
    ("Nemotron 3.5 Super", OPENROUTER, "nvidia/nemotron-3.5-super-vl:free", "OPENROUTER_API_KEY", {}, True),
    ("gpt-oss-120b", GROQ, "openai/gpt-oss-120b", "GROQ_API_KEY", {"reasoning_effort": "medium",
                                                                  "response_format": {"type": "json_object"}}, False),
]
SYSTEM = """You review one line of a Telegram message before it is sent. Its readers are Iranian retail investors in 18K
gold, reading English on a phone; they hold gold or rial and decide whether to buy, hold or move to fixed income. You are
given the line and its aim. Read it as such a reader would, and be demanding: a line that a reader cannot act on, or
cannot later check against what happened, has failed.
Answer with JSON only:
{"reader_concludes": "<one sentence: what the reader takes from it>",
 "clear": <1-10>, "judgeable": <1-10: can the reader check it later against what happened>, "useful": <1-10>,
 "problems": ["<each problem, short>"],
 "better": "<one better line with the SAME numbers and facts, no new number, no advice to buy or sell>"}"""


MESSAGE_SYSTEM = """You review a whole Telegram message before its layout is revised. Its readers are Iranian retail investors in
18K gold, reading English on a phone; they hold gold or rial and decide whether to buy, hold or move to fixed income. Read
it as such a reader would, and be demanding: a line a reader cannot act on, or cannot later check, has failed. Look for
numbers that seem to contradict each other, words a reader would not understand, and lines that carry nothing.
Answer with JSON only:
{"reader_concludes": "<two sentences: what the reader takes from the whole message>",
 "clear": <1-10>, "judgeable": <1-10>, "useful": <1-10>,
 "unclear": ["<each line or phrase a reader cannot understand or judge, quoted, and why>"],
 "contradictions": ["<each pair of numbers or statements that seem to disagree, quoted>"],
 "missing": ["<what a reader needs and does not get>"],
 "redundant": ["<lines that carry nothing, quoted>"],
 "improvements": ["<concrete rewrite of a line with the SAME numbers and facts, no new number, no advice to buy or sell>"]}"""
CHART_SYSTEM = """You review a daily price chart attached to a Telegram message for Iranian retail investors in 18K gold, read
on a phone. Be demanding. Answer with JSON only:
{"reader_sees": "<two sentences: what a reader takes from the chart>", "legible": <1-10>, "useful": <1-10>,
 "clutter": ["<each label, line or mark that overlaps, is unreadable or carries nothing>"],
 "unclear": ["<each element a reader would not understand>"],
 "improvements": ["<concrete change to the chart, no new data>"]}"""


def ask(reviewer, system, user, tokens=12000):
    """One reviewer's JSON answer, or None. Retries a 429 or 503 twice, 20 seconds apart. The allowance covers the
    reasoning too: at 2,000 both OpenRouter reviewers spent it all thinking and returned no text (2026-12-13)."""
    name, url, model, keyname, options, _ = reviewer
    body = {"model": model, "temperature": 0, "max_tokens": tokens, **options,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    r = None
    for attempt in range(3):
        try:
            r = requests.post(url, headers={"Authorization": f"Bearer {os.environ.get(keyname, '')}"}, json=body, timeout=180)
        except Exception as e:  # noqa: BLE001
            print(f"    {name}: no review ({type(e).__name__})")
            return None
        if r.status_code in (429, 503):
            time.sleep(20)
            continue
        break
    try:
        choice = r.json()["choices"][0]
        text = choice["message"].get("content") or ""
        if not text.strip():
            print(f"    {name}: no text (finish_reason {choice.get('finish_reason')})")
            return None
        return json.loads(text[text.index("{"): text.rindex("}") + 1])
    except Exception as e:  # noqa: BLE001
        print(f"    {name}: no review ({r.status_code}: {type(e).__name__}: {r.text[:300]})")
        return None


def review_message(item):
    import base64
    print("\n=== WHOLE MESSAGE")
    for reviewer in REVIEWERS:
        got = ask(reviewer, MESSAGE_SYSTEM, f"Aim: {item['aim']}\nMessage:\n{item['text']}", 16000)
        print(f"--- {reviewer[0]}")
        print(json.dumps(got, ensure_ascii=False, indent=1))
    if not item.get("chart"):
        return
    png = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), item["chart"]), "rb").read()
    url = "data:image/png;base64," + base64.b64encode(png).decode()
    print("\n=== CHART")
    for reviewer in [r for r in REVIEWERS if r[5]]:
        got = ask(reviewer, CHART_SYSTEM, [{"type": "text", "text": "The chart, sent under the message:\n" + item["text"]},
                                           {"type": "image_url", "image_url": {"url": url}}])
        print(f"--- {reviewer[0]}")
        print(json.dumps(got, ensure_ascii=False, indent=1))


def main():
    items = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "review_input.json"), encoding="utf-8"))
    for item in items:
        if item.get("mode") == "message":
            review_message(item)
            continue
        print(f"\n=== LINE: {item['text']}\n    AIM: {item['aim']}")
        for reviewer in REVIEWERS:
            got = ask(reviewer, SYSTEM, f"Aim: {item['aim']}\nLine: {item['text']}")
            if got is None:
                continue
            print(f"--- {reviewer[0]}: clear {got.get('clear')}, judgeable {got.get('judgeable')}, useful {got.get('useful')}")
            print(f"    concludes: {got.get('reader_concludes')}")
            for p in got.get("problems") or []:
                print(f"    problem: {p}")
            print(f"    better: {got.get('better')}")


if __name__ == "__main__":
    main()
