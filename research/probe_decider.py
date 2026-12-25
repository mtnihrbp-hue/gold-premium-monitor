"""Probe (temporary): pplx-decider v1.3 (free, OpenRouter's Decisions API) on the shadow's stored nights. Two rounds a
night, one `choice` question per headline (strike / deal / neither); compared with the stored judges' picks. Sends
nothing, reads no database."""
import json, os, subprocess, sys, time
import requests
sys.stdout.reconfigure(encoding="utf-8")
URL, MODEL = "https://openrouter.ai/api/v1/decisions", "perplexity/pplx-decider-v1.3:free"
CRITERIA = {
 "strike": "The headline reports a step that makes a US or Israeli strike on Iran, or the war's return, MORE likely: military moves and deployments, threats and ultimatums, talks failing or broken off, attacks, sanctions snapping back.",
 "deal": "The headline reports a step that makes talks, a deal or de-escalation more likely, or a strike LESS likely: talks under way, mediation, offers, a ceasefire kept, a vote, court, public opposition or ally that limits a war.",
 "neither": "Commentary with no step either way, prices and markets alone, domestic news, or unsure."}
subprocess.run(["git", "fetch", "--depth", "1", "origin", "llm-shadow"], check=True)
raw = subprocess.run(["git", "show", "FETCH_HEAD:data/llm_shadow.jsonl"], capture_output=True, check=True).stdout.decode("utf-8")
nights = [json.loads(x) for x in raw.splitlines() if x.strip()]
def ask(heads):
    body = {"model": MODEL, "state": {"about": "Numbered headlines from Iranian news channels (Persian), from the last day.",
            "headlines": {f"h{i}": h for i, h in enumerate(heads, 1)}},
            "questions": {f"h{i}": {"type": "choice", "instructions": f"Which way does headline h{i} point?", "criteria": CRITERIA}
                          for i in range(1, len(heads) + 1)}}
    t = time.time()
    r = requests.post(URL, headers={"Authorization": "Bearer " + os.environ["OPENROUTER_API_KEY"]}, json=body, timeout=120)
    return r.status_code, round(time.time() - t, 1), (r.json() if r.status_code == 200 else r.text[:600])
def top(answers, heads, side, n=3):
    rows = [((answers.get(f"h{i}") or {}).get("probabilities", {}).get(side, 0), i) for i in range(1, len(heads) + 1)
            if (answers.get(f"h{i}") or {}).get("choice") == side]
    return [(i, round(p, 2)) for p, i in sorted(rows, reverse=True)[:n]], len(rows)
out, tot = [], {"strong": 0, "found": 0, "top3": 0, "opposite": 0, "picks": 0, "backed": 0, "flips": 0, "asked": 0}
for night in nights:
    heads, votes, answering = night["headlines"], {}, 0
    for judge in night["judges"].values():
        if judge["answered"] and judge["picks"]:
            answering += 1
            for side in ("strike", "deal"):
                for p in judge["picks"].get(side, []):
                    votes[(p[0], side)] = votes.get((p[0], side), 0) + 1
    rounds = []
    for _ in range(2):
        code, secs, got = ask(heads)
        if code != 200:
            print(night["date"], "HTTP", code, secs, got); time.sleep(5)
            if not out and not rounds: sys.exit(1)
            continue
        rounds.append(got); a = got["answers"]
        s, ns = top(a, heads, "strike"); d, nd = top(a, heads, "deal")
        print(f"## {night['date']} {secs}s answered {len(a)}/{len(heads)} strike {ns} deal {nd} usage {got.get('usage')}")
        time.sleep(4)
    if not rounds: continue
    a = rounds[0]["answers"]; pick = {"strike": top(a, heads, "strike")[0], "deal": top(a, heads, "deal")[0]}
    for (h, side), v in sorted(votes.items(), key=lambda x: -x[1]):
        i = next((k for k, x in enumerate(heads, 1) if x == h), None)
        if i is None: continue
        c = (a.get(f"h{i}") or {}).get("choice")
        if v >= max(2, answering - 1):
            tot["strong"] += 1; tot["found"] += c == side; tot["top3"] += i in [x for x, _ in pick[side]]
            tot["opposite"] += c not in (side, "neither", None)
        print(f"   judges {v}/{answering} {side:6} decider {c:8} {(a.get(f'h{i}') or {}).get('probabilities')} | {h[:110]}")
    for side in ("strike", "deal"):
        for i, p in pick[side]:
            v = votes.get((heads[i - 1], side), 0); tot["picks"] += 1; tot["backed"] += v >= 1
            print(f"   DECIDER {side:6} {p} judges {v}/{answering} | {heads[i-1][:130]}")
    if len(rounds) == 2:
        for k in a:
            tot["asked"] += 1; tot["flips"] += a[k].get("choice") != (rounds[1]["answers"].get(k) or {}).get("choice")
    out.append({"date": night["date"], "rounds": rounds})
print("TOTAL", tot)
json.dump(out, open("probe_decider.json", "w", encoding="utf-8"), ensure_ascii=False)
