"""Probe (temporary): the wartime sum-up prompt, asked of the model production uses, through NVIDIA's trial service. Every headline in
probe_sum.json is INVENTED; nothing of a night's message and nothing about the reader is sent, so the replies are printed."""
import json, os, sys, threading, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
URL = "https://integrate.api.nvidia.com/v1/chat/completions"
D = json.load(open("research/probe_sum.json", encoding="utf-8"))
H = {"Authorization": "Bearer " + os.environ["NVIDIA_API_KEY"]}
out = []
def ask(model, name, k):
    time.sleep(k * 1.5); t = time.time()
    for attempt in range(2):
        try:
            r = requests.post(URL, headers=H, timeout=(10, 80), json={"model": model, "temperature": 0, "max_tokens": 1500, "reasoning_effort": "low",
                "messages": [{"role": "system", "content": D["system"]}, {"role": "user", "content": D["sets"][name]["input"]}]})
            if r.status_code in (429, 500, 502, 503, 504) and not attempt: time.sleep(8); continue
            text = r.json()["choices"][0]["message"]["content"] if r.ok else f"HTTP {r.status_code}"
            break
        except Exception as e: text = type(e).__name__
    out.append({"model": model, "set": name, "s": round(time.time() - t), "text": text})
JOBS = [(m, s) for m in ("openai/gpt-oss-120b", "openai/gpt-oss-20b") for s in D["sets"] for _ in range(2 if m.endswith("120b") else 1)]
T = [threading.Thread(target=ask, args=(m, s, k)) for k, (m, s) in enumerate(JOBS)]
[x.start() for x in T]; [x.join() for x in T]
for row in out: print("ROW " + json.dumps(row, ensure_ascii=False), flush=True)
