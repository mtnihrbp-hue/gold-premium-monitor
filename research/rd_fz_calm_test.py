"""E-1 and E-1b, the calm model's own registered test, without tgju's three standstills of 2026 (asked 2027-01-02, after
RD_PREDICTION.md 10.13). Measure only.

main's rd_engine_calm, unchanged (rd_fz_frozen_effect.py setup), on panel_prod.json cut at 2026-10-29, its own periods and its
own mark: the squared error on the log of the next 20 days' volatility 5% or more lower, in 2 of 3 periods, H against P and
X against H. E-1 is CALM_COMPLETE = 1, E-1b 0.75.

Choices, made before any result:
- The versions are rd_fz_frozen_effect.variant's, as in 10.13. LEFT OUT removes the 33 rows ONLY (the still days and the first
  move after each stretch); the days whose windows reached them stay, and their windows then close over the gap with the
  next real moves. JOINED removes the 30 still rows and keeps that move.
- A scored day is TOUCHED when a removed row (the 33) lies in its outcome (rows t+2 to t+21) or in its inputs (rows t-59 to t);
  the two are counted apart. Beside the three versions, deciding nothing: all three are also scored on the days that are not
  touched (UNTOUCHED), so what is left is the model's training alone.
- AS IS must give back RD_DATA_MAP.md 2.2's twelve figures at their one decimal. If one differs, the script stops before it prints
  another version.
- What a fail would mean for NIGHT: the share of 3-row moves inside its printed edges (-1.11 / +1.89) and above the low one (the
  printed 90%), with sigma from X, H and P, from 2018 to the cut, AS IS. If H and P hold them as X does, the range leans on
  sigma's level and not on X beating H.

    python research/rd_fz_calm_test.py     -> data/rd_fz/calm_test.txt
"""
import json, math, os, sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rd_fz_frozen_effect as fz  # noqa: E402

HOW = ("AS IS", "LEFT OUT", "JOINED")
TESTS = (("E-1", 1.0), ("E-1b", 0.75))
NOTES = {("E-1", "HP"): (17.6, 19.0, 21.1), ("E-1", "XH"): (-11.1, 24.9, 18.0),          # RD_DATA_MAP.md 2.2, aligned
         ("E-1b", "HP"): (-4.5, 24.3, 19.7), ("E-1b", "XH"): (-4.7, 28.0, 20.7)}
L = []


def out(s): L.append(s); print(s, flush=True)


def panel():
    rows = json.load(open(os.path.join(fz.D, "rd_dm", "panel_prod.json"), encoding="utf-8"))["rows"]
    return [r for r in rows if r["date"] <= "2026-10-29"]


def walk(job):
    """main's walk-forward for one test and version: {date: {P, H, X, actual}}, and its periods."""
    (name, complete), how = job
    sys.path.insert(0, os.path.join(fz.TREE, "research"))
    import contextlib, io
    import rd_engine_calm as e1
    e1.COMPLETE = complete
    home = os.path.join(fz.FZ, f"calmtest_{name}_{how.replace(' ', '')}"); os.makedirs(os.path.join(home, "data"), exist_ok=True)
    json.dump({"rows": fz.variant(panel(), how)[0]}, open(os.path.join(home, "data", "panel.json"), "w", encoding="utf-8"))
    e1.HERE = home
    with contextlib.redirect_stdout(io.StringIO()):
        e1.main()
    f = "calm_forecasts.json" if complete >= 1 else "calm_forecasts_b.json"
    return name, how, json.load(open(os.path.join(home, "data", f), encoding="utf-8")), [(p, a.isoformat(), b.isoformat()) for p, a, b in e1.PERIODS]


def score(v, periods, skip=()):
    """Per period (days, H against P, X against H), in percent."""
    res = []
    for _, a, b in periods:
        d = [r for k, r in v.items() if a <= k <= b and k not in skip and r.get("actual") is not None and all(m in r for m in "PHX")]
        m = {k: sum((r[k] - r["actual"]) ** 2 for r in d) / len(d) for k in "PHX"}
        res.append((len(d), 100 * (1 - m["H"] / m["P"]), 100 * (1 - m["X"] / m["H"])))
    return res


def main():
    with ProcessPoolExecutor(3) as ex:
        got = list(ex.map(walk, [(t, h) for t in TESTS for h in HOW]))
    runs, periods = {(n, h): v for n, h, v, _ in got}, got[0][3]
    bad = []
    for name, _ in TESTS:
        s = score(runs[name, "AS IS"], periods)
        for k, key in ((1, "HP"), (2, "XH")):
            mine = tuple(round(x[k], 1) for x in s)
            bad += [(name, key, mine, NOTES[name, key])] if mine != NOTES[name, key] else []
    if bad:
        out(f"STOP: AS IS does not give back RD_DATA_MAP.md 2.2: {bad}")
    else:
        out("AS IS gives back RD_DATA_MAP.md 2.2's twelve figures")
        rows = panel(); at = {r["date"]: i for i, r in enumerate(rows)}
        gone = {i for a, b in fz.RUNS for i in range(at[a] + 1, at[b] + 2)}
        ahead = {r["date"] for i, r in enumerate(rows) if gone & set(range(i + 2, i + 22))}
        behind = {n: {r["date"] for i, r in enumerate(rows) if gone & set(range(i - n + 1, i + 1))} for n in (5, 20, 60)}
        touched = ahead | behind[60]
        for name, _ in TESTS:
            v = runs[name, "AS IS"]
            d = {k for k, r in v.items() if k >= "2024-01-01" and r.get("actual") is not None and all(m in r for m in "PHX")}
            out(f"{name}: {len(gone)} rows removed; of {len(d)} days scored in P3, touched ahead {len(d & ahead)}, by the 5-day input "
                f"{len(d & behind[5])}, 20-day {len(d & behind[20])}, 60-day {len(d & behind[60])}, in any way {len(d & touched)}")
        for name, _ in TESTS:
            for skip, lab in ((frozenset(), "all days"), (touched, "UNTOUCHED")):
                for how in HOW:
                    s = score(runs[name, how], periods, skip)
                    ok = [sum(x[k] >= 5 for x in s) for k in (1, 2)]
                    out(f"{name:4} {how:9} {lab:9} days {' / '.join(str(x[0]) for x in s)}; H vs P "
                        + " / ".join(f"{x[1]:+.1f}" for x in s) + f" {'PASS' if ok[0] >= 2 else 'FAIL'} ({ok[0]} of 3); X vs H "
                        + " / ".join(f"{x[2]:+.1f}" for x in s) + f" {'PASS' if ok[1] >= 2 else 'FAIL'} ({ok[1]} of 3)")
        v, g = runs["E-1b", "AS IS"], [r["g18"] for r in rows]
        for model in "XHP":
            z = [(math.log(g[i + 3] / g[i]) / (math.exp(v[r["date"]][model]) * math.sqrt(3))) for i, r in enumerate(rows[:-3])
                 if r["date"] >= "2018-01-01" and all(m in v.get(r["date"], {}) for m in "XHP")]
            out(f"NIGHT's edges with sigma from {model}: inside {100 * sum(fz.Q_LOW < x < fz.Q_HIGH for x in z) / len(z):.1f}%, "
                f"above the low one {100 * sum(x > fz.Q_LOW for x in z) / len(z):.1f}% of {len(z)} days")
    open(os.path.join(fz.FZ, "calm_test.txt"), "w", encoding="utf-8").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
