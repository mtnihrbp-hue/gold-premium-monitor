"""Probe (temporary): up to five headlines a side and the sum-up told as a friend would (news_lens_new2.py) on stored nights of the
shadow, against the old prompt (news_lens_new.py, version 2). Six nights, at most 2 OpenRouter requests each (no retry), then one
review request to Nemotron and one on the 3-day words: 14 in all. The log and the plain json hold ids and flags only; every line of text
leaves encrypted (TMP_PROBE_KEY, a temporary secret): this repository is public. Sends nothing, reads no database.
Whatever happens to a night, its `finally` block strips every sum-up's text from the plain rows before they are written, so no text
can reach probe_polish.json; and if openssl fails the script stops before anything is uploaded (the workflow's upload step follows)."""
import importlib.util, json, os, re, subprocess, sys, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
NIGHTS = os.environ.get("NIGHTS", "2026-12-31,2026-12-27,2026-12-28,2026-12-25,2026-12-30,2026-12-26").split(",")
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
new, old = load("nl2", "research/news_lens_new2.py"), load("nl1", "research/news_lens_new.py")
new.FREE_RETRIES, new.DECIDER_TRIES = 0, 1
G, O = os.environ["GROQ_API_KEY"], os.environ["OPENROUTER_API_KEY"]
def show(ref): return subprocess.run(["git", "show", ref], capture_output=True, check=True).stdout.decode("utf-8")
subprocess.run(["git", "fetch", "--depth", "1", "origin", "llm-shadow"], check=True)
nights = {n["date"]: n for n in map(json.loads, filter(str.strip, show("FETCH_HEAD:data/llm_shadow.jsonl").splitlines()))}
NAMES = {"qwen/qwen3.8-27b": "qwen", "openai/gpt-oss-120b": "gptoss", new.FREE_MODELS[0]: "nemotron", new.DECIDER: "decider"}
STOCK = re.compile(r"the (lines|headlines|reports) (show|signal)|mixed signals|indicating|diplomatic outreach|suggests|hints", re.I)
secret = {}          # the text, encrypted at the end
def ids(heads, picks):
    pos = {h: i + 1 for i, h in reversed(list(enumerate(heads)))}
    return {s: [pos[h] for h, _ in (picks or {}).get(s, []) if h in pos] for s in ("strike", "deal")}
def verdict(mod, text, picked, lines):
    """The first rule that drops a sum-up, or None."""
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
def sum_up(mod, system, lines):
    r = requests.post(mod.URL, headers={"Authorization": f"Bearer {G}"}, timeout=90, json={
        "model": mod.MODELS[1], "temperature": 0, "max_completion_tokens": 600, **mod.MODEL_OPTIONS.get(mod.MODELS[1], {}),
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(f"- {en}" for en in lines)}]})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"]).get("read")
def runs(mod, system, lines, picked, k=3):
    out = []
    for _ in range(k):
        try: text = sum_up(mod, system, lines)
        except Exception as e: text = None; print("sum-up error", type(e).__name__, flush=True)
        out.append({"text": text, "chars": len(" ".join(str(text or "").split())), "drop": verdict(mod, text, picked, lines),
                    "stock": bool(STOCK.search(str(text or "")))})
        time.sleep(1)
    return out
rows = []
for d in NIGHTS:
    n = nights.get(d)
    if not n: print(d, "not in the ledger"); continue
    heads, t0 = n["headlines"], time.time(); row = {"date": d}
    try:
        judged = new.collect(heads, G, O, requests.post)
        row["new_judges"] = {NAMES[m]: ids(heads, v) for m, v in judged.items()}
        final = new.settle(heads, judged, G, requests.post)
        row["rule"] = final and final.get("rule")
        row["new_kept"] = ids(heads, final) if final else None
        row["merged"] = len(final.get("merged", [])) if final else None
        pos = {h: i + 1 for i, h in reversed(list(enumerate(heads)))}
        lines_new = [(s, pos.get(h), en) for s in ("strike", "deal") for h, en in (final or {}).get(s, [])]
        vote = n["pairs"].get("vote") or {}
        lines_old = [(s, h, en) for s in ("strike", "deal") for h, en in vote.get(s, [])]
        row["old_kept"] = ids(heads, {s: [tuple(p) for p in vote.get(s, [])] for s in ("strike", "deal")})
        row["lines_old_n"], row["lines_new_n"] = len(lines_old), len(lines_new)
        picked_new = [h for s in ("strike", "deal") for h, _ in (final or {}).get(s, [])]
        en_new = [en for _, _, en in lines_new]; en_old = [en for _, _, en in lines_old]
        picked_old = [h for s in ("strike", "deal") for h, _ in vote.get(s, [])]
        row["new_sum_on_new"] = runs(new, new.SUM_UP, en_new, picked_new) if en_new else []
        row["old_sum_on_old"] = runs(old, old.SUM_UP, en_old, picked_old) if en_old else []
        row["new_sum_on_old_lines"] = runs(new, new.SUM_UP, en_old, picked_old, 1) if en_old else []
        secret[d] = {"new_lines": lines_new, "old_lines": [[s, None, en] for s, _, en in lines_old],
                     "new_sum": [r["text"] for r in row["new_sum_on_new"]], "old_sum": [r["text"] for r in row["old_sum_on_old"]],
                     "new_sum_on_old": [r["text"] for r in row["new_sum_on_old_lines"]],
                     "headlines_new_only": [[s, pos.get(h), h] for s in ("strike", "deal") for h, _ in (final or {}).get(s, [])]}
    except Exception as e:
        row["error"] = type(e).__name__
    finally:                # whatever happened, no text stays in the plain row: the repository is public
        for key in ("new_sum_on_new", "old_sum_on_old", "new_sum_on_old_lines"):
            for r in row.get(key, []): r.pop("text", None)
    row["seconds"] = round(time.time() - t0, 1); rows.append(row)
    print(d, row.get("rule"), row.get("new_kept") and {k: len(v) for k, v in row["new_kept"].items()}, row["seconds"], "s", flush=True)
