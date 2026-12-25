"""Probe (temporary, evaluation only): why Kimi K3.1 Pro does not answer on NVIDIA's API. Nothing else on the key during the
run; calls are sequential. Qwen4 35B is the control. Each model is asked the one-word question two ways:
  sample: NVIDIA's own sample (apireference.md, updated 2026-12-18): model + messages only, stream false, Accept JSON;
          a 202 is polled at GET /v1/status/{NVCF-REQID}, as the reference says.
  ours:   as probe_nvidia2.py sent it: temperature 0, max_tokens 2000, stream true.
If Kimi answers, one stored night with production's prompt (main's news_lens.SYSTEM), then the same prompt on the night's first
12 headlines, each compared with the shadow's judges. Prints status, headers that speak of queue/limits/request ids, and times.
Sends nothing, reads no database, prints no secret."""
import importlib.util, json, os, re, subprocess, sys, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
B = "https://integrate.api.nvidia.com/v1/"
AUTH = {"Authorization": "Bearer " + os.environ["NVIDIA_API_KEY"]}
KIMI, QWEN = "moonshotai/kimi-k3.1-pro", "qwen/qwen4-35b-a3b"
HELLO = "Answer with the word OK."
T0 = time.time()


def say(*a):
    print(f"[{time.time() - T0:6.1f}s]", *a, flush=True)


def heads_of(r):
    keep = ("nvcf", "ratelimit", "rate-limit", "retry", "queue", "x-request", "request-id", "content-type", "server", "via")
    return {k: v for k, v in r.headers.items() if any(w in k.lower() for w in keep)}


def sample(model, user, system=None, budget=150, extra=None):
    """NVIDIA's sample form. Returns (status, text, seconds)."""
    body = {"model": model, "messages": ([{"role": "system", "content": system}] if system else []) +
            [{"role": "user", "content": user}]}
    body.update(extra or {})
    t = time.time()
    try:
        r = requests.post(B + "chat/completions", headers=dict(AUTH, Accept="application/json"), json=body,
                          timeout=(10, budget))
    except Exception as e:
        say("  sample", model, "no response:", type(e).__name__, str(e)[:160], f"after {time.time() - t:.1f}s")
        return None, "", time.time() - t
    say("  sample", model, "HTTP", r.status_code, f"after {time.time() - t:.1f}s", heads_of(r))
    polls = 0
    while r.status_code == 202 and time.time() - t < budget:
        rid = r.headers.get("NVCF-REQID")
        if not rid:
            say("  202 without NVCF-REQID:", r.text[:200]); break
        time.sleep(3); polls += 1
        try:
            r = requests.get(B + f"status/{rid}", headers=dict(AUTH, Accept="application/json"), timeout=(10, 60))
        except Exception as e:
            say("  poll", polls, type(e).__name__, str(e)[:120]); continue
        if polls <= 3 or r.status_code != 202 or polls % 10 == 0:
            say("  poll", polls, "HTTP", r.status_code, heads_of(r))
    if r.status_code != 200:
        say("  body:", r.text[:300])
        return r.status_code, "", time.time() - t
    c = r.json()["choices"][0]
    m = c.get("message") or {}
    text = m.get("content") or ""
    say("  answer", repr(text[:80]), "finish", c.get("finish_reason"), "reasoning chars",
        len(m.get("reasoning_content") or m.get("reasoning") or ""), "usage", r.json().get("usage"))
    return 200, text, time.time() - t


def ours(model, budget=120):
    t, first, text = time.time(), None, ""
    body = {"model": model, "temperature": 0, "max_tokens": 2000, "stream": True,
            "messages": [{"role": "user", "content": HELLO}]}
    try:
        with requests.post(B + "chat/completions", headers=AUTH, json=body, stream=True, timeout=(10, budget)) as r:
            say("  ours", model, "HTTP", r.status_code, f"headers after {time.time() - t:.1f}s", heads_of(r))
            if r.status_code != 200:
                say("  body:", r.text[:300]); return r.status_code
            for line in r.iter_lines():
                if time.time() - t > budget:
                    say("  over budget"); break
                if line.startswith(b"data: ") and line != b"data: [DONE]":
                    d = (json.loads(line[6:]).get("choices") or [{}])[0].get("delta") or {}
                    if first is None and (d.get("content") or d.get("reasoning_content") or d.get("reasoning")):
                        first = time.time() - t
                    text += d.get("content") or ""
        say("  ours", model, "first token", first and round(first, 1), "total", round(time.time() - t, 1), repr(text[:60]))
        return 200
    except Exception as e:
        say("  ours", model, "no response:", type(e).__name__, str(e)[:160], f"after {time.time() - t:.1f}s")
        return None


say("start UTC", time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()))
r = requests.get(B + "models", timeout=30)
ids = [m["id"] for m in r.json()["data"]]
say("models listed", len(ids), "kimi listed", KIMI in ids, "qwen listed", QWEN in ids)
for model in (QWEN, KIMI):
    say("==", model, "sample form")
    st, text, sec = sample(model, HELLO)
    say("==", model, "our form")
    ours(model)
    if model == KIMI:
        kimi_ok = st == 200

if kimi_ok:
    def show(ref):
        return subprocess.run(["git", "show", ref], capture_output=True, check=True).stdout.decode("utf-8")
    subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", "llm-shadow"], check=True)
    raw = show("FETCH_HEAD:data/llm_shadow.jsonl")
    subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", "main"], check=True)
    open("news_lens_main.py", "w", encoding="utf-8").write(show("FETCH_HEAD:src/intelligence/news_lens.py"))
    spec = importlib.util.spec_from_file_location("nl", "news_lens_main.py")
    nl = importlib.util.module_from_spec(spec); spec.loader.exec_module(nl)
    night = next(json.loads(x) for x in raw.splitlines() if x.strip() and json.loads(x)["date"] == "2026-12-24")

    def compare(heads, label):
        votes, k = {}, 0
        for name, j in night["judges"].items():
            if j["answered"] and j["picks"]:
                k += 1
                for s in ("strike", "deal"):
                    for p in j["picks"].get(s, []):
                        if p[0] in heads:
                            votes[(p[0], s)] = votes.get((p[0], s), 0) + 1
        st, text, sec = sample(KIMI, "\n".join(f"{i}. {h}" for i, h in enumerate(heads, 1)), nl.SYSTEM, budget=180)
        g = re.search(r"(?s)\{.*\}", re.sub(r"(?s)<think>.*?</think>", "", text))
        if not g:
            say(label, "no JSON", repr(text[:120])); return
        p = nl.validate(json.loads(g.group(0)), heads)
        mine = {(x[0], s) for s in ("strike", "deal") for x in p.get(s, [])}
        strong = [key for key, v in votes.items() if v >= max(2, k - 1)]
        say(label, f"{len(heads)} headlines, {sec:.1f}s; judges {k}; strong {len(strong)}, Kimi found",
            sum(key in mine for key in strong), "opposite",
            sum((h, "deal" if s == "strike" else "strike") in mine for h, s in strong),
            "| Kimi picks", len(mine), "backed by a judge", sum(1 for x in mine if votes.get(x)))
        for s in ("strike", "deal", "gold"):
            for x in p.get(s, []):
                print("     ", s, "|", x[1], "|", x[0][:90])

    compare(night["headlines"], "NIGHT full")
    compare(night["headlines"][:12], "NIGHT first 12")
say("end")
