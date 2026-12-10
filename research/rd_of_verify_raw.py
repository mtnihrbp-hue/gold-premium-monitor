"""Verify the raw record (rd_of_fetch_raw.py) against TSETMC's own daily history: completeness checked, not assumed.

For each fund, the sessions TSETMC's daily list (ClosingPrice/GetClosingPriceDailyList) gives with trades are the
sessions expected. For each, and for each kind:
- trades: the file exists, decompresses, parses, holds rows; and its trades (cancelled ones left out) sum to the
  day's volume (qTotTran5J) in the daily list, and their count to its trade count (zTotTran). A mismatch is listed;
- book: the file exists, decompresses, parses, holds rows; its first and last change times are reported.
A session not saved is listed with TSETMC's last answer for it (raw/{ins}/answers_*.jsonl), or "never asked".
Each file's check is cached by its size (raw/{ins}/verified.json), so a rerun reads only new files.

Writes research/data/rd_of/DOWNLOADS_DONE when every expected session has both files and every check passes;
otherwise research/data/rd_of/DOWNLOADS_STATUS. Prints the same.

    python research/rd_of_verify_raw.py
"""
import glob
import gzip
import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_fetch_raw as fr  # noqa: E402
import rd_of_stop as stop  # noqa: E402

OF = os.path.join(HERE, "data", "rd_of")
QUARANTINE = "--quarantine" in sys.argv            # a file failing its check is renamed .badN and fetched again


def daily_list(ins):
    for attempt in range(6):
        try:
            r = fr.S.get(f"{fr.B}/ClosingPrice/GetClosingPriceDailyList/{ins}/0", timeout=(8, 60))
            if r.status_code == 200:
                return {int(p["dEven"]): p for p in r.json().get("closingPriceDaily", []) if p.get("qTotTran5J", 0) > 0}
        except Exception:  # noqa: BLE001
            pass
        stop.nap(2 + 3 * attempt)
    return None


def load(path, kind):
    with gzip.open(path, "rb") as f:
        return json.loads(f.read()).get(fr.KINDS[kind][1]) or []


def check(path, kind, ref, trades_path):
    """The fetcher's own checks, applied again to what is on disk."""
    rows = load(path, kind)
    out = {"rows": len(rows), "size": os.path.getsize(path)}
    if kind == "trades":
        ok, detail = fr.check_trades(rows, ref)
        out.update(ok=bool(rows) and ok, detail=detail)
    else:
        t = [x["hEven"] for x in rows]
        if not os.path.exists(trades_path):
            out.update(ok=False, waits=True, detail="waits on its trades (the book is checked against them)")
            return out
        ok, detail = fr.check_book(rows, load(trades_path, "trades"), ref)
        out.update(first=min(t) if t else None, last=max(t) if t else None, ok=bool(rows) and ok, detail=detail)
    return out


def quarantine(path):
    """Keep a file that failed its check as evidence, out of the fetcher's way (it asks for the session again)."""
    k = 1
    while os.path.exists(path.replace(".json.gz", f".bad{k}.json.gz")):
        k += 1
    os.replace(path, path.replace(".json.gz", f".bad{k}.json.gz"))


def main():
    report, complete = [], True
    for ins, name in fr.FUNDS.items():
        ref = daily_list(ins)
        if ref is None:
            report.append(f"{name}: TSETMC's daily list not read; nothing verified")
            complete = False
            continue
        d = os.path.join(fr.RAW, ins)
        os.makedirs(d, exist_ok=True)
        cache_p = os.path.join(d, "verified.json")
        cache = json.load(open(cache_p)) if os.path.exists(cache_p) else {}
        answers = {}
        for p in sorted(glob.glob(os.path.join(d, "answers_*.jsonl"))):
            for line in open(p, encoding="utf-8"):
                a = json.loads(line)
                answers[(a["day"], a["kind"])] = a
        days = sorted(ref)
        for kind in fr.KINDS:
            saved, missing, bad, size, thin = 0, [], [], 0, []
            for day in days:
                f = os.path.join(d, f"{day}_{kind}.json.gz")
                if not os.path.exists(f):
                    a = answers.get((day, kind))
                    missing.append(f"{day}: {a['answer'] + ' (pass ' + str(a['pass']) + ', ' + a['at'] + ')' if a else 'never asked'}")
                    continue
                key = f"{day}_{kind}"
                c = cache.get(key)
                if not c or c.get("size") != os.path.getsize(f) or "detail" not in c:
                    if stop.requested():
                        json.dump(cache, open(cache_p + ".tmp", "w"))
                        os.replace(cache_p + ".tmp", cache_p)
                        stop.stopped(f"verify {name} {day} {kind}")
                    c = cache[key] = check(f, kind, ref[day], os.path.join(d, f"{day}_trades.json.gz"))
                if kind == "book" and c.get("waits"):
                    cache.pop(key, None)                  # checked again once its trades are saved
                size += c["size"]
                if c["ok"]:
                    saved += 1
                    if kind == "book":
                        share = float(c["detail"].split("%")[0]) / 100       # "65.6% of the volume at ..."
                        if share < fr.BOOK_TOUCH_MIN:
                            thin.append((day, share))                         # passed on the thin-day branch only
                else:
                    bad.append(f"{day}: {c['detail']}")
                    if QUARANTINE and not c.get("waits"):
                        quarantine(f)
                        cache.pop(key, None)
                        bad[-1] += " -> set aside as .bad, asked again"
            tmp = cache_p + ".tmp"
            json.dump(cache, open(tmp, "w"))
            os.replace(tmp, cache_p)
            if missing or bad:
                complete = False
            report.append(f"{name} {kind}: expected {len(days)} ({days[0]}..{days[-1]}), saved and checked {saved}, "
                          f"missing {len(missing)}, failing the check {len(bad)}, {size / 1e6:.1f} MB on disk")
            for x in missing[:50] + [f"CHECK FAILED {y}" for y in bad[:50]]:
                report.append(f"   {x}")
            if kind == "book":
                by_year = {}
                for day, _ in thin:
                    by_year[day // 10000] = by_year.get(day // 10000, 0) + 1
                report.append(f"   books passing only on the thin-day branch (under {fr.BOOK_TOUCH_MIN:.0%} at the touch, "
                              f"40%+ with the book's prices inside the day's range): {len(thin)}"
                              + (f", by year {dict(sorted(by_year.items()))}" if thin else ""))
                for k in range(0, len(thin), 8):
                    report.append("      " + "  ".join(f"{day} {s:.1%}" for day, s in thin[k:k + 8]))
            if len(missing) > 50:
                report.append(f"   ... and {len(missing) - 50} more missing")
    text = f"verified {datetime.now():%Y-%m-%d %H:%M:%S}\n" + "\n".join(report) + "\n"
    target = os.path.join(OF, "DOWNLOADS_DONE" if complete else "DOWNLOADS_STATUS")
    with open(target + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(target + ".tmp", target)
    print(text)
    print("COMPLETE" if complete else "NOT COMPLETE", "->", target)


if __name__ == "__main__":
    main()
