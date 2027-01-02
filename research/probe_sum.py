"""Probe (temporary; Groq for the sum-ups, ONE OpenRouter request for Nemotron's tone review): the final sum-up prompt three times on the
lines the second probe run kept, at least 15 s apart, every HTTP code and Groq's rate-limit headers logged; then the tone review with the two
fixed sentences of a lone line. The old prompt once for comparison. Lines are the English the shadow's own judges wrote (ledger, branch llm-shadow). The plain json holds ids and
flags only; every text leaves encrypted (TMP_PROBE_KEY). The `finally` block strips text from the plain rows whatever happens; if
openssl fails the script stops before anything is uploaded. Sends nothing, reads no database."""
import importlib.util, json, os, re, subprocess, sys, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
new, old = load("nl2", "research/news_lens_new2.py"), load("nl1", "research/news_lens_new.py")
G = os.environ["GROQ_API_KEY"]
KEPT = {"2026-12-31": {"strike": [33, 65, 61], "deal": [62]}}
GAP = 15.5
HDR = ("x-ratelimit-limit-requests", "x-ratelimit-remaining-requests", "x-ratelimit-limit-tokens", "x-ratelimit-remaining-tokens",
       "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens", "retry-after")
def show(ref): return subprocess.run(["git", "show", ref], capture_output=True, check=True).stdout.decode("utf-8")
subprocess.run(["git", "fetch", "--depth", "1", "origin", "llm-shadow"], check=True)
nights = {n["date"]: n for n in map(json.loads, filter(str.strip, show("FETCH_HEAD:data/llm_shadow.jsonl").splitlines()))}
STOCK = re.compile(r"the (lines|headlines|reports) (show|signal)|mixed signals|indicating|diplomatic outreach|suggests|hints", re.I)
def en(night, i):
    for v in night["judges"].values():
        for m in re.finditer(r'"id":\s*(\d+),\s*"en":\s*"((?:[^"\\]|\\.)*)"', v.get("raw") or ""):
            if int(m.group(1)) == i: return json.loads('"' + m.group(2) + '"')
def verdict(mod, text, picked, lines):
    t = " ".join(str(text or "").split())
    if not t: return "empty"
    if len(t) < 20: return "short"
    if len(t) > mod.READ_LIMIT: return "long"
    if mod.ADVICE.search(t): return "advice"
    if mod.STRONG.search(t): return "strong"
    if not mod._numbers(t) <= set().union(*(mod._numbers(h) for h in picked)): return "number"
    ab = getattr(mod, "ABBREVIATIONS", None) or new.ABBREVIATIONS
    lowered = {w.lower() for l in lines for w in re.findall(r"[A-Za-z]+", ab.sub(lambda m: "".join(g for g in m.groups() if g), l))}
    if not mod._names(t, skip_first=True) <= (mod._names(" ".join(lines)) | mod.SCOPE_NAMES | lowered): return "name"
    if hasattr(mod, "_first_words_unknown") and mod._first_words_unknown(t, lines): return "first_word"
    return None
LOG = []
def sum_up(mod, lines):
    r = requests.post(mod.URL, headers={"Authorization": f"Bearer {G}"}, timeout=90, json={
        "model": mod.MODELS[1], "temperature": 0, "max_completion_tokens": 600, **mod.MODEL_OPTIONS.get(mod.MODELS[1], {}),
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": mod.SUM_UP}, {"role": "user", "content": (mod._sum_input(lines) if hasattr(mod, "_sum_input") else "\n".join(f"- {l}" for l in lines))}]})
    LOG.append(r.status_code)
    print("HTTP", r.status_code, {h: r.headers.get(h) for h in HDR if r.headers.get(h) is not None}, flush=True)
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"]).get("read")
def runs(mod, lines, picked, k=3):
    out = []
    for _ in range(k):
        try: text = sum_up(mod, lines)
        except Exception as e: text = None; print("sum-up error", type(e).__name__, flush=True)
        out.append({"text": text, "chars": len(" ".join(str(text or "").split())), "drop": verdict(mod, text, picked, lines),
                    "stock": bool(STOCK.search(str(text or "")))})
        time.sleep(GAP)
    return out
rows, secret = [], {}
for d, kept in KEPT.items():
    n = nights[d]; row = {"date": d}
    try:
        ids = [i for s in ("strike", "deal") for i in kept[s]]
        lines_new = [(i, en(n, i)) for i in ids]
        row["no_english"] = [i for i, e in lines_new if not e]
        lines_new = [(i, e) for i, e in lines_new if e]
        vote = n["pairs"].get("vote") or {}
        lines_old = [e for s in ("strike", "deal") for h, e in vote.get(s, [])]
        picked_old = [h for s in ("strike", "deal") for h, _ in vote.get(s, [])]
        picked_new = [n["headlines"][i - 1] for i, _ in lines_new]
        row["lines_new_n"], row["lines_old_n"] = len(lines_new), len(lines_old)
        sides = {s_: [(n["headlines"][i - 1], e) for i, e in lines_new if i in kept[s_]] for s_ in ("strike", "deal")}
        row["lone"] = bool(new._lone(sides))            # the final code does not call the model on a lone line
        row["new"] = runs(new, [e for _, e in lines_new], picked_new) if lines_new and not row["lone"] else []
        row["old"] = []
        secret[d] = {"new_lines": lines_new, "old_lines": lines_old, "new": [r["text"] for r in row["new"]], "old": [r["text"] for r in row["old"]]}
    except Exception as e:
        row["error"] = type(e).__name__
    finally:
        for key in ("new", "old"):
            for r in row.get(key, []): r.pop("text", None)
    rows.append(row); print(d, {k: row.get(k) and [(r["chars"], r["drop"]) for r in row[k]] for k in ("new", "old")}, flush=True)
json.dump(rows, open("probe_sum.json", "w"), ensure_ascii=False)
json.dump({"http_codes": LOG}, open("probe_sum_reviews.json", "w"))
subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-pass", "env:TMP_PROBE_KEY", "-out", "sum.enc"], input=json.dumps(secret, ensure_ascii=False).encode(), check=True)
