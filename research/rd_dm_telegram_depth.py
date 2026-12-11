"""D4: how far back each channel's public page (t.me/s/<channel>) reaches, read through Psiphon's HTTP proxy, and how
much of it research already holds (RD_DATA_MAP.md section 6).

For each channel: the newest page (today's last post), the page before the oldest post held in
research/data/telegram/<channel>.jsonl.gz (does the history go further back?), and the page before id 40 (the
channel's first posts: t.me/s answers ?before=N with the posts just below N). A few requests a channel, nothing stored
but the summary. -> research/data/rd_dm/telegram_depth.json

    python research/rd_dm_telegram_depth.py <psiphon http port> [channel ...]
"""
import gzip
import json
import os
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from collector.news.telegram_channels import BASE, HEADERS, page_messages  # noqa: E402

DATA = os.path.join(HERE, "data")
CHANNELS = ["betasahm1", "bidarbourse", "bourse24ir", "fundbase_ir", "khabarfouri", "trade_fundd"]
sys.stdout.reconfigure(encoding="utf-8")


def fetch(s, channel, before=None):
    for k in range(4):
        try:
            r = s.get(BASE.format(channel=channel), params={"before": before} if before else None, headers=HEADERS,
                      timeout=(15, 40))
            if r.status_code == 429:
                time.sleep(int(r.headers.get("Retry-After", 10)) + 1)
                continue
            r.raise_for_status()
            return page_messages(r.text, channel)
        except requests.RequestException as e:
            err = e
            time.sleep(3 * (k + 1))
    raise RuntimeError(f"{channel} before {before}: {err}")


def span(msgs):
    if not msgs:
        return None
    ats = sorted(m["at"] if isinstance(m["at"], str) else m["at"].isoformat() for m in msgs)
    ids = sorted(int(m["id"]) for m in msgs)
    return {"n": len(msgs), "first_at": ats[0], "last_at": ats[-1], "first_id": ids[0], "last_id": ids[-1]}


def main(port, channels):
    s = requests.Session()
    s.trust_env = False
    s.proxies = {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}
    out = {}
    for ch in channels:
        held = [json.loads(l) for l in gzip.open(os.path.join(DATA, "telegram", f"{ch}.jsonl.gz"), "rt",
                                                  encoding="utf-8")]
        oldest = min(int(m["id"]) for m in held)
        rec = {"held": span(held)}
        rec["newest_page"] = span(fetch(s, ch))
        time.sleep(1)
        rec["before_oldest_held"] = span(fetch(s, ch, oldest))
        time.sleep(1)
        rec["first_posts"] = span(fetch(s, ch, 40))
        time.sleep(1)
        out[ch] = rec
        print(f"{ch}: held {rec['held']['first_at'][:10]}..{rec['held']['last_at'][:10]}"
              f" | today's page ends {rec['newest_page']['last_at'][:16] if rec['newest_page'] else '-'}"
              f" | before the oldest held: {rec['before_oldest_held']['first_at'][:10] if rec['before_oldest_held'] else 'nothing'}"
              f" | first posts: {rec['first_posts']['first_at'][:10] + ' id ' + str(rec['first_posts']['first_id']) if rec['first_posts'] else 'none text'}")
    path = os.path.join(DATA, "rd_dm", "telegram_depth.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    os.replace(tmp, path)


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2:] or CHANNELS)
