"""Probe (temporary): the decider on NVIDIA's /v1/decisions over the stored nights, tonight included; then Kimi K3.1 Pro alone,
streamed: a one-word question, then one night. Sends nothing, reads no database."""
import importlib.util, json, os, re, subprocess, sys, threading, time
import requests
sys.stdout.reconfigure(encoding="utf-8"); sys.path.insert(0, "src")
H = {"Authorization": "Bearer " + os.environ["NVIDIA_API_KEY"]}; B = "https://integrate.api.nvidia.com/v1/"
def show(ref): return subprocess.run(["git", "show", ref], capture_output=True, check=True).stdout.decode("utf-8")
subprocess.run(["git", "fetch", "--depth", "1", "origin", "llm-shadow"], check=True); raw = show("FETCH_HEAD:data/llm_shadow.jsonl")
subprocess.run(["git", "fetch", "--depth", "1", "origin", "main"], check=True)
open("news_lens_main.py", "w", encoding="utf-8").write(show("FETCH_HEAD:src/intelligence/news_lens.py"))
spec = importlib.util.spec_from_file_location("nl", "news_lens_main.py"); nl = importlib.util.module_from_spec(spec); spec.loader.exec_module(nl)
nights = [json.loads(x) for x in raw.splitlines() if x.strip()]
def stream(model, system, user, budget, tokens):
    t, first, text, think = time.time(), None, "", 0
    try:
        with requests.post(B + "chat/completions", headers=H, timeout=(10, budget), stream=True, json={"model": model, "temperature": 0, "max_tokens": tokens,
                "stream": True, "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]}) as r:
            if r.status_code != 200: return f"HTTP {r.status_code} {r.text[:200]}", None, time.time() - t, "", 0
            for line in r.iter_lines():
                if time.time() - t > budget: return "over budget", first, time.time() - t, text, think
                if line.startswith(b"data: ") and line != b"data: [DONE]":
                    d = (json.loads(line[6:]).get("choices") or [{}])[0].get("delta") or {}
                    first = first or time.time() - t; text += d.get("content") or ""; think += len(d.get("reasoning_content") or d.get("reasoning") or "")
        return "ok", first, time.time() - t, text, think
    except Exception as e: return f"{type(e).__name__} {str(e)[:120]}", first, time.time() - t, text, think
def decider():
    tot = {"strong": 0, "top3": 0, "opposite": 0}
    for n in nights:
        heads, votes, k = n["headlines"], {}, 0
        for name, j in n["judges"].items():
            if name != "decider" and j["answered"] and j["picks"]:
                k += 1
                for s in ("strike", "deal"):
                    for p in j["picks"].get(s, []): votes[(p[0], s)] = votes.get((p[0], s), 0) + 1
        body = dict(nl.decider_body(heads), model="perplexity-ai/pplx-decider-v1.3"); t = time.time()
        try:
            r = requests.post(B + "decisions", headers=H, json=body, timeout=(10, 60)); sec = round(time.time() - t, 1)
            if r.status_code != 200: print("DECIDER", n["date"], "HTTP", r.status_code, sec, r.text[:300], flush=True); time.sleep(2); continue
            p = nl.decider_picks(r.json().get("answers"), heads)
        except Exception as e: print("DECIDER", n["date"], type(e).__name__, str(e)[:160], flush=True); continue
        mine = {(x[0], s) for s in ("strike", "deal") for x in p[s]} if p else set()
        for (h, s), v in votes.items():
            if v >= max(2, k - 1): tot["strong"] += 1; tot["top3"] += (h, s) in mine; tot["opposite"] += (h, "deal" if s == "strike" else "strike") in mine
        print("DECIDER", n["date"], sec, "s strike/deal", [len(p[s]) for s in ("strike", "deal")] if p else None, flush=True)
        if n["date"] == nights[-1]["date"]:
            print("TONIGHT", n["date"], {name: (j["answered"], j["seconds"], str(j["error"])[:200]) for name, j in n["judges"].items()})
            for key in sorted(set(votes) | mine, key=lambda x: (x[1], -votes.get(x, 0))):
                print("   ", key[1], "others", votes.get(key, 0), "of", k, "| decider", key in mine, "|", key[0][:120])
        time.sleep(2)
    print("DECIDER TOTAL", tot, flush=True)
threading.Thread(target=decider).start()
for m in ("moonshotai/kimi-k3.1-pro",):
    st, first, sec, text, think = stream(m, None, "Answer with the word OK.", 90, 2000); print("HELLO", m, st, "first token", first and round(first, 1), "total", round(sec, 1), repr(text[:60]), "thinking", think, flush=True)
    n = next(x for x in nights if x["date"] == "2026-12-24"); st, first, sec, text, think = stream(m, nl.SYSTEM, "\n".join(f"{i}. {h}" for i, h in enumerate(n["headlines"], 1)), 200, 16000)
    print("NIGHT", m, st, "first token", first and round(first, 1), "total", round(sec, 1), "thinking chars", think, "text", len(text), flush=True)
    g = re.search(r"(?s)\{.*\}", text)
    if g:
        p = nl.validate(json.loads(g.group(0)), n["headlines"])
        for s in ("strike", "deal", "gold"):
            for x in p.get(s, []): print("   KIMI", s, "|", x[1], "|", x[0][:80])
