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
KEPT = {"2026-12-31": {"strike": [33, 65, 61], "deal": [62]}, "2026-12-28": {"strike": [41], "deal": [55]},
        "2026-12-25": {"strike": [41], "deal": []}, "2026-12-30": {"strike": [15, 31], "deal": []}}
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
        "messages": [{"role": "system", "content": mod.SUM_UP}, {"role": "user", "content": "\n".join(f"- {l}" for l in lines)}]})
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
        row["lone"] = new._lone(sides) is not None            # the final code does not call the model on a lone line
        row["new"] = runs(new, [e for _, e in lines_new], picked_new) if lines_new and not row["lone"] else []
        row["old"] = runs(old, [e for _, e in lines_new], picked_new, 1) if lines_new and not row["lone"] else []
        secret[d] = {"new_lines": lines_new, "old_lines": lines_old, "new": [r["text"] for r in row["new"]], "old": [r["text"] for r in row["old"]]}
    except Exception as e:
        row["error"] = type(e).__name__
    finally:
        for key in ("new", "old"):
            for r in row.get(key, []): r.pop("text", None)
    rows.append(row); print(d, {k: row.get(k) and [(r["chars"], r["drop"]) for r in row[k]] for k in ("new", "old")}, flush=True)
json.dump(rows, open("probe_sum.json", "w"), ensure_ascii=False)
# the tone review: gpt-oss (Groq) and ONE request to Nemotron (OpenRouter), the same ask; the two fixed sentences of a lone line included
picked = [d for d in secret if secret[d]["new"] and secret[d]["new"][0] and secret[d]["old"] and secret[d]["old"][0]][:3]
ask = ("Below are evenings from a phone news message about Iran. Each has English news lines and a short summary under 'In short'. For evenings that "
       "have an OLD and a NEW summary: the NEW one was asked to read like a well-informed friend telling you the evening's news (plain short sentences "
       "saying who did what; the lean, if said, in one full sentence; never 'the lines show', 'the reports signal', 'mixed signals', 'indicating', "
       "'diplomatic outreach', never the word 'should'). Rules for both: only what the lines say; no advice; no prices; nothing called a strong move. "
       "Two evenings have ONE line only, and the message then prints a FIXED sentence instead of a summary.\n"
       "Answer for each evening: (1) does the summary say anything the lines do not say (quote it)? (2) is NEW more human than OLD; is any wording stiff "
       "or stock? (3) would a reader in Iran on a phone take it as a prediction or advice? (4) for OLD/NEW evenings, the better of the two in one "
       "sentence; for the fixed sentences, does it tell the reader something, or is it better to print the line alone? Critical and short, at most "
       "120 words an evening. Plain English.\n\n")
parts = [f"EVENING {i}\nLINES\n" + "\n".join(f"- {e}" for _, e in secret[d]["new_lines"]) + f"\nOLD: {secret[d]['old'][0]}\nNEW: {secret[d]['new'][0]}" for i, d in enumerate(picked, 1)]
parts.append("EVENING 4 (one line only)\nLINES\n- Israel Channel 12: Israel preparing military campaign to support US naval blockade\nIN SHORT (fixed): " + new.LONE["strike"])
parts.append("EVENING 5 (one line only)\nLINES\n- Talks resume in Oman next week, says the envoy\nIN SHORT (fixed): " + new.LONE["deal"])
body = "\n\n".join(parts)
def chat(url, key, model, **extra):
    try:
        r = requests.post(url, headers={"Authorization": "Bearer " + key}, timeout=(10, 240), json=dict(model=model, temperature=0, messages=[{"role": "user", "content": ask + body}], **extra))
        print("tone review", model, "HTTP", r.status_code, {h: r.headers.get(h) for h in HDR if r.headers.get(h) is not None}, flush=True)
        return r.json()["choices"][0]["message"].get("content") if r.status_code == 200 else None
    except Exception as e:
        print("tone review", model, type(e).__name__, flush=True); return None
time.sleep(GAP)
secret["tone_gptoss"] = chat("https://api.groq.com/openai/v1/chat/completions", G, "openai/gpt-oss-120b", max_tokens=4000)
secret["tone_nemotron"] = chat("https://openrouter.ai/api/v1/chat/completions", os.environ["OPENROUTER_API_KEY"], "nvidia/nemotron-3.5-super-vl:free", max_tokens=12000, reasoning={"max_tokens": 4000})
json.dump({"nights_reviewed": picked, "http_codes": LOG, "gptoss": bool(secret["tone_gptoss"]), "nemotron": bool(secret["tone_nemotron"])}, open("probe_sum_reviews.json", "w"))
subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-pass", "env:TMP_PROBE_KEY", "-out", "sum.enc"], input=json.dumps(secret, ensure_ascii=False).encode(), check=True)
