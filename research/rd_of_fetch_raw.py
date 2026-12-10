"""Order flow R&D: the accurate record, raw (owner, 2026-12-10: "we want accuracy ... accuracy accuracy accuracy").

For every session of Ayyar (2018-06 on) and Tala (2017-06 on) that TSETMC's daily history lists with trades, the full
trade list (Trade/GetTradeHistory/{ins}/{day}/false) and the order book's history (BestLimits/{ins}/{day}: the top five
levels, every change), each kept as TSETMC sent it, gzip-compressed:
    research/data/rd_of/raw/{ins}/{day}_trades.json.gz, {day}_book.json.gz        (git-ignored)
A file is written only when the answer parses and holds rows (temp name, then a rename). An answer that fails, or holds
no rows for a listed session, is not saved: it is logged in raw/{ins}/answers_{part}.jsonl with TSETMC's answer, and
asked again on the next pass (three passes a run; the run can be repeated). research/rd_of_verify_raw.py checks the
whole record against TSETMC's daily list.

    python research/rd_of_fetch_raw.py <ins> [--from YYYYMMDD] [--to YYYYMMDD] [--part name] [--days d1,d2,...]

Checks research/data/rd_of/STOP between files.
"""
import gzip
import json
import os
import sys
import time
from datetime import datetime

import requests

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_stop as stop  # noqa: E402

B = "https://cdn.tsetmc.com/api"
RAW = os.path.join(HERE, "data", "rd_of", "raw")
S = requests.Session()
S.trust_env = False                                  # TSETMC direct
S.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
FUNDS = {"34144395039913458": "Ayyar", "46700660505281786": "Tala"}
KINDS = {"trades": ("Trade/GetTradeHistory/{ins}/{day}/false", "tradeHistory"),
         "book": ("BestLimits/{ins}/{day}", "bestLimitsHistory")}


def daily_list(ins):
    """TSETMC's daily history: {day: its record} for the sessions with trades."""
    for attempt in range(6):
        try:
            r = S.get(f"{B}/ClosingPrice/GetClosingPriceDailyList/{ins}/0", timeout=(8, 60))
            if r.status_code == 200:
                return {int(p["dEven"]): p for p in r.json().get("closingPriceDaily", []) if p.get("qTotTran5J", 0) > 0}
        except Exception:  # noqa: BLE001
            pass
        if stop.nap(2 + 3 * attempt):
            break
    return None


def session_days(ins):
    ref = daily_list(ins)
    return sorted(ref) if ref is not None else None


# TSETMC's answers are checked before they are kept (2026-12-10): on the sample, 12 of Ayyar's 78 trade lists did not
# match TSETMC's own daily volume -- rows duplicated, a few trades missing, and five lists of ANOTHER instrument's trades
# (09:00-12:30, outside the fund's session) served under the fund's address; a repeat request returned the right list.
BOOK_TOUCH_MIN = 0.90     # on the sample's verified days 96-100% of the volume traded at the book's best bid or ask


def check_trades(rows, ref):
    """The list, cancelled trades left out and de-duplicated by trade number, must hold the day's volume exactly and
    its trade count."""
    live = {x["nTran"]: x for x in rows if not x.get("canceled")}
    vol = sum(x["qTitTran"] for x in live.values())
    n_ref, v_ref = int(ref.get("zTotTran") or -1), float(ref.get("qTotTran5J") or -1)
    ok = abs(vol - v_ref) < 0.5 and (len(live) == n_ref or len({x["nTran"] for x in rows}) == n_ref)
    return ok, f"volume {vol:.0f} against TSETMC's {v_ref:.0f}, trades {len(live)} against {n_ref}, rows {len(rows)}"


BOOK_TOUCH_THIN = 0.40    # thin early days (2017-18) score 51-83% on a genuine book: auction prints, stale top levels


def check_book(rows, trade_rows, ref):
    """A genuine book: 90%+ of the verified volume at its best bid or ask; or, on thin days, 40%+ with its median best
    bid and ask inside the day's traded range (TSETMC's priceMin..priceMax) widened by 10%. Another instrument's book
    fails both: its prices are not the fund's (a wrong list scored near 0 and a repeat request fixed it)."""
    import statistics as st
    s = touch_share(rows, trade_rows)
    if s >= BOOK_TOUCH_MIN:
        return True, f"{s:.1%} of the volume at the book's best bid or ask"
    lo, hi = float(ref.get("priceMin") or 0) * 0.9, float(ref.get("priceMax") or 0) * 1.1
    bids = [x["pMeDem"] for x in rows if x["number"] == 1 and x["pMeDem"] > 0]
    asks = [x["pMeOf"] for x in rows if x["number"] == 1 and x["pMeOf"] > 0]
    scale = bool(bids and asks) and lo <= st.median(bids) <= hi and lo <= st.median(asks) <= hi
    ok = s >= BOOK_TOUCH_THIN and scale
    return ok, (f"{s:.1%} of the volume at the book's best bid or ask; its median best bid and ask "
                f"{'inside' if scale else 'OUTSIDE'} the day's range")


