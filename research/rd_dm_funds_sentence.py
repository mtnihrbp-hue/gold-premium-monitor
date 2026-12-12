"""The claims register's funds_week_rates, re-verified against the funds sentence merged to main (c468b37, SP-D 129.5):

    "Sellers' per-head amount X times the buyers' (typical Y over the past year): <zone words>.
     Next trade week vs ...: L% to close lower (typical 41%); C% to <drop|rise> to <level>."

Production's own analysis.nightly.funds_view is run, from `git archive <ref> src` (default origin/main), on every fund
week of the record, as of the Thursday after it (the week closed). The flows are the record the rates were measured on:
src/seed/gold_fund_daily.json, read directly (no database path at all; the same blob on rd-orderflow and on main).

The marks, written before the run (2026-12-12):
1. The rates carry: production's zone equals the zone research measured the rates on (rd_dm_recheck_funds.py: the
   week's power ranked in the 52 counted weeks before, 40 / 80) on every ranked week. Then 48 / 35 / 39, typical 41,
   and 23 / 30 / 19 stand as the record's rates (recheck_funds.txt: 48.1 / 35.2 / 38.7, 41.3; 23.0 / 29.6 / 19.4).
2. The words: X (sellers' per head over buyers') against Y (its median over the same weeks the zone is ranked in):
   - SELLERS "above usual": X > Y on every SELLERS week, and the printed X (2 decimals) above the printed Y on every one;
   - CROWDED "well below usual": X < Y on every CROWDED week, printed X below printed Y on every one, and X / Y <= 0.85
     on at least 90% of them ("well");
   - BUYERS "near usual": the 10th-90th percentile of X / Y inside 0.85-1.15.
   A word that fails its mark is reported as contradicted on the share of weeks that fail it.
3. Reported, not judged: "over the past year": the calendar span of the 52 weeks Y is taken over.

    python research/rd_dm_funds_sentence.py [REF]   -> research/data/rd_dm/funds_sentence.txt
"""
import io
import json
import math
import os
import statistics as st
import subprocess
import sys
import tarfile
import tempfile
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "data", "rd_dm", "funds_sentence.txt")


def production_src(ref):
    tmp = tempfile.mkdtemp(prefix="rd_funds_src_")
    blob = subprocess.run(["git", "archive", ref, "src"], capture_output=True, cwd=ROOT, check=True).stdout
    tarfile.open(fileobj=io.BytesIO(blob)).extractall(tmp, filter="data")
    sha = subprocess.run(["git", "rev-parse", "--short", ref], capture_output=True, text=True, cwd=ROOT,
                         check=True).stdout.strip()
    return os.path.join(tmp, "src"), sha


def seed_flows():
    seed = json.load(open(os.path.join(ROOT, "src", "seed", "gold_fund_daily.json"), encoding="utf-8"))
    return {date.fromisoformat(k): v[:4] for k, v in seed["days"].items()}


def research_zones(flows):
    """rd_dm_recheck_funds.py's zones, unchanged: {week start: zone}."""
    week = lambda d: d - timedelta(days=(d.weekday() - 5) % 7)
    weeks = {}
    for d in sorted(flows):
        weeks.setdefault(week(d), []).append(d)

    def power(days):
        bv, bc, sv, sc = (sum(flows[d][k] for d in days) for k in range(4))
        return (bv / bc) / (sv / sc) if bv and bc and sv and sc else None

    def rank(history, value):
        h = [x for x in history if x is not None and math.isfinite(x)]
        return 100 * sum(1 for x in h if x < value) / len(h) if len(h) >= 26 and value is not None else None

    full = [w for w in sorted(weeks) if len(weeks[w]) >= 3 and power(weeks[w])]
    zone = lambda r: None if r is None else "SELLERS" if r < 40 else "BUYERS" if r < 80 else "CROWDED"
    return {w: zone(rank([power(weeks[x]) for x in full[max(0, i - 52):i]], power(weeks[w]))) for i, w in enumerate(full)}, weeks


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, round(q * (len(xs) - 1))))]


