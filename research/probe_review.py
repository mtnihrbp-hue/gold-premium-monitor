"""Probe (temporary): two models read a week of saved messages and say what is wrong with them. The text comes from a
temporary secret and the replies leave encrypted: this repository is public. The log has statuses only."""
import json, os, subprocess, sys, threading, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
TEXT, out = os.environ["TMP_REVIEW_TEXT"], {}
SYSTEM = """You review a nightly Telegram message about Iranian 18K gold. Its reader is one private person in Iran who reads it on a phone at 21:00 and decides, on their own, whether to buy, hold or sell physical gold. It supports the decision and never instructs.
Blocks: NOW (prices against last night's reading), NEXT 3 DAYS (historical chances), GOLD FUNDS (individuals' money in Iran's gold funds; the trading week is Saturday to Wednesday), THE EVENT (headlines pointing toward a US or Israeli strike on Iran, or toward a deal), On gold itself, THE ROOM (a paper account).
You get seven consecutive nights. Be critical and concrete; do not praise or be polite. Check the arithmetic between nights, whether any line contradicts another line or another night, whether each headline belongs under its heading, whether the short summary says what its headlines say, and what a reader would misread or skip. Quote the exact words and the date for every point. Say "not sure" where you cannot tell. Do not invent facts that are not in the messages."""
ASK = """Answer in plain English under these headings:
1. ERRORS: wrong, contradictory or misleading lines (date, quote, why).
2. HEADLINES: those that do not belong, are duplicates or are badly worded (date, quote, why).
3. NOISE: lines that are the same or useless every night and could go.
4. MISSING: what this reader needs for the decision and does not get.
5. TOP FIVE CORRECTIONS, most important first, one line each.
6. SCORE from 0 to 10 for usefulness to this reader, with one sentence of reason.

"""
def ask(name, url, key, body, first, total):
    t, text, think, began = time.time(), "", 0, None
    try:
        with requests.post(url, headers={"Authorization": "Bearer " + key}, json=dict(body, stream=True), stream=True, timeout=(10, first)) as r:
            if r.status_code != 200:
                print(name, "HTTP", r.status_code, r.text[:160].replace("\n", " "), flush=True); return False
            for line in r.iter_lines():
                if time.time() - t > total: break
                if line.startswith(b"data: ") and line != b"data: [DONE]":
                    d = (json.loads(line[6:]).get("choices") or [{}])[0].get("delta") or {}
                    began = began or round(time.time() - t, 1); text += d.get("content") or ""; think += len(d.get("reasoning_content") or d.get("reasoning") or "")
    except Exception as e: print(name, type(e).__name__, "after", round(time.time() - t, 1), "s", flush=True)
    print(name, "first token", began, "s, total", round(time.time() - t, 1), "s, text", len(text), "thinking", think, flush=True)
    if text: out[name] = text
    return bool(text)
M = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": ASK + TEXT}]
NV, OR = "https://integrate.api.nvidia.com/v1/chat/completions", "https://openrouter.ai/api/v1/chat/completions"
def openrouter():
    b = {"model": sys.argv[1], "messages": M, "temperature": 0, "max_tokens": 20000, "reasoning": {"max_tokens": 6000}}
    for i in range(2):
        if ask("openrouter " + sys.argv[1], OR, os.environ["OPENROUTER_API_KEY"], b, 200, 300): return
        time.sleep(25)
def nvidia():
    k, q = os.environ["NVIDIA_API_KEY"], {"model": "qwen/qwen4-35b-a3b", "messages": M, "temperature": 0, "max_tokens": 8000}
    if ask("nvidia qwen4-35b-a3b, thinking off", NV, k, dict(q, chat_template_kwargs={"enable_thinking": False}), 120, 200): return
    ask("nvidia qwen4-35b-a3b, 40000 tokens", NV, k, dict(q, max_tokens=40000), 150, 420)
T = [threading.Thread(target=f) for f in (openrouter, nvidia)]
[x.start() for x in T]; [x.join() for x in T]
subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-pass", "env:TMP_REVIEW_KEY", "-out", "review.enc"], input=json.dumps(out, ensure_ascii=False).encode(), check=True)
