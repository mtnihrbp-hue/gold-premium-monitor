"""Probe (temporary): NVIDIA's hosted models on the shadow's stored nights, with production's prompt and its validation (main's
news_lens). One call a night a model; each model has a time budget. Sends nothing, reads no database."""
import importlib.util, json, os, re, subprocess, sys, threading, time
import requests
sys.stdout.reconfigure(encoding="utf-8"); sys.path.insert(0, "src")
URL = "https://integrate.api.nvidia.com/v1/chat/completions"
MODELS = ["moonshotai/kimi-k3.1-pro", "nvidia/nemotron-3.5-super-vl-120b-a12b", "nvidia/nemotron-3-ultra-550b-a55b", "z-ai/glm-5.3-flash",
          "minimaxai/minimax-m3.1-flash", "stepfun-ai/step-5-preview", "qwen/qwen4-35b-a3b", "thinkingmachines/inkling-2-small"]
NIGHTS, BUDGET, ONE = ("2026-12-24", "2026-12-23", "2026-12-20", "2026-12-19", "2026-12-18"), 330, 240
def show(ref):
    return subprocess.run(["git", "show", ref], capture_output=True, check=True).stdout.decode("utf-8")
subprocess.run(["git", "fetch", "--depth", "1", "origin", "llm-shadow"], check=True); raw = show("FETCH_HEAD:data/llm_shadow.jsonl")
subprocess.run(["git", "fetch", "--depth", "1", "origin", "main"], check=True)
open("news_lens_main.py", "w", encoding="utf-8").write(show("FETCH_HEAD:src/intelligence/news_lens.py"))
spec = importlib.util.spec_from_file_location("nl", "news_lens_main.py"); nl = importlib.util.module_from_spec(spec); spec.loader.exec_module(nl)
nights = {n["date"]: n for n in map(json.loads, filter(str.strip, raw.splitlines()))}
def ref_votes(n):
    votes, k = {}, 0
    for j in n["judges"].values():
        if j["answered"] and j["picks"]:
            k += 1
            for side in ("strike", "deal"):
                for p in j["picks"].get(side, []):
                    votes[(p[0], side)] = votes.get((p[0], side), 0) + 1
    return votes, k
out, lock = {}, threading.Lock()
def run(model):
    start, rows = time.time(), []
    for d in NIGHTS:
        left = BUDGET - (time.time() - start)
        if left < 15: break
        heads = nights[d]["headlines"]; t = time.time(); row = {"date": d}
        try:
            r = requests.post(URL, headers={"Authorization": "Bearer " + os.environ["NVIDIA_API_KEY"]}, timeout=(10, min(ONE, left)), json={
                "model": model, "temperature": 0, "max_tokens": 16000, "messages": [{"role": "system", "content": nl.SYSTEM},
                {"role": "user", "content": "\n".join(f"{i}. {h}" for i, h in enumerate(heads, 1))}]})
            row["http"] = r.status_code
            if r.status_code != 200:
                row["error"] = r.text[:220]
            else:
                c = r.json()["choices"][0]; text = re.sub(r"(?s)<think>.*?</think>", "", c["message"].get("content") or "")
                row["finish"] = c.get("finish_reason"); m = re.search(r"(?s)\{.*\}", text)
                row["picks"] = nl.validate(json.loads(m.group(0)), heads) if m else None
                if not m: row["error"] = "no JSON: " + text[:120]
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {str(e)[:140]}"
        row["s"] = round(time.time() - t, 1); rows.append(row)
        if row.get("http") in (401, 403, 404, 410): break
        time.sleep(2)
    with lock: out[model] = rows
ts = [threading.Thread(target=run, args=(m,), daemon=True) for m in MODELS]
[t.start() for t in ts]; [t.join(BUDGET + ONE) for t in ts]
for model in MODELS:
    rows = out.get(model, []); strong = found = opposite = picks = backed = 0
    for row in rows:
        p = row.get("picks")
        if not p: continue
        votes, k = ref_votes(nights[row["date"]]); mine = {(x[0], s) for s in ("strike", "deal") for x in p.get(s, [])}
        for (h, s), v in votes.items():
            if v >= max(2, k - 1):
                strong += 1; found += (h, s) in mine; opposite += (h, "deal" if s == "strike" else "strike") in mine
        picks += len(mine); backed += sum(1 for x in mine if votes.get(x))
    print(f"## {model} | answered {sum(1 for r in rows if r.get('picks'))}/{len(rows)} | seconds {[r['s'] for r in rows]} | strong {found}/{strong} opposite {opposite} | picks {picks} backed {backed}")
    for r in rows:
        if r.get("error"): print("   ERR", r["date"], r.get("http"), r["error"])
    for r in rows[:2]:
        if r.get("picks"):
            for s in ("strike", "deal", "gold"):
                for x in r["picks"].get(s, []): print(f"   {r['date']} {s:6} | {x[1]} | {x[0][:80]}")
            print("   read:", r["picks"].get("read"))
json.dump(out, open("probe_nvidia.json", "w", encoding="utf-8"), ensure_ascii=False)
