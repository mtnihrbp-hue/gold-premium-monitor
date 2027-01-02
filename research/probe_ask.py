"""Probe (temporary): is NIGHT's NEXT 3 DAYS line of use to a trader? Outside models, each asked once. The line is public (it is in
this repository), nothing of a night's message and nothing about the reader is sent, so the replies are printed in the log."""
import json, os, sys, threading, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
LINE = ("From tonight's 25.19M, 18K usually lands between 24.49M (-2.8%) and 26.43M (+4.9%) in 3 days: 8 times in 10 since 2018.")
FAST = "18K is moving faster than usual this week. In weeks like this it stayed inside this range only 7 times in 10."
OPTIONS = {"KEEP": "keep the line every night as it is", "CUT": "remove it and print nothing in its place",
           "UNUSUAL": "print it only on unusual nights: a fast week, or a night when the price has just left the range printed 3 days earlier",
           "WAIT": "replace it with a line on the cost of waiting, measured on the past, such as: 'Waiting for a 3% dip: it came in 35 of 100 cases; buying at once was 1.5% cheaper on average.'"}
def prompt(order):
    return f"""A phone message goes every night at 21:00 to one private person who decides whether to buy, hold or sell physical 18K gold in Iran (prices in toman per gram). They trade online at a fee of 0.5% each way. They cannot short and use no leverage. One block of the message is:

NEXT 3 DAYS
{LINE}

In fast weeks it adds: {FAST}

Part 1. Judge only what is printed.
1. Can you make a trade on this line alone? Start with YES or NO, then one or two sentences. If YES, state the exact trade and its expected result after the fee.
2. Name any real decision of this person that the line could change (size, timing, a limit price, whether to sell before needing cash, anything). If there is none, say so.
3. Does the line point up, down or neither? Could it mislead?

Part 2. Background you may use now: about 200 rules for the DIRECTION of this price over hours to weeks were tested on its history, and none beat the plain long-run frequency of rises (about 59% of 3-day periods since 2018, mostly from a falling currency). Forecasts of the SIZE of moves do work.
4. Choose exactly one and give the reason in at most three sentences:
{chr(10).join(f'- {k}: {OPTIONS[k]}' for k in order)}
5. If you could print one different line from price history that would help this person decide, what would it be? One sentence, no invented figures.

Be critical and plain. Do not be polite. At most 260 words in all."""
ORDERS = (["KEEP", "CUT", "UNUSUAL", "WAIT"], ["WAIT", "UNUSUAL", "CUT", "KEEP"], ["CUT", "KEEP", "WAIT", "UNUSUAL"], ["UNUSUAL", "WAIT", "KEEP", "CUT"])
NV, OR = "https://integrate.api.nvidia.com/v1/chat/completions", "https://openrouter.ai/api/v1/chat/completions"
JOBS = [("qwen/qwen4-35b-a3b", NV, "NVIDIA_API_KEY", {"max_tokens": 8000, "chat_template_kwargs": {"enable_thinking": False}}, 0),
        ("stepfun-ai/step-5-preview", NV, "NVIDIA_API_KEY", {"max_tokens": 12000}, 1),
        ("z-ai/glm-5.3-flash", NV, "NVIDIA_API_KEY", {"max_tokens": 12000}, 2),
        ("minimaxai/minimax-m3.1-flash", NV, "NVIDIA_API_KEY", {"max_tokens": 12000}, 3),
        ("nvidia/nemotron-3.5-super-vl:free", OR, "OPENROUTER_API_KEY", {"max_tokens": 12000, "reasoning": {"max_tokens": 4000}}, 1)]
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