def main():
    ref = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    src, sha = production_src(ref)
    sys.path.insert(0, src)
    from analysis import nightly as N    # noqa: E402
    flows = seed_flows()
    rz, weeks = research_zones(flows)
    out = [f"production's code: {ref} ({sha}); flows: the seed, {len(flows)} days, {min(flows)} to {max(flows)}"]

    rows, mism = [], []
    for w in sorted(rz):
        thursday = w + timedelta(days=5)
        upto = {d: v for d, v in flows.items() if d <= thursday}
        v = N.funds_view(upto, thursday)
        z = v.get("zone") if v else None
        if z != rz[w]:
            mism.append((w, rz[w], z))
        if z:
            counted = [x for x in sorted(weeks) if x < w and len(weeks[x]) >= N.MIN_SESSIONS and N._stats(flows, weeks[x])]
            span = (w - counted[-N.TRAIL:][0]).days
            rows.append({"week": w, "zone": z, "x": v["ratio"], "y": v["typical"], "span": span})

    ranked = [w for w in rz if rz[w]]
    out.append(f"\n1. The rates carry: zones equal on {sum(1 for w in ranked if (w, rz[w]) not in [(m[0], m[1]) for m in mism])}"
               f" of {len(ranked)} ranked weeks; mismatches {len(mism)}" + (f": {mism[:10]}" if mism else "")
               + f" -> {'HOLDS' if not mism else 'FAILS'}")
    out.append("   production's constants: WEEK_RECORD " + json.dumps(N.WEEK_RECORD) + f", TYPICAL_LOWER {N.TYPICAL_LOWER}")

    out.append("\n2. The words, X = sellers' per head / buyers', Y = its median over the 52 weeks the zone is ranked in")
    verdicts = {}
    for z, word in (("SELLERS", "above usual"), ("BUYERS", "near usual"), ("CROWDED", "well below usual")):
        g = [r for r in rows if r["zone"] == z]
        q = [r["x"] / r["y"] for r in g]
        above = sum(r["x"] > r["y"] for r in g)
        p_above = sum(round(r["x"], 2) > round(r["y"], 2) for r in g)
        p_below = sum(round(r["x"], 2) < round(r["y"], 2) for r in g)
        p_equal = sum(round(r["x"], 2) == round(r["y"], 2) for r in g)
        line = (f"   {z:8} \"{word}\": n {len(g)}; X > Y {above}; printed X above / equal / below printed Y "
                f"{p_above} / {p_equal} / {p_below}; X / Y min {min(q):.3f}, 10th {pct(q, .1):.3f}, median {st.median(q):.3f},"
                f" 90th {pct(q, .9):.3f}, max {max(q):.3f}")
        if z == "SELLERS":
            ok = above == len(g) and p_above == len(g)
            fail = len(g) - min(above, p_above)
        elif z == "CROWDED":
            well = sum(x <= 0.85 for x in q)
            ok = above == 0 and p_below == len(g) and well >= 0.9 * len(g)
            fail = len(g) - min(len(g) - above, p_below, well)
            line += f"; X / Y <= 0.85 on {well} ({well / len(g):.0%})"
        else:
            ok = 0.85 <= pct(q, .1) and pct(q, .9) <= 1.15
            inside = sum(0.85 <= x <= 1.15 for x in q)
            fail = len(g) - inside
            line += f"; inside 0.85-1.15 {inside} ({inside / len(g):.0%})"
        verdicts[z] = ok
        out.append(line + f" -> {'HOLDS' if ok else f'CONTRADICTED on {fail} of {len(g)} weeks'}")

    spans = [r["span"] for r in rows]
    out.append(f"\n3. Reported: the 52 weeks Y is taken over span {min(spans)}-{max(spans)} days (median {st.median(spans):.0f});"
               f" over 400 days on {sum(s > 400 for s in spans)} of {len(spans)} weeks")
    for since in (date(2024, 1, 1), date(2025, 1, 1)):     # added after the first run (reported only; marks unchanged)
        sp = [r["span"] for r in rows if r["week"] >= since]
        out.append(f"   weeks from {since}: span {min(sp)}-{max(sp)} days (median {st.median(sp):.0f}), over 400 days on"
                   f" {sum(s > 400 for s in sp)} of {len(sp)}")
    last = rows[-1]
    out.append(f"   the latest ranked week, {last['week']}: {last['zone']}, X {last['x']:.2f}, Y {last['y']:.2f}")
    text = "\n".join(out)
    print(text)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text + "\n")


if __name__ == "__main__":
    main()
