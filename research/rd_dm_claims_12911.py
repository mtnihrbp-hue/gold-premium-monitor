"""Three claims of the register re-verified against the message batch merged on main 555495c (SP-D 129.11), against
the code before it (c468b37). Reads the repository and research's own data files only: no database.

Each production version runs in its own subprocess (`git archive <ref> src` into a temporary folder), so the two never
share a module. The marks, written before the run (2026-12-12):

1. three_day_chances. HOLDS when:
   a. NIGHT's rates are unchanged by the batch (CHANCE_HIGHER, CHANCE_ABOVE_FLOOR, Q_LOW, Q_HIGH equal at both refs)
      and equal the record rounded (recheck_three_day.txt, production's fetch corrected, 2018-: 60.1% higher, 89.5%
      above the floor);
   b. the rates printed by _next are the same at 10:00, 13:00, 17:00 and 21:00, pulled or not;
   c. "The rates are for the 21:00 close." is printed when pulled at an hour other than 21 and at no other time,
      which is what 128.13 found (analyze_hours.txt: the short record cannot separate the hours; the record's rates
      were measured from the 21:00 close).
2. funds_week_rates, BUYERS "near or a little below usual". HOLDS when NOW_WORDS and LAST_WORDS read so for BUYERS,
   SELLERS and CROWDED keep the words 129.6 verified, the zones are still the rates' zones on every ranked week, and
   every BUYERS week has X / Y between 0.75 and 1.15 (at most 15% above typical, at most 25% below). The 129.6 figures
   were known when this band was set: it is a reading of the words, not a test with unknown outcome.
3. deep_discount_rank. HOLDS when:
   a. the deep-discount figure is unchanged: DEEP_DISCOUNT_PERCENTILE, deep_discount_threshold and reference_readings
      have the same source at both refs, and stale_readings (the morning drop the pool uses) returns the same set on
      every stored reading of the rd_pr cache at both refs;
   b. "about half a point": over the readings the new line flags (before 13:00, still the last stored dollar of an
      earlier day: morning_dollar.not_yet_updated's rule) on days the dollar then moved, the signed error of the
      printed discount (|gap| minus |gap re-priced on the day's live dollar|, 128.6's measure) has its 10th and 90th
      percentiles each between 0.3 and 0.8 pp in size.
   Reported, not judged: the flagged readings on days the dollar did not move (error 0); the share of errors over
   0.5 and 1.0 pp; user rows alone; readings from 13:00 still on yesterday's dollar on a day it moved later.

Amended after the first run (output only, marks unchanged): the 21:00 row of 128.13's table, and the days of
the readings from 13:00.

    python research/rd_dm_claims_12911.py [NEW_REF] [OLD_REF]   -> research/data/rd_dm/claims_12911.txt
"""
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
OUT = os.path.join(DATA, "rd_dm", "claims_12911.txt")
OFFSET = timedelta(hours=3, minutes=30)
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def src_of(ref):
    tmp = tempfile.mkdtemp(prefix="rd_claims_src_")
    blob = subprocess.run(["git", "archive", ref, "src"], capture_output=True, cwd=ROOT, check=True).stdout
    tarfile.open(fileobj=io.BytesIO(blob)).extractall(tmp, filter="data")
    return os.path.join(tmp, "src")


