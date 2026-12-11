"""The engine's state today, for the forward test, version 3 (RD_DATA_MAP.md 2.3, frozen 2026-12-11).

Version 2 (E-8, frozen 2026-10-30, CPI carried from 2026-11-04) stood on a panel whose tgju dates ran a day early until
2025-08; re-run on true dates, E-8 fails its own test and E-5's R3 passes it (RD_DATA_MAP.md 2.2). Version 3 is:
1. **E-1b's calm forecast X**: the log of 18K's realised volatility over the 20 trading days from t+2, with its
   fallbacks as in version 2. H (the HAR on 18K alone) and P (persistence) are written beside it: V3-E1 scores X
   against H;
2. **E-5's R3**: the chance that 18K falls 10% or more within 40 trading days. M0, the training base rate, is
   written beside it: V3-R3 scores R3 against M0. R10 is dropped (it failed, and only it used world gold);
3. **the position: hold gold**. No position rule passed on true dates;
4. **E-8's line as a record only**: its state (in, back, entry) beside the forecasts, judged by no mark and acting on
   nothing; no return (the fixed-income column is empty after 2026-10-13).
The marks, counted from the first line, on the days whose outcome has closed by then: V3-E1 (X's squared error on the log
realised volatility 5% or more below H's) at 18 months; V3-R3 (Brier skill against M0 of +2% or more AND luck at most
5%) at 24 months. Coverage of two bands and X against P are written, not judged.

One run:
1. refreshes the inputs: tgju's histories (direct; 18K and the dollar through production's own fetch), CBOE's GVZ and VIX
   and the IMF's CPI (through the system proxy), and rebuilds the research panel on true dates (forward_inputs.py);
2. fits X, H and R3 on every day whose outcome is complete, and scores today;
3. applies the frozen E-8 rule to the record:
   - **in:** half into fixed income when R3 >= 0.30;
   - **back:** 3 x the forecast daily volatility x the square root of the days in above the entry close at any
     time, or, after 5 days, R3 below 0.30 with 18K's close above the entry close;
4. appends one line to research/data/shadow_ledger_v3.jsonl. The line is written before its outcome exists. Version 2's
   33 lines and version 1's stay as they are; on version 3's first day version 2 gets one closing line.

The calm forecasts of the days before the first line are the walk-forward run of rd_engine_calm on the panel above,
made once, on the first run, and kept as data/calm_forecasts_v3.json; the lines' own forecasts follow it.

It never sends anything and never touches production. Before 21:00 Tehran a candle dated today is not closed,
so it is left out and the last closed day is scored. Closed days missed since the last line (the laptop was off),
up to 15, are scored first, each from the rows up to it only, and marked "late"; the evaluation can leave them
out. GitHub's runner runs it after the 06:00 Tehran run (.github/workflows/forward-test.yml, PROJECT_OPERATIONS.md
section 18); research/run_engine_today.cmd is the workstation's way (SP_D_HANDOFF.md section 82).

    python research/engine_today.py [--no-refresh]
"""

import io
import json
import math
import os
import shutil
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone

import numpy as np
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = os.path.join(HERE, "data")
LEDGER = os.path.join(DATA, "shadow_ledger_v3.jsonl")
LEDGER_V2 = os.path.join(DATA, "shadow_ledger_v2.jsonl")
CALM_FILE = os.path.join(DATA, "calm_forecasts_v3.json")
VERSION = 3
THRESHOLD, MIN_STAY, HARD_K = 0.30, 5, 3.0
CLOSED_BY = 21                                   # Tehran hour after which today's candle counts as closed
MAX_LATE = 15                                    # closed days a run catches up when the laptop was off
BAND_DAYS, BAND_SKIP, BAND_MIN = 771, 21, 250    # the bands' window (rd_v3_power.py): closed days among the last 750
Z80 = 1.2816                                     # the 80% band on the 20-day move
FROZEN = ("Forward test v3, frozen 2026-12-11 (RD_DATA_MAP.md 2.3): E-1b's calm forecast X and E-5's R3 on the panel "
          "of true dates, hold gold, E-8's line as a record only; V3-E1 at 18 months and V3-R3 at 24 months from the first line")


