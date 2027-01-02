"""What tgju's three standstills of 2026 do to NIGHT's range and to R3 (asked and approved 2027-01-02). Measure only.

The code is main's own (MAIN below), extracted unchanged into data/rd_fz/tree with the inputs of the branch
forward-ledger, which are what the latest line was scored from. NIGHT reads its sigma from that line
(main._calm_sigma), so the sigma is production's when engine_today.calm_today gives the line's figure back.

Choices, made before any result:
- A stretch is the rows from s (the first close of the run, a real move in) to e. AS IS: the panel untouched.
- LEFT OUT (the answer): rows s+1..e+1 are dropped, so both the still days and the first move after them go; 18K, the
  dollar, Tether and the coin are chain-linked for the returns, so no move appears across the join. Levels that are read
  as levels (the real dollar, the coin's premium) stay as they were.
- JOINED (beside it, decides nothing): rows s+1..e are dropped and the first move after is kept as one day's move.
- R3's latest reading: engine_today.risk_today, with the walk-forward calm series remade on each panel by main's
  rd_engine_calm. Its registered skill: rd_fall_risk.walk on panel_prod.json (RD_DATA_MAP.md 2.2, to 2026-10-29, +13.3% in
  P3), P3 from 2024-01-01; LEFT OUT drops the stretch's days from scoring too, so AS IS is also given on the same days.
- "If it stood still today": the latest panel with 1 to 13 rows added in which 18K, the dollar, Tether and the coin
  repeat their last close, as in January 2026; and the walk-forward sigma of the real January days.

    python research/rd_fz_frozen_effect.py setup | range | r3 | still     -> data/rd_fz/<part>.txt
"""
import contextlib, io, json, math, os, subprocess, sys, tarfile
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, "data"); FZ = os.path.join(D, "rd_fz")
TREE = os.path.join(FZ, "tree"); REPO = os.path.join(HERE, "..", "..", "gold-premium-monitor")
MAIN, LEDGER = "fa01250", "a90d6b6"
RUNS = (("2026-01-10", "2026-01-22"), ("2026-02-28", "2026-03-14"), ("2026-03-26", "2026-04-04"))
LINKED = ("g18", "usd", "tether", "coin")
Q_LOW, Q_HIGH = -1.11, 1.89                                   # src/analysis/nightly.py
L = []


def out(s): L.append(s); print(s, flush=True)


def setup():
    for rev, paths, dest in ((MAIN, ["research", "src", "config"], TREE), (LEDGER, ["data"], os.path.join(TREE, "research"))):
        os.makedirs(dest, exist_ok=True)
        raw = subprocess.run(["git", "-C", REPO, "archive", rev, *paths], capture_output=True, check=True).stdout
        tarfile.open(fileobj=io.BytesIO(raw)).extractall(dest, filter="data")
    sys.path.insert(0, os.path.join(TREE, "research"))
    import forward_inputs
    rows = forward_inputs.write_panel(os.path.join(TREE, "research", "data"))
    out(f"main {MAIN}, forward-ledger {LEDGER}: panel {len(rows)} rows to {rows[-1]['date']}")


def variant(rows, how):
    """(rows for the returns, rows for the levels): the same days, the first chain-linked when `how` is LEFT OUT."""
    linked, drop = [dict(r) for r in rows], set()
    at = {r["date"]: i for i, r in enumerate(rows)}
    if how == "AS IS":
        return linked, rows
    for a, b in RUNS:
        s, e = at[a], at[b]
        drop |= set(range(s + 1, e + (2 if how == "LEFT OUT" else 1)))
        if how == "LEFT OUT":
            for k in LINKED:
                x, y = rows[s][k], rows[e + 1][k]
                if x and y:
                    for j in range(s + 1):
                        if linked[j][k]:
                            linked[j][k] *= y / x
    keep = [i for i in range(len(rows)) if i not in drop]
    return [linked[i] for i in keep], [rows[i] for i in keep]


def mixed(linked, level):
    """The rows a model reads: 18K linked, the dollar at its own level (the real dollar)."""
    return [dict(v, g18=l["g18"]) for l, v in zip(linked, level)]


def calm_walk(e1, linked, tag):
    """main's rd_engine_calm walk-forward on these rows, in a folder of its own."""
    home = os.path.join(FZ, "walk_" + tag); os.makedirs(os.path.join(home, "data"), exist_ok=True)
    json.dump({"rows": linked}, open(os.path.join(home, "data", "panel.json"), "w", encoding="utf-8"))
    e1.HERE = home
    with contextlib.redirect_stdout(io.StringIO()):
        e1.main()
    return json.load(open(os.path.join(home, "data", "calm_forecasts_b.json"), encoding="utf-8"))


def edges(sigma): return tuple(100 * (math.exp(q * sigma * math.sqrt(3)) - 1) for q in (Q_LOW, Q_HIGH))


