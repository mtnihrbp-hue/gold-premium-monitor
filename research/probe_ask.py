"""Probe (temporary): a note on NIGHT's 18K line when few platforms were read, reviewed by outside models. The figures are
invented; nothing of a night's message and nothing about the reader is sent, so the replies are printed in the log."""
import json, os, sys, threading, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
ORDERS = (["A", "B", "C"], ["C", "B", "A"])
LINE = {"A": "18K 30.40M (market, tgju): \u22124.3%, from 1 platform only",
        "B": "18K 30.40M (market, tgju): \u22124.3% (1 of 8 platforms read, may be off)",
        "C": "18K 30.40M (market, tgju, 1 platform): \u22124.3%"}
def prompt(order):
    return """A phone message goes every night at 21:00 to one private person in Iran who owns physical 18K gold. Its first lines are:

NOW vs our reading of yesterday, 21:01
18K 30.40M (market, tgju): \u22124.3%
World gold $4,100: 0.0%
Discount not read (WallGold)

The 18K figure is the middle price of the online platforms that could be read, normally eight, put at the level of tgju, a price site. Tonight the network is disrupted and only one platform was read; it sells cheaper than the others, so the true middle price would be about 3% higher and the fall about 1.3%. The program knows how many platforms were read. It does not know how far off the figure is. When three or more platforms are read the line stays as above. For one or two platforms, three versions of the line (figures invented):

""" + "\n".join(f"{k}: {LINE[k]}" for k in order) + """

Answer each in one or two sentences:
1. Which version would make this reader treat the figure with care, and why?
2. Is anything in versions A, B or C unclear, wrong or longer than it needs to be?
3. Is the change (\u22124.3%) itself misleading when yesterday's figure rested on eight platforms and tonight's on one? Should it be printed, or left out, in that case?
4. Give the one line you would print, at most 70 characters. If a version is fine, say its letter.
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
