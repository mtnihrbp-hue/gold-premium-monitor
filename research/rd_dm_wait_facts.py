"""Direction's waiting facts (BUY NOW OR WAIT), production's own code on production's candles and on the corrected
copy: RD_DATA_MAP 2.4's table, committed as a script (2026-12-12) so the claims register can cite it. The numbers
were first computed on 2026-12-11 by the same calls, run inline and not committed.

Production's code is read from git (`git archive <ref> src config`, default origin/main) into a temporary folder and
imported from there; nothing in it is run but analysis.direction.build_panel. Inputs:
- data/rd_dm/tgju_prod_raw.json: production's fetch of tgju (geram18, price_dollar_rl, ons), labels as tgju gives them;
- data/rd_dm/tgju_prod_corrected.json: the same on true dates, fillers out (rd_dm_tgju_dates.corrected).
World gold is the corrected copy's in both runs, as on 2026-12-11.

    python research/rd_dm_wait_facts.py [REF]
"""
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "rd_dm")


def production_src(ref):
    tmp = tempfile.mkdtemp(prefix="rd_wait_src_")
    blob = subprocess.run(["git", "archive", ref, "src", "config"], capture_output=True, cwd=os.path.dirname(HERE), check=True).stdout
    tarfile.open(fileobj=io.BytesIO(blob)).extractall(tmp)
    sha = subprocess.run(["git", "rev-parse", "--short", ref], capture_output=True, text=True, cwd=HERE,
                         check=True).stdout.strip()
    return os.path.join(tmp, "src"), sha


def ser(rows, until):
    rows = [r for r in rows if r.get("close") and r["date"] <= until]
    return ([date.fromisoformat(r["date"]) for r in rows], [float(r.get("high") or r["close"]) for r in rows],
            [float(r.get("low") or r["close"]) for r in rows], [float(r["close"]) for r in rows])


def main():
    ref = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    src, sha = production_src(ref)
    sys.path.insert(0, src)
    from analysis import direction as D    # noqa: E402
    raw = json.load(open(os.path.join(DATA, "tgju_prod_raw.json"), encoding="utf-8"))
    cor = json.load(open(os.path.join(DATA, "tgju_prod_corrected.json"), encoding="utf-8"))
    print(f"production's code: {ref} ({sha})")
    for until in ("2026-10-16", "2026-11-15", "2026-12-10"):
        for name, src_rows in (("production's candles", raw), ("corrected", cor)):
            p = D.build_panel(ser(src_rows["geram18"], until), ser(src_rows["price_dollar_rl"], until),
                              xau=ser(cor["ons"], until), now=datetime(*map(int, until.split("-")), 18))
            cv = p.convert or {}
            print(until, name, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in cv.items() if k in
                  ("similar_days", "dip_came_pct", "wait_cost_pct", "years", "years_costlier", "first_year")})


if __name__ == "__main__":
    main()
