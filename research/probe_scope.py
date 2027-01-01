"""Probe (temporary): the lens's new prompt (scope, once rule, sum-up limits; news_lens_new.py) on stored nights of the
shadow, against what the old prompt picked on the same night (the ledger's own record). Asks the four judges once each a
night: at most 2 OpenRouter requests a night (no retry). Writes ids only: headline numbers, flags and names a sum-up used; never a
headline or a line of text. Sends nothing, reads no database."""
import importlib.util, json, os, re, subprocess, sys, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
NIGHTS = os.environ.get("NIGHTS", "2026-12-27,2026-12-30,2026-12-29,2026-12-31,2026-12-28,2026-12-26,2026-12-25").split(",")
def show(ref):
    return subprocess.run(["git", "show", ref], capture_output=True, check=True).stdout.decode("utf-8")
subprocess.run(["git", "fetch", "--depth", "1", "origin", "llm-shadow"], check=True)
raw = show("FETCH_HEAD:data/llm_shadow.jsonl")
spec = importlib.util.spec_from_file_location("nl", "research/news_lens_new.py"); nl = importlib.util.module_from_spec(spec); spec.loader.exec_module(nl)
nl.FREE_RETRIES, nl.DECIDER_TRIES = 0, 1          # the free allowance is shared: one request each, never a second
nights = {n["date"]: n for n in map(json.loads, filter(str.strip, raw.splitlines()))}
NAMES = {"qwen/qwen3.8-27b": "qwen", "openai/gpt-oss-120b": "gptoss", nl.FREE_MODELS[0]: "nemotron", nl.DECIDER: "decider"}
G, O = os.environ["GROQ_API_KEY"], os.environ["OPENROUTER_API_KEY"]
sums = []
class Post:
    """requests.post that keeps the sum-up replies' raw text for the flags (never written out)."""
    def __call__(self, url, **kw):
        r = requests.post(url, **kw)
        try:
            body = kw["json"]
            if body.get("messages") and body["messages"][0]["content"] == nl.SUM_UP and r.status_code == 200:
                sums.append(json.loads(r.json()["choices"][0]["message"]["content"]).get("read"))
        except Exception: pass
        return r
def ids(heads, picks):
    pos = {h: i + 1 for i, h in reversed(list(enumerate(heads)))}
    return {s: [pos[h] for h, _ in (picks or {}).get(s, []) if h in pos] for s in ("strike", "deal")}
def old_judges(n, heads):
    return {name: ids(heads, {s: [tuple(p) for p in (j.get("picks") or {}).get(s, [])] for s in ("strike", "deal")}) for name, j in n["judges"].items() if j.get("answered")}
out = []
for d in NIGHTS:
    n = nights.get(d)
    if not n: print(d, "not in the ledger"); continue
    heads, t0 = n["headlines"], time.time(); sums.clear()
    row = {"date": d, "headlines": len(heads), "old_judges": old_judges(n, heads), "old_kept": ids(heads, (n["pairs"].get("vote") or {}))}
    try:
        judged = nl.collect(heads, G, O, Post())
        row["new_judges"] = {NAMES[m]: ids(heads, v) for m, v in judged.items()}
        final = nl.settle(heads, judged, G, Post())
        row["new_kept"] = ids(heads, final) if final else None
        row["rule"] = final and final.get("rule")
        row["merged"] = final and [[ids(heads, {"strike": [(a, "")]})["strike"][0], ids(heads, {"strike": [(b, "")]})["strike"][0]] for a, b in final.get("merged", [])]
        row["read_kept"] = bool(final and final.get("read"))
        flags = []
        for text in sums[:1]:
            text = " ".join(str(text or "").split()); lines = [en for s in ("strike", "deal") for _, en in (final or {}).get(s, [])]
            flags.append({"chars": len(text), "strong": sorted({m.group(0).lower() for m in nl.STRONG.finditer(text)}),
                          "unknown_names": sorted(nl._names(text, True) - nl._names(" ".join(lines)) - {w.lower() for l in lines for w in re.findall(r"[A-Za-z]+", l)} - nl.SCOPE_NAMES)})
        row["sum_up"] = flags
        row["old_read"] = bool((n["pairs"].get("vote") or {}).get("read"))
    except Exception as e:
        row["error"] = type(e).__name__
    row["seconds"] = round(time.time() - t0, 1)
    out.append(row); print(d, row.get("rule"), row.get("new_kept") and {k: len(v) for k, v in row["new_kept"].items()}, row["seconds"], "s", flush=True)
json.dump(out, open("probe_scope.json", "w"), ensure_ascii=False)
