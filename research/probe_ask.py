"""Probe (temporary): NIGHT's two headings in wartime, reviewed by outside models. The headlines are invented; nothing of a
night's message and nothing about the reader is sent, so the replies are printed in the log."""
import json, os, sys, threading, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
ORDERS = (["A", "B"], ["B", "A"])
PAIR = {"A": ("Toward a longer war:", "Toward a ceasefire or deal:"), "B": ("Toward a strike:", "Toward a deal:")}
def block(x):
    return f"""THE EVENT
{PAIR[x][0]}
- Army says a second wave of strikes hit three cities overnight
- Minister vows the response will widen
{PAIR[x][1]}
- Neighbour offers to host ceasefire talks
- Lawmakers to vote next week on ending the war"""
def prompt(order):
    return f"""A phone message goes every night at 21:00 to one private person in Iran who owns physical gold. One block sorts the day's news under two headings. In peacetime the headings are those of version B. A foreign air war against Iran began last night and is going on. The headlines below are invented examples. Two versions of the block:

""" + "\n\n".join(f"Version {k}:\n{block(k)}" for k in order) + """

Until last night the block opened with the odds that real-money markets gave to a strike. That market has closed, so no odds are shown and nothing is said about it.

Answer each in one or two sentences:
1. Which version is accurate for a country already being struck, and why?
2. In version A, does either heading read as a forecast, take a side, or mislead? Would a headline that only reports a strike that already happened sit wrongly under "Toward a longer war:"?
3. Is it right to say nothing about the closed market, or would the reader be misled by its absence?
4. Give the two headings you would print, at most six words each. If version A is fine, say "A as it is".
Be critical and plain. At most 180 words in all."""
NV, OR = "https://integrate.api.nvidia.com/v1/chat/completions", "https://openrouter.ai/api/v1/chat/completions"
JOBS = [("qwen/qwen4-35b-a3b", NV, "NVIDIA_API_KEY", {"max_tokens": 8000, "chat_template_kwargs": {"enable_thinking": False}}, 0),
        ("z-ai/glm-5.3-flash", NV, "NVIDIA_API_KEY", {"max_tokens": 12000}, 1),
        ("nvidia/nemotron-3.5-super-vl:free", OR, "OPENROUTER_API_KEY", {"max_tokens": 12000, "reasoning": {"max_tokens": 4000}}, 0)]
out = {}
def ask(model, url, key, extra, k):
    t, text = time.time(), ""
    try:
        with requests.post(url, headers={"Authorization": "Bearer " + os.environ[key]}, stream=True, timeout=(10, 150),
                           json=dict(model=model, temperature=0, stream=True, messages=[{"role": "user", "content": prompt(ORDERS[k])}], **extra)) as r:
            if r.status_code != 200:
                out[model] = f"HTTP {r.status_code}"; return
            for line in r.iter_lines():
                if time.time() - t > 240: break
                if line.startswith(b"data: ") and line != b"data: [DONE]":
                    d = (json.loads(line[6:]).get("choices") or [{}])[0].get("delta") or {}
                    text += d.get("content") or ""
    except Exception as e:
        text = text or type(e).__name__
    out[model] = f"({time.time() - t:.0f} s, options in the order {', '.join(ORDERS[k])})\n{text.strip() or 'no answer'}"
T = [threading.Thread(target=ask, args=j) for j in JOBS]
[x.start() for x in T]; [x.join() for x in T]
for m, a in out.items(): print(f"\n##### {m} {a}\n#####", flush=True)