def refresh():
    """Fresh inputs: tgju direct; CBOE and the IMF through the system proxy (Psiphon), whatever its port."""
    subprocess.run([sys.executable, os.path.join(HERE, "fetch_tgju_more.py")], check=True, capture_output=True)
    import forward_inputs
    direct = requests.Session()                  # production's fetch reads tgju without the system proxy
    direct.trust_env = False
    real_get, requests.get = requests.get, direct.get
    try:
        forward_inputs.refresh_production(DATA)
    finally:
        requests.get = real_get
    s = requests.Session()                       # trust_env: the system proxy reaches what Iran cannot
    for name, url in (("gvz.csv", "https://cdn.cboe.com/api/global/us_indices/daily_prices/GVZ_History.csv"),
                      ("vix.csv", "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv")):
        r = s.get(url, timeout=90, headers={"User-Agent": "Mozilla/5.0"})
        if r.ok and r.text.startswith("DATE"):
            open(os.path.join(DATA, name), "w", encoding="utf-8").write(r.text)
    macro_path = os.path.join(DATA, "macro.json")
    macro = json.load(open(macro_path, encoding="utf-8"))
    for key, country in (("cpi_iran", "IRN"), ("cpi_us", "USA")):
        try:
            d = s.get(f"https://api.imf.org/external/sdmx/2.1/data/IMF.STA,CPI/{country}.CPI._T.IX.M", timeout=90,
                      headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}).json()
            obs = d["structure"]["dimensions"]["observation"][0]["values"]
            ser = next(iter(d["dataSets"][0]["series"].values()))["observations"]
            macro[key] = sorted((obs[int(k)]["id"], float(v[0])) for k, v in ser.items() if v and v[0] is not None)
        except Exception as e:  # noqa: BLE001 -- the last copy stays
            print(f"CPI {country} not refreshed: {e}")
    json.dump(macro, open(macro_path, "w"), indent=0)
    import build_flows
    with redirect_stdout(io.StringIO()):
        try:
            build_flows.main()
        except Exception as e:  # noqa: BLE001 -- the flows are not the candidate's inputs
            print(f"flows not rebuilt: {e}")
        forward_inputs.write_panel(DATA)


def calm_today(rows):
    """Today's X, H and P: X is E-1b's ridge on the days whose outcome is complete (an input today lacks is left out of
    the fit), H the HAR on 18K alone, P persistence (the 20-day volatility itself). Logs of the daily volatility."""
    import rd_engine_calm as e1
    X, y = e1.build(rows)
    n = len(rows)
    train = [j for j in range(n - 21) if y[j] is not None]
    today = X[-1]
    use = [k for k in e1.X_NAMES if today[k] is not None]
    tr = [(X[j], y[j]) for j in train if all(X[j][k] is not None for k in use)]
    out = {"X": float(e1.fit_predict(tr, [today], use, e1.RIDGE)[0]), "used": use, "P": today["rv20"]}
    h_use = [k for k in e1.H_NAMES if today[k] is not None]
    h_tr = [(X[j], y[j]) for j in train if all(X[j][k] is not None for k in h_use)]
    out["H"] = float(e1.fit_predict(h_tr, [today], h_use, 1e-9)[0]) if len(h_use) == len(e1.H_NAMES) and len(h_tr) >= 250 else None
    out["y"] = y
    return out


