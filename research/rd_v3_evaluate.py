"""Forward test v3's evaluator, written before any outcome (RD_DATA_MAP 2.3, frozen 2026-12-11). Fixed at its commit:
any later change to this file is a change of the test and must be named as one. First frozen at 9f9ab59; changed
2026-12-12 (the main session, under the owner's overnight authority): the verdict counts only the lines on time, "the
stricter of the two, chosen before any v3 line exists".

The ledger (research/engine_today.py, version 3, branch sp-de-eng-fwd f7996f5): one line per closed trading day,
with date, g18, calm_daily_vol = exp(X), calm_har_daily_vol = exp(H), calm_persist_daily_vol = exp(P), R3, M0,
position, e8 {state, action, entry}, bands {vol, move}. The line's own "late" field is reported, not used.

On time: a line is on time when the first commit on forward-ledger whose ledger file holds its date was made by the
end of the Tehran day after that date (date + 1, 24:00 Tehran = date + 1, 20:30 UTC). The commit time (committer
time, read with git log) is the public record (PROJECT_OPERATIONS 18). A line with no commit record is late.

The outcomes, from tgju's 18K daily closes on true dates (rd_dm_tgju_dates.corrected, which research/tgju_dates.py
copies unchanged), on 18K's own trading rows:
- E-1 (rd_engine_calm.build): y = log(pstdev of the 20 daily log returns from t+2 to t+21) + 1e-5 inside the log;
  closed 21 rows after t.
- R3 (rd_fall_risk.target): 1 when the lowest close of rows t+2 .. t+41 is 10% or more below row t+1's close;
  closed 41 rows after t.

The marks, judged once each, counted from v3's first line, on the lines whose outcome has closed by the judgement
date (the last 18K row before it, as rd_v3_size.py's windows):
- V3-E1 at 18 months: X's mean squared error on y at least 5% below H's: MSE_X <= 0.95 x MSE_H. Size 4%, power 89%.
- V3-R3 at 24 months: Brier skill 1 - Brier(R3) / Brier(M0) >= +2% AND luck <= 5%. Luck (rd_v3_size.score): the
  window's circular shifts k of R3 against the outcomes with 41 < k < n - 41; luck = (1 + #shifts scoring at least
  the real skill) / (1 + #shifts); fewer than 19 such shifts cannot pass. Size 6-8%, power 49%.
- Reported, not judged: R3's +5% bar alone; X against P; the coverage of the volatility band (y inside bands.vol)
  and of the move band (log(g[t+21] / g[t+1]) inside bands.move); E-8's record (its states and actions).
The verdict counts only the lines on time; the result with the late lines is printed beside it, labelled, and
judges nothing. A line lacking a forecast a mark needs is left out of that mark, and counted.
Before its judgement date a mark prints "too early, N of M lines" (N: lines whose outcome has closed by the as-of
date) and no score: the test is judged once.

    python research/rd_v3_evaluate.py [--ref origin/forward-ledger] [--path data/shadow_ledger_v3.jsonl]
                                      [--tgju FILE] [--asof YYYY-MM-DD]
    python research/rd_v3_evaluate.py --ledger FILE --commits FILE [--tgju FILE] [--asof YYYY-MM-DD]
The first form reads the ledger and every line's commit time from git (fetch forward-ledger first). The second takes
a ledger file and a JSON {date: commit time, ISO with offset}. --tgju: a JSON of tgju's geram18 rows as fetched
({"geram18": [...]} or a list), corrected here; default research/data/rd_dm/tgju_prod_raw.json. --asof: the day of
the evaluation (default: today).
"""
import argparse
import json
import math
import os
import statistics as st
import subprocess
import sys
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rd_dm_tgju_dates import corrected    # noqa: E402

EPS = 1e-5
LAG_E1, LAG_R3 = 21, 41
MONTHS_E1, MONTHS_R3 = 18, 24
BAR_E1 = 0.05
BAR_R3, LUCK, MIN_FAR = 0.02, 0.05, 19
REPORTED_R3 = 0.05
DROP = -0.10
TEHRAN = timezone(timedelta(hours=3, minutes=30))


