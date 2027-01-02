"""Probe (temporary): the wartime sum-up prompt, asked of the model production uses, four calls in all, 15 s apart, no retry. Every
headline in probe_sum.json is INVENTED; nothing of a night's message and nothing about the reader is sent, so the replies are printed."""
import json, os, sys, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
D = json.load(open("research/probe_sum.json", encoding="utf-8"))
for k, (name, s) in enumerate(D["sets"].items()):
    if k: time.sleep(15)
    left = None
    try:
        r = requests.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]}, timeout=60,
            json={"model": "openai/gpt-oss-120b", "temperature": 0, "max_completion_tokens": 600, "reasoning_effort": "low", "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": D["system"]}, {"role": "user", "content": s["input"]}]})
        left = r.headers.get("x-ratelimit-remaining-requests")
        text = r.json()["choices"][0]["message"]["content"] if r.ok else f"HTTP {r.status_code}"
    except Exception as e:
        text = type(e).__name__
    print("ROW " + json.dumps({"model": "groq/gpt-oss-120b", "set": name, "s": left, "text": text}, ensure_ascii=False), flush=True)
    if text.startswith("HTTP 429"): break