json.dump(rows, open("probe_polish.json", "w"), ensure_ascii=False)
# two reviewers on the tone: three nights that have lines, the old and the new sum-up side by side (one OpenRouter request)
picked = [d for d in NIGHTS if d in secret and secret[d]["new_sum"] and secret[d]["new_sum"][0] and secret[d]["old_sum"] and secret[d]["old_sum"][0]][:3]
tone_ask = ("Below are three evenings. For each: English news lines (toward a US or Israeli strike on Iran, or toward a deal with Iran), an OLD short "
            "summary and a NEW short summary of those lines. The NEW one was asked to read like a well-informed friend telling you the evening's news: plain, short "
            "sentences saying who did what and which way it leans; no 'the lines show', 'the reports signal', 'mixed signals', 'indicating', 'diplomatic outreach'. "
            "Rules for both: say only what the lines say; no advice; no prices; no line called a strong move.\n"
            "For each evening answer: (1) does NEW say anything the lines do not say (quote it)? (2) is NEW more human than OLD, and is any of its wording "
            "stiff or stock? (3) would a reader in Iran on a phone take it as a prediction or advice? (4) the better of OLD and NEW and why in one sentence. "
            "Be critical and short, at most 200 words a night. Plain English.\n\n")
body = "\n\n".join(f"EVENING {i}\nLINES\n" + "\n".join(f"- {en}" for _, _, en in secret[d]["new_lines"]) + f"\nOLD: {secret[d]['old_sum'][0]}\nNEW: {secret[d]['new_sum'][0]}" for i, d in enumerate(picked, 1))
reviews = {"nights_reviewed": picked}
def chat(url, key, model, ask, **extra):
    try:
        r = requests.post(url, headers={"Authorization": "Bearer " + key}, timeout=(10, 240), json=dict(model=model, temperature=0, messages=[{"role": "user", "content": ask}], **extra))
        if r.status_code != 200: print("review", model, "HTTP", r.status_code, flush=True); return None
        return r.json()["choices"][0]["message"].get("content") or None
    except Exception as e: print("review", model, type(e).__name__, flush=True); return None
if picked:
    secret["tone_gptoss"] = chat("https://api.groq.com/openai/v1/chat/completions", G, "openai/gpt-oss-120b", tone_ask + body, max_tokens=4000)
    secret["tone_nemotron"] = chat("https://openrouter.ai/api/v1/chat/completions", O, "nvidia/nemotron-3.5-super-vl:free", tone_ask + body, max_tokens=12000, reasoning={"max_tokens": 4000})
    reviews["tone"] = {"gptoss": bool(secret["tone_gptoss"]), "nemotron": bool(secret["tone_nemotron"])}
# the 3-day words: public proposals, not a night's text
ASK3 = """A nightly phone message about Iranian 18K gold has a block NEXT 3 DAYS. The reader is one private person in Iran, not a native English speaker, who decides alone whether to buy, hold or sell physical gold. Tonight's 18K price is 25.19M toman. The lines below are the final text.
Every night:
From tonight's 25.19M, 18K usually lands between 24.49M (-2.8%) and 26.43M (+4.9%) in 3 days: 8 times in 10 since 2018.
Only in fast weeks:
18K is moving faster than usual this week. In weeks like this it stayed inside this range only 7 times in 10.
Questions: (1) Would this reader take "From tonight's 25.19M, 18K usually lands between ... and ..." as a forecast that the price will rise (or fall)? Yes or no, and why in two sentences. (2) Is any word unclear or misleading? (3) Is it clear the second line is a warning about the first? Suggest a better wording only where needed, at most 40 words. Be critical and short, at most 150 words in all."""
print("##### 3-day words, gpt-oss", flush=True); t = chat("https://api.groq.com/openai/v1/chat/completions", G, "openai/gpt-oss-120b", ASK3, max_tokens=3000); print(t, "\n#####", flush=True)
print("##### 3-day words, nemotron", flush=True); t = chat("https://openrouter.ai/api/v1/chat/completions", O, "nvidia/nemotron-3.5-super-vl:free", ASK3, max_tokens=12000, reasoning={"max_tokens": 4000}); print(t, "\n#####", flush=True)
json.dump(reviews, open("probe_polish_reviews.json", "w"))
subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-pass", "env:TMP_PROBE_KEY", "-out", "polish.enc"], input=json.dumps(secret, ensure_ascii=False).encode(), check=True)
