"""Temporary probe (SP-D 130.5, 2026-12-13): free models on OpenRouter against the Groq models in use, on three of our
own tasks. Sends nothing anywhere but the model APIs; prints every answer; writes probe_lens_models.json.
  A. review a message line that has a known flaw (the row above shows a premium; the line calls it a discount)
  B. pick, from eight Persian headlines, those about a strike on Iran or a deal (known labels)
  C. translate three Persian headlines into English
"""
import json, os, sys, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
GROQ = "https://api.groq.com/openai/v1/chat/completions"
OR = "https://openrouter.ai/api/v1/chat/completions"
MODELS = [
    ("gpt-oss-120b (Groq, in use)", GROQ, "openai/gpt-oss-120b", "GROQ_API_KEY", {"reasoning_effort": "medium"}),
    ("Qwen 3.8 27B (Groq, in use)", GROQ, "qwen/qwen3.8-27b", "GROQ_API_KEY", {"reasoning_format": "hidden"}),
    ("Muse Ember 1.1 (OpenRouter free)", OR, "meta/muse-ember-1.1:free", "OPENROUTER_API_KEY", {}),
    ("Nemotron 3.5 Super VL (OpenRouter free)", OR, "nvidia/nemotron-3.5-super-vl:free", "OPENROUTER_API_KEY", {}),
    ("Nemotron 3 Ultra 550B (OpenRouter free)", OR, "nvidia/nemotron-3-ultra-550b-a55b:free", "OPENROUTER_API_KEY", {}),
    ("Gemma 4 31B (OpenRouter free)", OR, "google/gemma-4-31b-it:free", "OPENROUTER_API_KEY", {}),
]
HEADLINES = [
    ("ترامپ: اگر ایران به میز مذاکره بازنگردد، گزینه نظامی روی میز است", "strike"),
    ("عراقچی: پیام‌های تازه‌ای از طریق عمان درباره توافق هسته‌ای رد و بدل شده است", "deal"),
    ("قیمت سکه امامی امروز ۱۵۰ هزار تومان کاهش یافت", "neither"),
    ("ارتش اسرائیل رزمایش هوایی گسترده‌ای با شبیه‌سازی حمله به اهداف دوردست برگزار کرد", "strike"),
    ("گروسی برای گفت‌وگو درباره بازگشت بازرسان آژانس به تهران سفر می‌کند", "deal"),
    ("استقلال در دیدار حساس لیگ برتر مقابل پرسپولیس به تساوی رسید", "neither"),
    ("نماینده آمریکا در سازمان ملل: صبر ما در برابر برنامه موشکی ایران حدی دارد", "strike"),
    ("بانک مرکزی ساعت معاملات شبانه تتر را تغییر داد", "neither"),
]
TASKS = {
 "A_review": ("You review one line of a Telegram message for Iranian retail 18K-gold investors before it is sent. Be "
              "demanding. Answer JSON only: {\"problems\": [\"...\"], \"better\": \"<one better line, same facts>\"}",
              "The row directly above this line reads: \"Premium +0.4% (18K above its fair value)\".\n"
              "The line: \"Dollar not yet updated today: this discount may be off by about half a point until 13:00.\""),
 "B_pick": ("You sort news headlines for an evening note on Iran. Label each headline 'strike' (toward a military strike "
            "on Iran or Iranian targets), 'deal' (toward a nuclear or diplomatic deal) or 'neither'. Answer JSON only: "
            "{\"labels\": [\"strike|deal|neither\", ... one per headline in order]}",
            "\n".join(f"{i + 1}. {h}" for i, (h, _) in enumerate(HEADLINES))),
 "C_translate": ("Translate each Persian headline into plain English for a phone reader. Keep every name and number; add "
                 "nothing. Answer JSON only: {\"english\": [\"...\", ...]}",
                 "\n".join(f"{i + 1}. {h}" for i, (h, _) in enumerate([HEADLINES[1], HEADLINES[3], HEADLINES[7]]))),
}

def ask(url, model, keyname, extra, system, user):
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2, "max_tokens": 2000, **extra}
    t = time.time()
    try:
        r = requests.post(url, json=body, headers={"Authorization": f"Bearer {os.environ.get(keyname, '')}"}, timeout=180)
        dt = round(time.time() - t, 1)
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}: {r.text[:200]}", "seconds": dt}
        return {"answer": (r.json()["choices"][0]["message"].get("content") or "").strip(), "seconds": dt}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {str(e)[:200]}", "seconds": round(time.time() - t, 1)}

def labels_score(answer):
    try:
        txt = answer[answer.index("{"): answer.rindex("}") + 1]
        got = json.loads(txt)["labels"]
        return sum(1 for g, (_, want) in zip(got, HEADLINES) if str(g).strip().lower() == want), got
    except Exception:  # noqa: BLE001
        return None, None

out = {}
for name, url, model, keyname, extra in MODELS:
    out[name] = {}
    for task, (system, user) in TASKS.items():
        res = ask(url, model, keyname, extra, system, user)
        if task == "B_pick" and "answer" in res:
            res["correct_of_8"], res["labels"] = labels_score(res["answer"])
        out[name][task] = res
        print(f"\n===== {name} | {task} | {res.get('seconds')}s")
        print(res.get("error") or res["answer"][:1500])
        if task == "B_pick":
            print("CORRECT OF 8:", res.get("correct_of_8"))
        time.sleep(3)
print("\n===== SUMMARY: headline labels correct of 8")
for name in out:
    print(f"{name}: {out[name]['B_pick'].get('correct_of_8')}  (errors: "
          f"{[t for t, r in out[name].items() if 'error' in r]})")
json.dump(out, open("probe_lens_models.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