def add_months(d, k):
    m = d.month - 1 + k
    y, mo = d.year + m // 12, m % 12 + 1
    return date(y, mo, min(d.day, monthrange(y, mo)[1]))


def circ_sq(f, y):
    """Mean of (f shifted by k - y)^2 for every circular shift k (rd_v3_size.circ_sq)."""
    n = len(f)
    xc = np.real(np.fft.ifft(np.fft.fft(f) * np.conj(np.fft.fft(y)))) / n
    return np.mean(f ** 2) + np.mean(y ** 2) - 2 * xc


def skill_luck(f, ref, obs, lag):
    """(skill, luck, far shifts) of f against ref (rd_v3_size.score)."""
    mr = np.mean((ref - obs) ** 2)
    if mr <= 0:
        return -math.inf, 1.0, 0
    skill = 1 - np.mean((f - obs) ** 2) / mr
    cs = 1 - circ_sq(f, obs) / mr
    m = len(f)
    far = [k for k in range(m) if lag < k < m - lag]
    if len(far) < MIN_FAR:
        return float(skill), 1.0, len(far)
    # a shift scoring the same as the real forecast counts against it; 1e-12 absorbs the FFT's rounding, so a
    # forecast that is the same under every shift (a constant) has luck 100%, not a draw on rounding error
    return float(skill), float((1 + np.sum(cs[far] >= skill - 1e-12)) / (1 + len(far))), len(far)


def load_series(path):
    raw = json.load(open(path, encoding="utf-8"))
    rows = raw["geram18"] if isinstance(raw, dict) else raw
    rows = corrected("geram18", [r for r in rows if r.get("close")])
    return [date.fromisoformat(r["date"]) for r in rows], [float(r["close"]) for r in rows]


def outcomes(closes):
    n = len(closes)
    r = [None] + [math.log(closes[i] / closes[i - 1]) for i in range(1, n)]
    y1, y3, mv = [None] * n, [None] * n, [None] * n
    for i in range(n):
        if i + LAG_E1 < n:
            y1[i] = math.log(st.pstdev(r[i + 2:i + 22]) + EPS)
            mv[i] = math.log(closes[i + 21] / closes[i + 1])
        if i + LAG_R3 < n:
            y3[i] = 1 if min(closes[i + 2:i + 2 + 40]) / closes[i + 1] - 1 <= DROP else 0
    return y1, y3, mv


def read_ledger(path=None, text=None):
    lines, seen = [], set()
    for text in (text.splitlines() if text is not None else open(path, encoding="utf-8")):
        if not text.strip():
            continue
        x = json.loads(text)
        if x.get("closed") or x.get("date") in seen:           # v2's closing line; a repeated day keeps its first line
            continue
        seen.add(x["date"])
        lines.append(x)
    return sorted(lines, key=lambda x: x["date"])


def ledger_from_git(ref, path, cwd=HERE):
    """(the ledger's text at the ref's tip, {date: committer time of the first commit whose file holds that date})."""
    def git(*a):
        return subprocess.run(["git", *a], capture_output=True, text=True, encoding="utf-8", cwd=cwd,
                              check=True).stdout
    committed = {}
    for row in git("log", "--reverse", "--format=%H %ct", ref, "--", f":(top){path}").split("\n"):
        if not row.strip():
            continue
        h, ct = row.split()
        try:
            text = git("show", f"{h}:{path}")
        except subprocess.CalledProcessError:                   # the file deleted in this commit
            continue
        for t in text.splitlines():
            if t.strip():
                d = json.loads(t).get("date")
                if d and d not in committed:
                    committed[d] = datetime.fromtimestamp(int(ct), timezone.utc)
    return git("show", f"{ref}:{path}"), committed


def deadline(d):
    """The end of the Tehran day after d (date + 2, 00:00 Tehran), as an aware datetime."""
    return datetime(d.year, d.month, d.day, tzinfo=TEHRAN) + timedelta(days=2)


