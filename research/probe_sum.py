"""Probe (temporary, Groq only, no OpenRouter key): the sum-up of prompt 3 against prompt 2's on the lines the second probe run kept, each
sum-up three times. Lines are the English the shadow's own judges wrote (ledger, branch llm-shadow). The plain json holds ids and
flags only; every text leaves encrypted (TMP_PROBE_KEY). The `finally` block strips text from the plain rows whatever happens; if
openssl fails the script stops before anything is uploaded. Sends nothing, reads no database."""
import importlib.util, json, os, re, subprocess, sys, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
new, old = load("nl2", "research/news_lens_new2.py"), load("nl1", "research/news_lens_new.py")
G = os.environ["GROQ_API_KEY"]
KEPT = {"2026-12-31": {"strike": [33, 65, 61], "deal": [62]}, "2026-12-27": {"strike": [42], "deal": []},
        "2026-12-28": {"strike": [41], "deal": [55]}, "2026-12-25": {"strike": [41], "deal": []},
        "2026-12-30": {"strike": [15, 31], "deal": []}}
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
def sum_up(mod, lines):
    r = requests.post(mod.URL, headers={"Authorization": f"Bearer {G}"}, timeout=90, json={
        "model": mod.MODELS[1], "temperature": 0, "max_completion_tokens": 600, **mod.MODEL_OPTIONS.get(mod.MODELS[1], {}),
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": mod.SUM_UP}, {"role": "user", "content": "\n".join(f"- {l}" for l in lines)}]})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"]).get("read")
def runs(mod, lines, picked, k=3):
    out = []
    for _ in range(k):
        try: text = sum_up(mod, lines)
        except Exception as e: text = None; print("sum-up error", type(e).__name__, flush=True)
        out.append({"text": text, "chars": len(" ".join(str(text or "").split())), "drop": verdict(mod, text, picked, lines),
                    "stock": bool(STOCK.search(str(text or "")))})
        time.sleep(1)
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
        row["new"] = runs(new, [e for _, e in lines_new], picked_new) if lines_new else []
        row["old"] = runs(old, lines_old, picked_old) if lines_old else []
        secret[d] = {"new_lines": lines_new, "old_lines": lines_old, "new": [r["text"] for r in row["new"]], "old": [r["text"] for r in row["old"]]}
    except Exception as e:
        row["error"] = type(e).__name__
    finally:
        for key in ("new", "old"):
            for r in row.get(key, []): r.pop("text", None)
    rows.append(row); print(d, {k: row.get(k) and [(r["chars"], r["drop"]) for r in row[k]] for k in ("new", "old")}, flush=True)
json.dump(rows, open("probe_sum.json", "w"), ensure_ascii=False)
# gpt-oss on the tone of three nights that have both sums (Groq)
picked = [d for d in secret if secret[d]["new"] and secret[d]["new"][0] and secret[d]["old"] and secret[d]["old"][0]][:3]
ask = ("Below are evenings. For each: English news lines, an OLD short summary and a NEW short summary. The NEW one was asked to read like a "
       "well-informed friend telling you the evening's news: plain short sentences saying who did what; if it says which way things lean, in one full "
       "sentence; no 'the lines show', 'the reports signal', 'mixed signals', 'indicating', 'diplomatic outreach'. Rules for both: only what the lines "
       "say; no advice; no prices; nothing called a strong move.\nFor each evening: (1) does NEW say anything the lines do not say (quote it)? "
       "(2) is NEW more human than OLD; is any wording stiff or stock? (3) would a reader take it as a prediction or advice? (4) the better of OLD and NEW, "
       "one sentence. Critical and short, at most 150 words a night.\n\n")
body = "\n\n".join(f"EVENING {i}\nLINES\n" + "\n".join(f"- {e}" for _, e in secret[d]["new_lines"]) + f"\nOLD: {secret[d]['old'][0]}\nNEW: {secret[d]['new'][0]}" for i, d in enumerate(picked, 1))
try:
    r = requests.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": "Bearer " + G}, timeout=(10, 240),
                      json=dict(model="openai/gpt-oss-120b", temperature=0, max_tokens=4000, messages=[{"role": "user", "content": ask + body}]))
    secret["tone_gptoss"] = r.json()["choices"][0]["message"].get("content") if r.status_code == 200 else None
except Exception as e:
    secret["tone_gptoss"] = None; print("tone review", type(e).__name__, flush=True)
json.dump({"nights_reviewed": picked, "gptoss": bool(secret.get("tone_gptoss"))}, open("probe_sum_reviews.json", "w"))
subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-pass", "env:TMP_PROBE_KEY", "-out", "sum.enc"], input=json.dumps(secret, ensure_ascii=False).encode(), check=True)