def probe(src, code, *args):
    """Run `code` with production's src first on the path; it prints one JSON object."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("DATABASE_URL", None)
    r = subprocess.run([sys.executable, "-c", code, src, *args], capture_output=True, text=True, encoding="utf-8",
                       env=env, cwd=tempfile.gettempdir())
    if r.returncode:
        raise RuntimeError(r.stderr[-2000:])
    return json.loads(r.stdout.strip().splitlines()[-1])


PROBE_NIGHT = r'''
import sys, json
sys.path.insert(0, sys.argv[1])
from datetime import datetime
from analysis import nightly as N
from alerts import telegram_nightly as T
res = {"consts": {k: getattr(N, k) for k in ("CHANCE_HIGHER", "CHANCE_ABOVE_FLOOR", "Q_LOW", "Q_HIGH")},
       "now_words": T.NOW_WORDS, "last_words": T.LAST_WORDS, "renders": {}}
t = N.three_day_line(260_000_000.0, 0.012, None)
for hour in (10, 13, 17, 21, 22):
    for pull in (True, False):
        res["renders"][f"{hour}:{pull}"] = T._next({"three_day": t, "pull": pull, "at": datetime(2026, 12, 12, hour, 5)})
print(json.dumps(res))
'''

PROBE_DEEP = r'''
import sys, json, inspect
sys.path.insert(0, sys.argv[1])
from datetime import datetime
from analysis import bubble_position as B
from analysis import morning_dollar as M
rows = [(datetime.fromisoformat(s["timestamp"]), float(s["usd_irr"])) for s in json.load(open(sys.argv[2], encoding="utf-8"))
        if s.get("usd_irr") is not None]
rows.sort()
print(json.dumps({"pct": B.DEEP_DISCOUNT_PERCENTILE, "thr": inspect.getsource(B.deep_discount_threshold),
                  "ref": inspect.getsource(B.reference_readings),
                  "stale": sorted(t.isoformat() for t in M.stale_readings(rows)), "n": len(rows)}))
'''


def claim1(new, old):
    out("1. three_day_chances")
    a, b = probe(new, PROBE_NIGHT), probe(old, PROBE_NIGHT)
    rec = open(os.path.join(DATA, "rd_dm", "recheck_three_day.txt"), encoding="utf-8").read()
    m = re.search(r"all 2018-\s+\S+\s+[\d.]+/[\d.]+/([\d.]+)%\s+[\d.]+/[\d.]+/([\d.]+)%", rec)
    higher, floor = float(m.group(1)), float(m.group(2))
    ok_a = a["consts"] == b["consts"] and a["consts"]["CHANCE_HIGHER"] == round(higher) \
        and a["consts"]["CHANCE_ABOVE_FLOOR"] == round(floor)
    out(f"   a. constants new {a['consts']}; before the batch {'the same' if a['consts'] == b['consts'] else b['consts']};"
        f" the record {higher}% higher, {floor}% above the floor -> {'ok' if ok_a else 'FAILS'}")
    rate_lines = {k: v[1] for k, v in a["renders"].items()}
    ok_b = len(set(rate_lines.values())) == 2 and all("60% to close higher; 90% to close above" in x for x in rate_lines.values())
    out(f"   b. the rate line at 10/13/17/21/22, pulled or not: {len(set(rate_lines.values()))} wordings (2 expected:"
        f" 'now' when pulled, 'tonight's' when not), each '60% ... 90%' -> {'ok' if ok_b else 'FAILS'}")
    note = {k: "The rates are for the 21:00 close." in v for k, v in a["renders"].items()}
    want = {k: (k.endswith("True") and not k.startswith("21:")) for k in note}
    ok_c = note == want
    out(f"   c. the note printed at: {sorted(k for k, v in note.items() if v)} -> {'ok' if ok_c else 'FAILS'}")
    hours = open(os.path.join(DATA, "rd_dm", "analyze_hours.txt"), encoding="utf-8").read().split("\n\n")[0]
    out("      128.13's record (analyze_hours.txt, first block):")
    for line in hours.splitlines()[1:7]:
        out("      " + line.strip())
    out(f"   -> {'HOLDS' if ok_a and ok_b and ok_c else 'FAILS'}")
    return a, b


def claim2(new, a, b):
    out("\n2. funds_week_rates, BUYERS' words")
    sys.path.insert(0, HERE)
    import rd_dm_funds_sentence as F
    code = r'''
import sys, json
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2])
from datetime import timedelta
from analysis import nightly as N
import rd_dm_funds_sentence as F
flows = F.seed_flows()
rz, weeks = F.research_zones(flows)
rows, mism = [], 0
for w in sorted(rz):
    th = w + timedelta(days=5)
    v = N.funds_view({d: x for d, x in flows.items() if d <= th}, th)
    z = v.get("zone") if v else None
    mism += z != rz[w]
    if z:
        rows.append([z, v["ratio"] / v["typical"]])
print(json.dumps({"rows": rows, "mism": mism, "ranked": sum(1 for w in rz if rz[w])}))
'''
    r = probe(new, code, HERE)
    q = {z: [x for zz, x in r["rows"] if zz == z] for z in ("SELLERS", "BUYERS", "CROWDED")}
    bq = q["BUYERS"]
    words_ok = (a["now_words"]["BUYERS"] == a["last_words"]["BUYERS"] == "near or a little below usual"
                and all(a["now_words"][z] == b["now_words"][z] and a["last_words"][z] == b["last_words"][z]
                        for z in ("SELLERS", "CROWDED")))
    inside = sum(0.75 <= x <= 1.15 for x in bq)
    out(f"   the words: BUYERS now '{a['now_words']['BUYERS']}', last week '{a['last_words']['BUYERS']}'; SELLERS and"
        f" CROWDED unchanged: {all(a['now_words'][z] == b['now_words'][z] for z in ('SELLERS', 'CROWDED'))}")
    out(f"   zones equal to the rates' zones: {r['ranked'] - r['mism']} of {r['ranked']}")
    out(f"   BUYERS X / Y: n {len(bq)}; min {min(bq):.3f}, 10th {F.pct(bq, .1):.3f}, median {np.median(bq):.3f},"
        f" 90th {F.pct(bq, .9):.3f}, max {max(bq):.3f}; inside 0.75-1.15 {inside} of {len(bq)}")
    out(f"   reported: BUYERS weeks 15% or more below typical {sum(x <= 0.85 for x in bq)}; below CROWDED's 90th"
        f" ({F.pct(q['CROWDED'], .9):.3f}) {sum(x < F.pct(q['CROWDED'], .9) for x in bq)}; above typical {sum(x > 1 for x in bq)}")
    ok = words_ok and r["mism"] == 0 and inside == len(bq)
    out(f"   -> {'HOLDS' if ok else 'FAILS'}")


def claim3(new, old):
    out("\n3. deep_discount_rank")
    snaps_path = os.path.join(DATA, "rd_pr", "snapshots.json")
    a, b = probe(new, PROBE_DEEP, snaps_path), probe(old, PROBE_DEEP, snaps_path)
    ok_a = a["pct"] == b["pct"] and a["thr"] == b["thr"] and a["ref"] == b["ref"] and a["stale"] == b["stale"]
    out(f"   a. DEEP_DISCOUNT_PERCENTILE {a['pct']} (before {b['pct']}); deep_discount_threshold same source:"
        f" {a['thr'] == b['thr']}; reference_readings same source: {a['ref'] == b['ref']}; stale_readings on"
        f" {a['n']} stored readings: {len(a['stale'])} new, {len(b['stale'])} before, same set {a['stale'] == b['stale']}"
        f" -> {'ok' if ok_a else 'FAILS'}")

    snaps = json.load(open(snaps_path, encoding="utf-8"))
    plat = json.load(open(os.path.join(DATA, "rd_pr", "platforms.json"), encoding="utf-8"))
    wall = {p["snapshot_id"]: p["price_irr"] for p in plat if p["platform_name"] == "WallGold" and p.get("price_irr")}
    allr = sorted(({"ts": datetime.fromisoformat(s["timestamp"]), "usd": float(s["usd_irr"]), "id": s["id"],
                    "mode": s.get("collection_mode"), "fair": s.get("fair_price")}
                   for s in snaps if s.get("usd_irr") is not None), key=lambda r: r["ts"])
    for r in allr:
        loc = r["ts"] + OFFSET
        r["day"], r["hour"] = loc.date(), loc.hour
    days = {}
    for r in allr:
        days.setdefault(r["day"], []).append(r)
    order = sorted(days)
    flagged, late, late_days = [], 0, set()
    for k, d in enumerate(order):
        prev = [x for x in order[:k] if (d - x).days <= 7]          # not_yet_updated: the last stored dollar, 7 days back
        if not prev:
            continue
        yest = days[prev[-1]][-1]["usd"]
        rs = days[d]
        live = next((r["usd"] for r in rs if 11 <= r["hour"] < 13 and r["usd"] != yest), None)
        if live is None:
            live = next((r["usd"] for r in rs if r["hour"] >= 13), None)
        for i, r in enumerate(rs):
            if r["hour"] < 13 and r["usd"] == yest and r["id"] in wall and r["fair"]:
                g = (wall[r["id"]] / float(r["fair"]) - 1) * 100
                moved = live is not None and live != yest
                g2 = (g / 100 + 1) / (live / r["usd"]) * 100 - 100 if moved else g
                flagged.append({"moved": moved, "e": abs(g) - abs(g2), "mode": r["mode"]})
            if r["hour"] >= 13 and r["usd"] == yest and any(x["usd"] != yest for x in rs[i + 1:]):
                late += 1
                late_days.add(d)
    mv = np.array([f["e"] for f in flagged if f["moved"]])
    p10, p90 = np.percentile(mv, 10), np.percentile(mv, 90)
    ok_b = 0.3 <= abs(p10) <= 0.8 and 0.3 <= abs(p90) <= 0.8
    out(f"   b. readings the line flags: {len(flagged)}; on days the dollar then moved {len(mv)}, on days it did not"
        f" {len(flagged) - len(mv)} (error 0)")
    out(f"      moved days: signed error 10th / 90th {p10:+.2f} / {p90:+.2f} pp, median {np.median(mv):+.2f};"
        f" |error| median {np.median(np.abs(mv)):.2f}, over 0.25 {np.mean(np.abs(mv) > 0.25):.0%}, over 0.5"
        f" {np.mean(np.abs(mv) > 0.5):.0%}, over 1.0 {np.mean(np.abs(mv) > 1.0):.0%} -> {'ok' if ok_b else 'FAILS'}")
    al = np.array([f["e"] for f in flagged])
    us = np.array([f["e"] for f in flagged if f["mode"] == "user" and f["moved"]])
    out(f"      reported: every flagged reading, |error| median {np.median(np.abs(al)):.2f}, over 0.5"
        f" {np.mean(np.abs(al) > 0.5):.0%}; user rows on moved days n {len(us)}"
        + (f", 10th / 90th {np.percentile(us, 10):+.2f} / {np.percentile(us, 90):+.2f}" if len(us) else ""))
    out(f"      reported: readings from 13:00 still on yesterday's dollar on a day it moved later: {late}, on"
        f" {len(late_days)} days")
    out(f"   -> {'HOLDS' if ok_a and ok_b else 'FAILS'}")


def main():
    new_ref = sys.argv[1] if len(sys.argv) > 1 else "555495c"
    old_ref = sys.argv[2] if len(sys.argv) > 2 else "c468b37"
    new, old = src_of(new_ref), src_of(old_ref)
    out(f"production's code: {new_ref} against {old_ref}; no database\n")
    a, b = claim1(new, old)
    claim2(new, a, b)
    claim3(new, old)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