def lg(v):
    return math.log(v) if v else None


def evaluate(ledger, committed, tgju_path, asof, out=print):
    """ledger: a file path, or the ledger's text; committed: {date: commit time, aware datetime or ISO string}."""
    dates, closes = load_series(tgju_path)
    pos = {d: i for i, d in enumerate(dates)}
    y1, y3, mv = outcomes(closes)
    lines = read_ledger(text=ledger) if ledger.lstrip().startswith("{") else read_ledger(ledger)
    if not lines:
        out("no ledger lines")
        return {}
    ct = {d: (datetime.fromisoformat(v) if isinstance(v, str) else v) for d, v in committed.items()}

    def on_time(x):
        return x["date"] in ct and ct[x["date"]] <= deadline(date.fromisoformat(x["date"]))
    late = [x["date"] for x in lines if not on_time(x)]
    first = date.fromisoformat(lines[0]["date"])
    unmatched = [x["date"] for x in lines if date.fromisoformat(x["date"]) not in pos]
    out(f"ledger: {len(lines)} lines, {lines[0]['date']} to {lines[-1]['date']}; late (committed after the Tehran day"
        f" after the date, or no commit record) {len(late)}" + (f" ({', '.join(late[:5])})" if late else "")
        + f"; the lines' own late field (reported only) {sum(bool(x.get('late')) for x in lines)};"
        f" not an 18K trading row of the series: {len(unmatched)}" + (f" ({', '.join(unmatched[:5])})" if unmatched else ""))
    off = [x["date"] for x in lines if date.fromisoformat(x["date"]) in pos and x.get("g18")
           and abs(float(x["g18"]) / closes[pos[date.fromisoformat(x["date"])]] - 1) > 1e-6]
    out(f"18K close in the line differs from the series on {len(off)} lines (tgju's revisions; reported only)")
    result = {"late": len(late)}

    def closed_by(T, lag):
        last = max((k for k, d in enumerate(dates) if d < T), default=-1)
        return [x for x in lines if date.fromisoformat(x["date"]) in pos and pos[date.fromisoformat(x["date"])] + lag <= last]

    for mark, months, lag in (("V3-E1", MONTHS_E1, LAG_E1), ("V3-R3", MONTHS_R3, LAG_R3)):
        T = add_months(first, months)
        if asof < T:
            n_now = len(closed_by(asof, lag))
            n_on = sum(on_time(x) for x in closed_by(asof, lag))
            out(f"{mark}: too early, {n_now} of {len(lines)} lines (outcome closed by {asof}; {n_on} of them on time);"
                f" judged on {T}")
            result[mark] = {"status": "too early", "closed": n_now, "on_time": n_on, "lines": len(lines),
                            "judged_on": T.isoformat()}
            continue
        win = closed_by(T, lag)
        out(f"{mark}: judged on {T}, {len(win)} of {len(lines)} lines with a closed outcome,"
            f" {sum(on_time(x) for x in win)} of them on time")
        for tag, sel in (("on time (judged)", [x for x in win if on_time(x)]),
                         ("with the late lines (reported, judges nothing)", win)):
            if mark == "V3-E1":
                use = [(lg(x.get("calm_daily_vol")), lg(x.get("calm_har_daily_vol")), lg(x.get("calm_persist_daily_vol")),
                        y1[pos[date.fromisoformat(x["date"])]]) for x in sel]
                ok = [u for u in use if u[0] is not None and u[1] is not None and u[3] is not None]
                if not ok:
                    out(f"   {tag}: no line carries X, H and an outcome")
                    continue
                X, H, Y = (np.array([u[k] for u in ok]) for k in (0, 1, 3))
                mx, mh = float(np.mean((X - Y) ** 2)), float(np.mean((H - Y) ** 2))
                passed = mx <= (1 - BAR_E1) * mh
                okp = [u for u in ok if u[2] is not None]
                mp = float(np.mean([(u[2] - u[3]) ** 2 for u in okp])) if okp else None
                out(f"   {tag}: n {len(ok)} (left out {len(use) - len(ok)}); MSE X {mx:.4f}, H {mh:.4f}: X {1 - mx / mh:+.1%}"
                    f" against H -> {'PASS' if passed else 'FAIL'}" + ("" if tag.startswith("on time") else " (reported)")
                    + (f"; against P (reported) {1 - mx / mp:+.1%}" if mp else ""))
                if tag.startswith("on time"):
                    result[mark] = {"status": "PASS" if passed else "FAIL", "n": len(ok), "skill_vs_H": 1 - mx / mh}
            else:
                use = [(x.get("R3"), x.get("M0"), y3[pos[date.fromisoformat(x["date"])]]) for x in sel]
                ok = [u for u in use if u[0] is not None and u[1] is not None and u[2] is not None]
                if not ok:
                    out(f"   {tag}: no line carries R3, M0 and an outcome")
                    continue
                f, ref, obs = (np.array([u[k] for u in ok], float) for k in (0, 1, 2))
                skill, luck, nfar = skill_luck(f, ref, obs, LAG_R3)
                passed = skill >= BAR_R3 and luck <= LUCK
                out(f"   {tag}: n {len(ok)} (left out {len(use) - len(ok)}); falls {int(obs.sum())}; Brier skill {skill:+.1%}"
                    f" against M0, luck {luck:.1%} on {nfar} shifts -> {'PASS' if passed else 'FAIL'}"
                    + ("" if tag.startswith("on time") else " (reported)")
                    + f"; E-5's +5% bar alone (reported): {'met' if skill >= REPORTED_R3 else 'not met'}")
                if tag.startswith("on time"):
                    result[mark] = {"status": "PASS" if passed else "FAIL", "n": len(ok), "skill": skill, "luck": luck,
                                    "shifts": nfar}

    # reported, not judged: the bands and E-8's record, on every line whose outcome has closed by the as-of date
    cl = closed_by(asof, LAG_E1)
    vol = [(x["bands"]["vol"], y1[pos[date.fromisoformat(x["date"])]]) for x in cl if (x.get("bands") or {}).get("vol")]
    move = [(x["bands"]["move"], mv[pos[date.fromisoformat(x["date"])]]) for x in cl if (x.get("bands") or {}).get("move")]
    cov = lambda xs: f"{sum(lo <= v <= hi for (lo, hi), v in xs)} of {len(xs)} ({sum(lo <= v <= hi for (lo, hi), v in xs) / len(xs):.0%})" if xs else "none"
    out(f"reported: the volatility band covered {cov(vol)}; the move band covered {cov(move)} (80% bands; not judged)")
    states = {}
    for x in lines:
        s = (x.get("e8") or {}).get("state") or x.get("state")
        states[s] = states.get(s, 0) + 1
    acts = sum(1 for x in lines if ((x.get("e8") or {}).get("action") or x.get("action") or "hold") != "hold")
    out(f"reported: E-8's record, states {states}, {acts} actions (acts on nothing)")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="origin/forward-ledger")
    ap.add_argument("--path", default="data/shadow_ledger_v3.jsonl")
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--commits", default=None)
    ap.add_argument("--tgju", default=os.path.join(HERE, "data", "rd_dm", "tgju_prod_raw.json"))
    ap.add_argument("--asof", default=None)
    a = ap.parse_args(argv)
    asof = date.fromisoformat(a.asof) if a.asof else date.today()
    if a.ledger:
        committed = json.load(open(a.commits, encoding="utf-8")) if a.commits else {}
        return evaluate(a.ledger, committed, a.tgju, asof)
    try:
        text, committed = ledger_from_git(a.ref, a.path)
    except subprocess.CalledProcessError:
        print(f"no ledger {a.path} on {a.ref} (fetch the branch first; v3's ledger exists once its first line is written)")
        return {}
    return evaluate(text, committed, a.tgju, asof)


if __name__ == "__main__":
    main()
