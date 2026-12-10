"""The raw record's size: bytes per session by year and kind, measured on the sessions saved so far (raw and on disk,
gzip), and the total that implies over every session TSETMC lists (labelled a projection from the sample).

    python research/rd_of_raw_sizes.py
"""
import glob
import json
import os
import statistics as st
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_fetch_raw as fr  # noqa: E402


def main():
    grand = defaultdict(float)
    for ins, name in fr.FUNDS.items():
        d = os.path.join(fr.RAW, ins)
        meas = defaultdict(list)                         # (year, kind) -> [(raw bytes, gz bytes, rows)]
        for p in glob.glob(os.path.join(d, "answers_*.jsonl")):
            for line in open(p, encoding="utf-8"):
                a = json.loads(line)
                if a["answer"] == "ok" and os.path.exists(os.path.join(d, f"{a['day']}_{a['kind']}.json.gz")):
                    meas[(a["day"] // 10000, a["kind"])].append((a["bytes"], a["gz"], a["rows"]))
        days = fr.session_days(ins) or []
        per_year = defaultdict(int)
        for x in days:
            per_year[x // 10000] += 1
        print(f"\n{name}: {len(days)} sessions listed by TSETMC")
        print(f"   {'year':4} {'sessions':>8} | {'kind':6} {'sampled':>7} {'raw MB/session':>15} {'gz MB/session':>14} "
              f"{'rows/session':>12} | {'projected raw GB':>16} {'projected gz GB':>15}")
        tot = defaultdict(float)
        for y in sorted(per_year):
            for kind in fr.KINDS:
                m = meas.get((y, kind), [])
                if m:
                    r_, g_, n_ = (st.mean(v[i] for v in m) for i in range(3))
                    pr, pg = r_ * per_year[y] / 1e9, g_ * per_year[y] / 1e9
                    tot[(kind, "raw")] += pr
                    tot[(kind, "gz")] += pg
                    print(f"   {y:4} {per_year[y]:8} | {kind:6} {len(m):7} {r_ / 1e6:15.2f} {g_ / 1e6:14.2f} {n_:12.0f} | "
                          f"{pr:16.2f} {pg:15.2f}")
                else:
                    print(f"   {y:4} {per_year[y]:8} | {kind:6} {0:7}    (no sample for this year: not projected)")
        for kind in fr.KINDS:
            print(f"   {name} {kind}: projected from the sample {tot[(kind, 'raw')]:.1f} GB to download, "
                  f"{tot[(kind, 'gz')]:.1f} GB on disk")
            grand[(kind, "raw")] += tot[(kind, "raw")]
            grand[(kind, "gz")] += tot[(kind, "gz")]
    print("\nBOTH FUNDS, projected from the sample: " + "; ".join(
        f"{k} {grand[(k, 'raw')]:.1f} GB to download, {grand[(k, 'gz')]:.1f} GB on disk" for k in fr.KINDS)
          + f"; in all {sum(v for (k, t), v in grand.items() if t == 'raw'):.1f} GB to download, "
          f"{sum(v for (k, t), v in grand.items() if t == 'gz'):.1f} GB on disk")


if __name__ == "__main__":
    main()
