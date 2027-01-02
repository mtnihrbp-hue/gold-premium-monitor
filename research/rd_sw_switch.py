"""S, a switch between the calm model's X and H (RD_PREDICTION.md 11, registered before this run). Measure only.

    python research/rd_sw_switch.py     -> data/rd_sw/switch.txt
"""
import json, math, os, random, statistics as st, sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rd_fz_calm_test as ct  # noqa: E402
import rd_fz_frozen_effect as fz  # noqa: E402

CUT, FLOOR, TAIL, MARK = 1.635198, 0.2, 20, 5.0
SHIFTS, MIN_SHIFT = 500, 60
OUT = os.path.join(fz.D, "rd_sw")
L = []


def out(s): L.append(s); print(s, flush=True)


def days_of(how, v):
    """One dict per panel row: the switch, the errors, and what the range needs."""
    rows = fz.variant(ct.panel(), how)[0]
    g, n, res, fast = [r["g18"] for r in rows], len(rows), [], []
    for i, r in enumerate(rows):
        f = v.get(r["date"]) or {}
        sigma = math.exp(f["X"]) if "X" in f else None
        hot = False
        if sigma and i >= 5:
            rv5 = math.sqrt(sum(math.log(g[k] / g[k - 1]) ** 2 for k in range(i - 4, i + 1)) / 5)
            hot = max(rv5, FLOOR * sigma) / sigma >= CUT
        fast.append(hot)
        d = {"date": r["date"], "i": i, "fast": hot, "shock": any(fast[max(0, i - TAIL + 1):])}
        d["scored"] = r["date"] >= "2018-01-01" and f.get("actual") is not None and all(m in f for m in "PHX")
        if r["date"] >= "2018-01-01" and all(m in f for m in "PHX"):
            d.update(X=f["X"], H=f["H"], S=f["H"] if d["shock"] else f["X"])
            d["move"] = math.log(g[i + 3] / g[i]) if i + 3 < n else None
        if d["scored"]:
            d.update({"e" + m: (d[m] - f["actual"]) ** 2 for m in "XHS"})
        res.append(d)
    return res


def gain(d, a, b):
    """How far a's squared error is below b's, in percent."""
    return 100 * (1 - sum(x["e" + a] for x in d) / sum(x["e" + b] for x in d))


def episodes(days):
    runs, cur = [], []
    for d in days:
        if d["shock"]:
            cur.append(d)
        elif cur:
            runs.append(cur); cur = []
    return runs + ([cur] if cur else [])


def luck(d):
    real = sum(x["eX"] - x["eS"] for x in d); on = [x["shock"] for x in d]; diff = [x["eX"] - x["eH"] for x in d]
    rnd, n = random.Random(1), len(d)
    hits = 0
    for _ in range(SHIFTS):
        k = rnd.randrange(MIN_SHIFT + 1, n - MIN_SHIFT)
        hits += sum(diff[i] for i in range(n) if on[(i + k) % n]) >= real - 1e-12
    return 100 * hits / SHIFTS


