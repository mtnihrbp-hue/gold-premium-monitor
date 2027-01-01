"""Probe (temporary): the two reviewers on a few proposed lines for the nightly message. Public wording only."""
import os, sys, threading, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
ASK = """A nightly phone message about Iranian gold has a block called THE EVENT. It shows real-money odds from a prediction market. The reader is one person in Iran, not a native English speaker.
What the market settles on: it pays "No" only if the United States carries out an air strike or a surface-to-surface missile strike that hits Iran's own land before the end of the named day. Israel's strikes, Iran's own attacks, naval gunfire, ground raids, cyber attacks and threats do not count. 13 Dey is two days away, 25 Dey is two weeks away.

Line in use now:
A) Ceasefire holds to 13 Dey: 83 in 100; to 25 Dey: 46 in 100
Proposals:
B) No US air or missile strike on Iran to 13 Dey: 83 in 100; to 25 Dey: 46 in 100
C) Chance of no US strike on Iran: 83 in 100 up to 13 Dey, 46 in 100 up to 25 Dey

When there are no odds to show, one of these prints:
1) market list read, no such market exists: No market priced the ceasefire tonight.
2) the website could not be read: The ceasefire odds could not be read tonight.
3) markets exist but were renamed and our program did not understand them: The ceasefire market's wording was not recognised tonight.
4) markets exist, but all end within two days: No ceasefire market ends two or more days ahead tonight.

For A, B and C: is it true to what the market settles on, and could this reader misread it? Which is best, or give one better line of at most 90 characters.
For 1 to 4: is each true and clear to this reader? Give a better line, at most 70 characters, only where needed.
Be critical and short: at most 250 words. Plain English."""
def ask(name, url, key, body):
    for i in range(3):
        t = time.time()
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + key}, json=dict(body, messages=[{"role": "user", "content": ASK}], temperature=0), timeout=(10, 240))
            if r.status_code == 200:
                text = r.json()["choices"][0]["message"].get("content") or ""
                print(f"##### {name} {time.time() - t:.0f} s\n{text}\n#####", flush=True)
                if text: return
            else: print("#####", name, "HTTP", r.status_code, flush=True)
        except Exception as e: print("#####", name, type(e).__name__, flush=True)
        time.sleep(20)
T = [threading.Thread(target=ask, args=a) for a in (
    ("gpt-oss-120b", "https://api.groq.com/openai/v1/chat/completions", os.environ["GROQ_API_KEY"], {"model": "openai/gpt-oss-120b", "max_tokens": 4000}),
    ("nemotron-3.5-super", "https://openrouter.ai/api/v1/chat/completions", os.environ["OPENROUTER_API_KEY"], {"model": "nvidia/nemotron-3.5-super-vl:free", "max_tokens": 12000, "reasoning": {"max_tokens": 4000}}))]
[x.start() for x in T]; [x.join() for x in T]