def main():
    part = sys.argv[1]
    if part == "setup":
        setup()
    else:
        sys.path.insert(0, os.path.join(TREE, "research"))
        import engine_today as eng, rd_engine_calm as e1, rd_fall_risk as e5, rd_windows_read as g4
        TD = os.path.join(TREE, "research", "data")
        rows = json.load(open(os.path.join(TD, "panel.json"), encoding="utf-8"))["rows"]
        line = [json.loads(x) for x in open(os.path.join(TD, "shadow_ledger_v3.jsonl"), encoding="utf-8")][-1]
        assert rows[-1]["date"] == line["date"], (rows[-1]["date"], line["date"])
    if part == "range":
        out(f"the line NIGHT reads: {line['date']}, sigma {line['calm_daily_vol']:.6%}")
        for how in ("AS IS", "LEFT OUT", "JOINED"):
            s = math.exp(eng.calm_today(variant(rows, how)[0])["X"]); lo, hi = edges(s)
            out(f"{how:9} sigma {s:.6%}  edges {lo:+.3f}% {hi:+.3f}%  against the line {100 * (s / line['calm_daily_vol'] - 1):+.3f}%")
    if part == "r3":
        out(f"the latest line: {line['date']}, R3 {line['R3']:.4%}, M0 {line['M0']:.4%}")
        stored = eng.load_calm(); eng.fill_from_ledger(stored)
        r = eng.risk_today(rows, stored); out(f"AS IS, the engine's own calm file: R3 {r['R3']:.4%}, M0 {r['M0']:.4%}")
        prod = json.load(open(os.path.join(D, "rd_dm", "panel_prod.json"), encoding="utf-8"))["rows"]
        prod = [r for r in prod if r["date"] <= "2026-10-29"]      # the registered cut; the first run lacked it (+16.6%, 807 days)
        macro = json.load(open(os.path.join(D, "macro.json"), encoding="utf-8"))
        res = {}
        for how in ("AS IS", "LEFT OUT", "JOINED"):
            tag = how.replace(" ", "")
            linked, level = variant(rows, how)
            r = eng.risk_today(mixed(linked, level), calm_walk(e1, linked, tag))
            out(f"{how:9} latest R3 {r['R3']:.4%}, M0 {r['M0']:.4%} (the calm series remade)")
            linked, level = variant(prod, how); use = mixed(linked, level)
            F, y = g4.drivers(use, macro, calm_walk(e1, linked, tag + "_reg")), e5.target(use)
            p, p0 = e5.walk(use, F, y, e5.R3), e5.walk(use, F, y, None)
            res[how] = {use[i]["date"]: (p[i], p0[i], y[i]) for i in p if i in p0 and y[i] is not None}

        def score(v, days):
            d = [v[k] for k in days if k in v]
            bm, b0 = (sum((t[m] - t[2]) ** 2 for t in d) for m in (0, 1))
            auc = e5.roc_auc_score([t[2] for t in d], [t[0] for t in d])
            return f"skill {100 * (1 - bm / b0):+.1f}%  AUC {auc:.2f}  falls {100 * sum(t[2] for t in d) / len(d):.0f}% of {len(d)} days"
        for name, a, b in e5.PERIODS:
            inside = lambda v: [k for k in v if a.isoformat() <= k <= b.isoformat()]
            for how in res:
                out(f"{name} {how:9} {score(res[how], inside(res[how]))}")
            out(f"{name} AS IS on the days LEFT OUT keeps: {score(res['AS IS'], inside(res['LEFT OUT']))}")
    if part == "still":
        base = math.exp(eng.calm_today(rows)["X"])
        out(f"today {base:.3%}: edges {edges(base)[0]:+.2f}% {edges(base)[1]:+.2f}%")
        for k in range(1, 14):
            s = math.exp(eng.calm_today(rows + [dict(rows[-1]) for _ in range(k)])["X"])
            out(f"{k:2} still rows: sigma {s:.3%} ({100 * (s / base - 1):+.0f}%), edges {edges(s)[0]:+.2f}% {edges(s)[1]:+.2f}%")
        walk = calm_walk(e1, rows, "still"); g = {r["date"]: r["g18"] for r in rows}; days = sorted(g)
        for a, b in (("2026-01-07", "2026-01-26"), ("2026-02-25", "2026-03-17"), ("2026-03-24", "2026-04-07")):
            for d in (x for x in days if a <= x <= b):
                X = (walk.get(d) or {}).get("X"); i = days.index(d)
                if X is not None:
                    lo, hi = edges(math.exp(X)); mv = 100 * (g[days[i + 3]] / g[d] - 1)
                    out(f"  {d} sigma {math.exp(X):.3%} edges {lo:+.1f}% {hi:+.1f}%, 3 rows on {mv:+.1f}% {'inside' if lo <= mv <= hi else 'OUTSIDE'}")
    open(os.path.join(FZ, part + ".txt"), "w", encoding="utf-8").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