def main():
    os.makedirs(OUT, exist_ok=True)
    with ProcessPoolExecutor(2) as ex:
        got = list(ex.map(ct.walk, [(("E-1b", 0.75), h) for h in ("AS IS", "LEFT OUT")]))
    periods, passed = got[0][3], []
    for _, how, v, _ in got:
        days = days_of(how, v); sc = [d for d in days if d["scored"]]
        in_p = lambda p, d: p[1] <= d["date"] <= p[2]
        out(f"\n=== {how}: {len(sc)} scored days")
        m1, m2, m3 = 0, True, True
        for p in periods:
            d = [x for x in sc if in_p(p, x)]; sh = [x for x in d if x["shock"]]; ca = [x for x in d if not x["shock"]]
            sx, sh_, xh = gain(d, "S", "X"), gain(d, "S", "H"), gain(d, "X", "H")
            m1 += sx >= MARK; m2 &= sh_ >= 0; m3 &= sx >= 0 or p[0] == "P3"
            out(f"{p[0]}: {len(d)} days, fast {sum(x['fast'] for x in d)}, in shock {len(sh)} ({100 * len(sh) / len(d):.0f}%); S vs X {sx:+.1f}%, "
                f"S vs H {sh_:+.1f}%, X vs H {xh:+.1f}% (shock days {gain(sh, 'X', 'H'):+.1f}%, other days {gain(ca, 'X', 'H'):+.1f}%)")
        lk = luck(sc)
        ok = m1 >= 2 and m2 and m3 and lk < 5
        passed.append(ok)
        out(f"marks: +5% over X in {m1} of 3; never worse than H {m2}; not worse than X in P1, P2 {m3}; luck {lk:.1f}% -> {'PASS' if ok else 'FAIL'}")

        eps = [e for e in episodes(days) if e[-1]["date"] >= "2018-01-01"]
        val = lambda e: sum(x["eX"] - x["eH"] for x in e if x["scored"])
        rows = [(e, val(e), sum(x["scored"] for x in e)) for e in eps]
        out(f"episodes: {len(rows)}, {sum(1 for r in rows if r[2])} with scored days; the switch helped in {sum(r[1] > 0 for r in rows if r[2])}")
        for e, s, k in rows:
            out(f"  {e[0]['date']} to {e[-1]['date']}: {len(e)} rows, {k} scored, X's error less H's {s:+.2f}" + (f" ({s / k:+.3f} a day)" if k else ""))
        tot, pos = sum(r[1] for r in rows), sorted((r[1] for r in rows if r[1] > 0), reverse=True)
        out(f"  net {tot:+.2f}; gains {sum(pos):.2f}, losses {sum(r[1] for r in rows if r[1] < 0):.2f}; the best one {sum(pos[:1]):.2f}, the best two {sum(pos[:2]):.2f}")

        before = {k for e in eps for k in range(e[0]["i"] - 21, e[0]["i"])}
        cls = lambda x: "shock" if x["shock"] else "before" if x["i"] in before else "rest"
        for p in periods + [("all", "2018-01-01", "2100-01-01")]:
            out(f"before and after, {p[0]}: " + "; ".join(
                f"{c} {len(d)} days {sum(x['eX'] - x['eH'] for x in d):+.2f}" for c in ("before", "shock", "rest")
                for d in [[x for x in sc if in_p(p, x) and cls(x) == c]]))
        base = ct.panel(); at = {r["date"]: i for i, r in enumerate(base)}
        gone = {i for a, b in fz.RUNS for i in range(at[a] + 1, at[b] + 2)}
        group = {"ahead only": [], "inputs only": [], "both": []}
        for x in sc:
            i = at[x["date"]]; a, b = bool(gone & set(range(i + 2, i + 22))), bool(gone & set(range(i - 59, i + 1)))
            if a or b:
                group["both" if a and b else "ahead only" if a else "inputs only"].append(x)
        out("10.14's touched days: " + "; ".join(f"{k} {len(d)} days {sum(x['eX'] - x['eH'] for x in d):+.2f}, {sum(x['shock'] for x in d)} in shock"
                                                 for k, d in group.items()))
        rg = [d for d in days if d.get("move") is not None]
        for lab, d in (("all days", rg), ("shock days", [x for x in rg if x["shock"]])):
            for m in "XS":
                z = [x["move"] / (math.exp(x[m]) * math.sqrt(3)) for x in d]
                w = [100 * (math.exp(fz.Q_HIGH * math.exp(x[m]) * math.sqrt(3)) - math.exp(fz.Q_LOW * math.exp(x[m]) * math.sqrt(3))) for x in d]
                out(f"range, {lab} ({len(d)}), sigma from {m}: inside {100 * sum(fz.Q_LOW < t < fz.Q_HIGH for t in z) / len(z):.1f}%, above the low edge "
                    f"{100 * sum(t > fz.Q_LOW for t in z) / len(z):.1f}%, median width {st.median(w):.2f}%")
    out(f"\nVERDICT: {'PASS' if all(passed) else 'FAIL'} (both versions must pass)")
    open(os.path.join(OUT, "switch.txt"), "w", encoding="utf-8").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