def bands(rows, calm_series, y, x):
    """What coverage is reported against: X's 80% interval on the log realised volatility (X plus the 10th and 90th
    percentiles of the errors of the last 750 days whose outcome has closed) and the 80% band on the 20-day move (the
    trailing mean of the closed moves, plus or minus 1.2816 x exp(X) x sqrt(20)). Reported, not judged
    (RD_DATA_MAP.md 2.3). None where fewer than 250 days are closed."""
    n = len(rows)
    i = n - 1
    window = range(max(0, i - BAND_DAYS), i - BAND_SKIP)
    errors = [y[j] - calm_series[rows[j]["date"]]["X"] for j in window
              if y[j] is not None and (calm_series.get(rows[j]["date"]) or {}).get("X") is not None]
    moves = [math.log(rows[j + 21]["g18"] / rows[j + 1]["g18"]) for j in window
             if j + 21 < n and rows[j + 21]["g18"] and rows[j + 1]["g18"]]
    vol = move = None
    if len(errors) >= BAND_MIN:
        lo, hi = np.percentile(errors, [10, 90])
        vol = [x + float(lo), x + float(hi)]
    if len(moves) >= BAND_MIN:
        mean, half = float(np.mean(moves)), Z80 * math.exp(x) * math.sqrt(20)
        move = [mean - half, mean + half]
    return {"vol": vol, "move": move}


def risk_today(rows, calm_series):
    """R3 today and M0, the training base rate it is scored against. R10 is not computed (dropped in version 3)."""
    import rd_fall_risk as e5
    import rd_windows_read as g4
    macro = json.load(open(os.path.join(DATA, "macro.json"), encoding="utf-8"))
    F = g4.drivers(rows, macro, calm_series, asof=g4.cpi_asof_carried)
    y = e5.target(rows)
    n = len(rows)
    train = [j for j in range(n - 41) if y[j] is not None and rows[j]["date"] >= "2015-03-15"]
    use = [k for k in e5.R3 if F[-1][k] is not None]
    got = e5.fit(train, [n - 1], F, y, use, 0.3)
    return {"R3": got.get(n - 1), "R3_inputs": {k: F[-1][k] for k in use},
            "M0": sum(y[j] for j in train) / len(train) if train else None}


def fill_from_ledger(calm_series, ledgers=None):
    """The calm forecasts the stored file lacks, from the ledger's own lines; returns how many. A line's calm_daily_vol
    was forecast on its day, out of sample, so the next days' R3 trains on it (SP_D_HANDOFF.md 111, F14). A value the
    file has is kept."""
    filled = 0
    for path in ledgers or (LEDGER,):
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for text in f:
                line = json.loads(text)
                day = calm_series.setdefault(line["date"], {})
                if day.get("X") is None:
                    day["X"] = math.log(line["calm_daily_vol"])
                    filled += 1
    return filled


def load_calm():
    """The calm forecasts before the first line: data/calm_forecasts_v3.json, made on the first run from the panel by
    rd_engine_calm's own walk-forward (monthly refit, purged by 21 days, each day from the data before its month)."""
    if not os.path.exists(CALM_FILE):
        import rd_engine_calm as e1
        old = os.path.join(DATA, "calm_forecasts_b.json")            # version 2's file, not touched
        kept = old + ".v2" if os.path.exists(old) else None
        if kept:
            shutil.copyfile(old, kept)
        try:
            with redirect_stdout(io.StringIO()):
                e1.main()
            os.replace(old, CALM_FILE)
        finally:
            if kept:
                os.replace(kept, old)
    with open(CALM_FILE, encoding="utf-8") as f:
        return json.load(f)


