"""D4: complete the six channels' text posts on t.me/s through Psiphon (RD_DATA_MAP.md section 6): forward from the
newest post held in research/data/telegram/<channel>.jsonl.gz (the main repo's copy, ending 2026-10-15) to today's
last post, then back from the oldest post held to SINCE (default 2017-01-01). The held file is never rewritten.

What it writes, per channel, under research/data/rd_dm/telegram/<channel>/:
  part_<n>.jsonl.gz  every text post of up to 100 pages, one a line: channel, id, at (UTC, Telegram's own stamp of
                     publication, to the second), text, seen (UTC, when this reader read the page). Written whole or
                     not at all (a .tmp renamed).
  state.json         the cursor of each leg: resumes after a cut; a finished leg is marked done.
A post is the text Telegram shows today: an edited post shows its last text under its first stamp.

Polite: one page a second, Retry-After honoured on 429; a failed page retried 5 times (10-300 s). Stops cleanly at
research/data/rd_of/STOP (checked each page and during a retry's wait).

    python research/rd_dm_telegram_fill.py <psiphon http port> [since YYYY-MM-DD] [channel ...]
"""
import glob
import gzip
import json
import os
import sys
import time
from datetime import datetime

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from collector.news.telegram_channels import BASE, HEADERS, page_messages  # noqa: E402

DATA = os.path.join(HERE, "data")
OUT = os.path.join(DATA, "rd_dm", "telegram")
STOP = os.path.join(DATA, "rd_of", "STOP")
CHANNELS = ["trade_fundd", "fundbase_ir", "bidarbourse", "betasahm1", "khabarfouri", "bourse24ir",
            "ajanews"]                   # Al Jazeera (Arabic), owner 2026-12-22: no held copy, the back leg reads it all
PAGES_PER_PART = 100
PAUSE = 1.0
sys.stdout.reconfigure(encoding="utf-8")


RETRY_WAITS = (10, 30, 60, 120, 300)            # seconds before each retry of a failed page (added 2026-12-13)
PROXY_WAIT = 60
MAX_429 = 20