def touch_share(book_rows, trade_rows):
    """The share of the (de-duplicated) traded volume at or beyond the best bid or ask standing before its second."""
    import numpy as np
    state, tl = {}, []
    for x in sorted(book_rows, key=lambda x: (x["hEven"], x["refID"])):
        state[x["number"]] = (x["pMeDem"], x["pMeOf"])
        bid, ask = state.get(1, (0.0, 0.0))
        if tl and tl[-1][0] == x["hEven"]:
            tl[-1] = (x["hEven"], bid, ask)
        else:
            tl.append((x["hEven"], bid, ask))
    if not tl:
        return 0.0
    secs = np.array([t for t, _, _ in tl])
    at = tot = 0.0
    for x in {t["nTran"]: t for t in trade_rows if not t.get("canceled")}.values():
        q = x["qTitTran"]
        tot += q
        k = np.searchsorted(secs, x["hEven"], side="left") - 1
        if k >= 0:
            _, bid, ask = tl[k]
            if (ask > 0 and x["pTran"] >= ask) or (bid > 0 and x["pTran"] <= bid):
                at += q
    return at / tot if tot else 0.0


def fetch(url, key, accept=None, attempts=8):
    """(raw bytes, rows, answer): raw bytes only when the answer parsed, held rows and passed `accept(rows)` ->
    (ok, detail). A wrong answer is asked again at once (TSETMC's right answer usually comes on the next request)."""
    answer = None
    for attempt in range(attempts):
        try:
            r = S.get(url, timeout=(8, 180))
            if r.status_code == 200:
                try:
                    rows = r.json().get(key) or []
                except ValueError:
                    answer = f"HTTP 200, not JSON ({len(r.content)} bytes)"
                else:
                    if not rows:
                        return None, 0, f"HTTP 200, 0 rows ({len(r.content)} bytes)"   # asked again on the next pass
                    ok, detail = accept(rows) if accept else (True, "")
                    if ok:
                        return r.content, len(rows), "ok" + (f" ({detail})" if detail else "")
                    answer = f"HTTP 200, check failed: {detail}"
            else:
                answer = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001
            answer = type(e).__name__
        if stop.nap((1, 1, 2, 3, 5, 5, 5, 0)[min(attempt, 7)]):
            return None, 0, answer or "stopped"
    return None, 0, answer


def write_gz(path, raw):
    with gzip.open(path + ".tmp", "wb", compresslevel=6) as f:
        f.write(raw)
    os.replace(path + ".tmp", path)


def main(ins, first, last, part, only):
    out = os.path.join(RAW, ins)
    os.makedirs(out, exist_ok=True)
    log_path = os.path.join(out, f"answers_{part}.jsonl")
    if stop.requested():
        stop.stopped(f"{FUNDS[ins]} {part} before its list")
    ref = daily_list(ins)
    if ref is None:
        print(f"{FUNDS[ins]}: TSETMC's daily list not read", flush=True)
        return
    days = [d for d in sorted(ref) if first <= d <= last and (not only or d in only)]
    t0, got_b, got_n = time.time(), 0, 0
    print(f"{FUNDS[ins]} {part}: {len(days)} sessions {days[0] if days else '-'}..{days[-1] if days else '-'}", flush=True)
    for sweep in range(3):
        failed = 0
        for day in days:
            trade_rows = None
            for kind, (path, key) in KINDS.items():
                f = os.path.join(out, f"{day}_{kind}.json.gz")
                if os.path.exists(f):
                    continue
                if stop.requested():
                    stop.stopped(f"{FUNDS[ins]} {day} {kind}")
                if kind == "trades":
                    accept = lambda rows, p=ref[day]: check_trades(rows, p)
                else:
                    tf = os.path.join(out, f"{day}_trades.json.gz")
                    if not os.path.exists(tf):
                        failed += 1                       # the book is checked against verified trades: next pass
                        continue
                    if trade_rows is None:
                        with gzip.open(tf, "rb") as g:
                            trade_rows = json.loads(g.read())["tradeHistory"]

                    def accept(rows, tr_=trade_rows, p=ref[day]):
                        return check_book(rows, tr_, p)
                raw, rows, answer = fetch(f"{B}/{path.format(ins=ins, day=day)}", key, accept)
                rec = {"day": day, "kind": kind, "answer": answer, "rows": rows, "bytes": len(raw) if raw else 0,
                       "at": datetime.now().isoformat(timespec="seconds"), "pass": sweep + 1}
                if raw:
                    write_gz(f, raw)
                    rec["gz"] = os.path.getsize(f)
                    got_b += len(raw)
                    got_n += 1
                else:
                    failed += 1
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write(json.dumps(rec) + "\n")
                stop.nap(GAP)
            if got_n and got_n % 40 == 0:
                el = time.time() - t0
                print(f"  {FUNDS[ins]} {day}: {got_n} files, {got_b / 1e6:.0f} MB raw, {el:.0f}s ({got_n / el * 3600:.0f} files/h, "
                      f"{got_b / 1e6 / el * 3600:.0f} MB/h)", flush=True)
        print(f"{FUNDS[ins]} {part}: pass {sweep + 1} done, {failed} not saved", flush=True)
        if not failed:
            break
    el = time.time() - t0
    print(f"{FUNDS[ins]} {part}: all done, {got_n} files, {got_b / 1e6:.0f} MB raw in {el:.0f}s", flush=True)


GAP = 0.3


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = {k: a[a.index(k) + 1] for k in ("--from", "--to", "--part", "--days", "--gap") if k in a}
    GAP = float(opt.get("--gap", GAP))     # seconds between requests: small sessions answer fast, so their ranges wait longer
    ins = next(x for x in a if x in FUNDS)
    only = {int(x) for x in opt["--days"].split(",")} if "--days" in opt else None
    main(ins, int(opt.get("--from", 0)), int(opt.get("--to", 99999999)), opt.get("--part", "all"), only)
