"""WATCH's luck (RD_DATA_MAP 9.4): is the weaker month after a break under the 50-day line distinguishable from random
days of the same era? Committed as a script on 2026-12-12 for the claims register; the figures were first computed on
2026-12-11 by the same code, run inline and not committed.

On PROD (rd_dm_direction_lines.series), breaks as rd_dm_direction_lines.breaks: 18K's next 20 trading days' change
after each break; luck = the share of 5,000 draws of as many random days of the era (from 2014) whose median is as weak
or weaker than the breaks' median. Seed 1, as the first run.

    python research/rd_dm_watch_luck.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_dm_direction_lines as M    # noqa: E402


def era(d):
    return "2014-2023" if d.year <= 2023 else "2024-2026"


def main():
    ds, g, u = M.series("PROD")
    n = len(g)
    fwd = np.full(n, np.nan)
    fwd[:-20] = (g[20:] / g[:-20] - 1) * 100
    gi = {d: i for i, d in enumerate(ds)}
    ud = sorted(u)
    ux = np.array([u[k] for k in ud])
    ub = [ud[i] for i in M.breaks(ux)]
    rng = np.random.default_rng(1)
    for name, idx in (("18K", M.breaks(g)), ("dollar", [next((gi[x] for x in ds if x >= b), None) for b in ub])):
        for e in ("2014-2023", "2024-2026"):
            ks = [k for k in idx if k is not None and ds[k].year >= 2014 and era(ds[k]) == e and np.isfinite(fwd[k])]
            al = np.array([fwd[i] for i in range(n) if ds[i].year >= 2014 and era(ds[i]) == e and np.isfinite(fwd[i])])
            m = np.median(fwd[ks])
            dr = np.median(rng.choice(al, (5000, len(ks))), axis=1)
            print(name, e, len(ks), round(m, 2), "luck (random days as weak or weaker):", round(np.mean(dr <= m) * 100, 1), "%")


if __name__ == "__main__":
    main()