def read_ledger(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def close_version_2(first_date, now=None):
    """Version 2's closing line, once, on version 3's first day: the ledger is otherwise untouched, and its last state
    (gold: no position left open) is carried in it. Returns whether it was written."""
    lines = read_ledger(LEDGER_V2) if os.path.exists(LEDGER_V2) else []
    if not lines or lines[-1].get("closed"):
        return False
    last = lines[-1]
    closing = {"recorded_at": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"), "date": first_date,
               "closed": "stopped, superseded by v3", "state": last.get("state"), "entry": last.get("entry"),
               "last_line": last["date"]}
    with open(LEDGER_V2, "a", encoding="utf-8") as f:
        f.write(json.dumps(closing, ensure_ascii=False) + "\n")
    return True


def main():
    if "--no-refresh" not in sys.argv:
        refresh()
    with open(os.path.join(DATA, "panel.json"), encoding="utf-8") as f:
        rows = json.load(f)["rows"]
    tehran = datetime.now(timezone.utc) + timedelta(hours=3, minutes=30)
    if rows[-1]["date"] == tehran.date().isoformat() and tehran.hour < CLOSED_BY:
        rows = rows[:-1]                         # today's candle is not closed yet: score the last closed day
    calm_series = load_calm()
    fill_from_ledger(calm_series)
    lines = read_ledger(LEDGER) if os.path.exists(LEDGER) else []
    done = lines[-1]["date"] if lines else None
    todo = [k for k, r in enumerate(rows) if done is None or r["date"] > done][-1 if done is None else 0:]
    if not todo:
        print(f"already recorded for {done}")
        return
    if len(todo) > MAX_LATE + 1:                 # a long absence stays a gap: revisions grow with the delay
        print(f"{len(todo) - MAX_LATE - 1} closed days left as a gap after {done}")
        todo = todo[-(MAX_LATE + 1):]
    if not lines and close_version_2(rows[todo[0]]["date"]):
        print("version 2 closed: stopped, superseded by v3")
    prev = (lines[-1]["e8"] if lines else None) or {"state": "gold"}
    for k in todo:                               # each missed day from the rows up to it only, marked late
        line = record(rows[:k + 1], calm_series, prev, late=k != len(rows) - 1)
        prev = line["e8"]


def record(rows, calm_series, prev, late):
    calm = calm_today(rows)
    calm_series[rows[-1]["date"]] = dict(calm_series.get(rows[-1]["date"], {}), X=calm["X"])
    risk = risk_today(rows, calm_series)
    last = rows[-1]
    state, entry = prev.get("state", "gold"), prev.get("entry")
    action = "hold"
    if state == "gold" and risk["R3"] is not None and risk["R3"] >= THRESHOLD:
        state, action = "half", "in: half into fixed income at the next close"
        entry = {"date": last["date"], "g18": last["g18"], "sigma": math.exp(calm["X"])}
    elif state == "half" and entry:
        days = sum(1 for r in rows if r["date"] > entry["date"])
        rise = math.log(last["g18"] / entry["g18"])
        if rise > HARD_K * entry["sigma"] * math.sqrt(max(days, 1)):
            state, action, entry = "gold", "back: the hard stop", None
        elif days >= MIN_STAY and risk["R3"] is not None and risk["R3"] < THRESHOLD and last["g18"] > entry["g18"]:
            state, action, entry = "gold", "back: the risk has passed and the price recovered", None
    line = {"version": VERSION, "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rule": FROZEN,
            "date": last["date"], "g18": last["g18"], "usd": last["usd"],
            "inputs_last": {k: max((r["date"] for r in rows if r.get(k) is not None), default=None)
                            for k in ("g18", "usd", "tether", "coin", "gvz_prev", "fi")},
            "calm_daily_vol": math.exp(calm["X"]),
            "calm_har_daily_vol": math.exp(calm["H"]) if calm["H"] is not None else None,
            "calm_persist_daily_vol": math.exp(calm["P"]) if calm["P"] is not None else None,
            "bands": bands(rows, calm_series, calm["y"], calm["X"]),
            "R3": risk["R3"], "M0": risk["M0"], "position": "hold gold",
            "e8": {"state": state, "action": action, "entry": entry}}
    if late:
        line["late"] = True                      # written after its day, from the data up to that day
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(json.dumps({"date": line["date"], "calm_daily_vol": line["calm_daily_vol"], "R3": line["R3"], "M0": line["M0"],
                      "e8": line["e8"]}, ensure_ascii=False))
    return line


if __name__ == "__main__":
    main()