def wait(seconds):
    """Sleep, waking every 5 s for the STOP flag. True when STOP appeared."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if os.path.exists(STOP):
            return True
        time.sleep(min(5, max(0, end - time.monotonic())))
    return os.path.exists(STOP)


def fetch(s, channel, before=None):
    """One page, or None when the STOP flag appears during a retry's wait. A connection error or an error status is
    retried 5 times after 10, 30, 60, 120 and 300 s; then it raises. A refused proxy is waited out every PROXY_WAIT s,
    without limit, until it answers or the STOP flag appears. A 429 waits its Retry-After (at most 20 times)."""
    err, tries, n429 = None, 0, 0
    while True:
        try:
            r = s.get(BASE.format(channel=channel), params={"before": before} if before else None, headers=HEADERS,
                      timeout=(15, 40))
            if r.status_code == 429 and n429 < MAX_429:
                n429 += 1
                if wait(int(r.headers.get("Retry-After", 10)) + 1):
                    return None
                continue
            r.raise_for_status()
            return page_messages(r.text, channel)
        except requests.exceptions.ProxyError as e:        # Psiphon's port refused or dropped: wait for it, never end
            print(f"{channel} before {before}: ProxyError; the proxy is down, retry in {PROXY_WAIT}s", flush=True)
            if wait(PROXY_WAIT):
                return None
            continue
        except requests.RequestException as e:
            err = e
        if tries == len(RETRY_WAITS):
            raise RuntimeError(f"{channel} before {before}: {err}")
        print(f"{channel} before {before}: {type(err).__name__}; retry {tries + 1} of {len(RETRY_WAITS)} in"
              f" {RETRY_WAITS[tries]}s", flush=True)
        if wait(RETRY_WAITS[tries]):
            return None
        tries += 1


def atomic_json(path, obj):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
    os.replace(path + ".tmp", path)


def write_part(d, posts):
    n = len(glob.glob(os.path.join(d, "part_*.jsonl.gz")))
    path = os.path.join(d, f"part_{n:05d}.jsonl.gz")
    with gzip.open(path + ".tmp", "wt", encoding="utf-8") as f:
        for p in sorted(posts, key=lambda p: p["id"]):
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    os.replace(path + ".tmp", path)


def held_bounds(channel):
    lo = hi = None
    with gzip.open(os.path.join(DATA, "telegram", f"{channel}.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            i = int(json.loads(line)["id"])
            lo, hi = (i if lo is None else min(lo, i)), (i if hi is None else max(hi, i))
    return lo, hi


def leg(s, channel, d, state, name, stop_id, since):
    """Page down from state[name]['cursor'] (None: today's newest page) until ids reach stop_id, or the posts reach
    `since`, or the channel's first post. Text posts with stop_id < id < the held cursor are kept."""
    st = state[name]
    buf, pages, t0 = [], 0, time.monotonic()
    while not st.get("done"):
        if os.path.exists(STOP):
            print(f"{channel} {name}: STOP flag, cursor {st['cursor']}")
            break
        seen = datetime.utcnow().isoformat(timespec="seconds")
        batch = fetch(s, channel, st["cursor"])
        if batch is None:
            print(f"{channel} {name}: STOP flag during a retry, cursor {st['cursor']}")
            break
        pages += 1
        for p in batch:
            if p["text"] and p["id"] > stop_id and (st["cursor"] is None or p["id"] < st["cursor"]):
                buf.append({"channel": channel, "id": p["id"], "at": p["at"].isoformat(), "text": p["text"],
                            "seen": seen})
        oldest = batch[0] if batch else None
        if (oldest is None or oldest["id"] <= max(stop_id, 1) or (since and oldest["at"] < since)
                or (st["cursor"] is not None and oldest["id"] >= st["cursor"])):
            st["done"] = True
        else:
            st["cursor"] = oldest["id"]
            st["reached_at"] = oldest["at"].isoformat()
        if pages % PAGES_PER_PART == 0 or st.get("done"):
            if buf:
                write_part(d, buf)
            st["posts"] = st.get("posts", 0) + len(buf)
            buf = []
            atomic_json(os.path.join(d, "state.json"), state)
            print(f"{channel} {name}: {pages} pages, {st['posts']} posts, reached {st.get('reached_at', '-')[:10]}"
                  f"{' DONE' if st.get('done') else ''}  {time.monotonic() - t0:.0f}s", flush=True)
        time.sleep(PAUSE)
    if buf:                                      # a STOP between parts: keep what was read and where it ended
        write_part(d, buf)
        st["posts"] = st.get("posts", 0) + len(buf)
    atomic_json(os.path.join(d, "state.json"), state)


def main(port, since, channels):
    s = requests.Session()
    s.trust_env = False
    s.proxies = {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}
    for ch in channels:
        d = os.path.join(OUT, ch)
        os.makedirs(d, exist_ok=True)
        sp = os.path.join(d, "state.json")
        if os.path.exists(sp):
            with open(sp, encoding="utf-8") as f:
                state = json.load(f)
        elif not os.path.exists(os.path.join(DATA, "telegram", f"{ch}.jsonl.gz")):    # no held copy: newest page down
            state = {"held_lo": None, "held_hi": None, "since": since.date().isoformat(),
                     "forward": {"cursor": None, "posts": 0, "done": True}, "back": {"cursor": None}}
        else:
            lo, hi = held_bounds(ch)
            state = {"held_lo": lo, "held_hi": hi, "since": since.date().isoformat(),
                     "forward": {"cursor": None}, "back": {"cursor": lo}}
            atomic_json(sp, state)
        leg(s, ch, d, state, "forward", state["held_hi"], None)
        if os.path.exists(STOP):
            return
        leg(s, ch, d, state, "back", 0, since)
        if os.path.exists(STOP):
            return


if __name__ == "__main__":
    args = sys.argv[2:]
    since = datetime(2017, 1, 1)
    if args and args[0][:2] == "20":
        since, args = datetime.fromisoformat(args[0]), args[1:]
    main(int(sys.argv[1]), since, args or CHANNELS)
