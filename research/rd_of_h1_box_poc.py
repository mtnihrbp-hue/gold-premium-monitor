"""H1, the POC of the box (RD_ORDERFLOW.md section 3, registered in 466052d before this run).

After 18K breaks out of a box (production's caluclator/patterns rules, unchanged), does it return to, or hold at, the
box's time-at-price POC more often than at another break's POC depth applied to this box (depths permuted, 2,000
times), and than at uniform levels inside the box?

    python research/rd_of_h1_box_poc.py
"""
import math
import os
import sys
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import rd_of_common as cm  # noqa: E402
from caluclator import patterns  # noqa: E402

BIN = math.log(1.0025)
WINDOW, HOLD_ROWS, HOLD_TOL = 20, 5, 0.01
PERMS, UNIFORM = 2000, 200
SPLIT = date(2021, 1, 1)
rng = np.random.default_rng(11)

d, o, h, lo, c = cm.g18()
n = len(c)
start = next(i for i, x in enumerate(d) if x >= date(2014, 1, 1))


def breaks():
    """[(k, side, s, e, box_lo, box_hi)] as patterns.range_breaks finds them."""
    rngs = patterns.ranges(c)
    out = []
    for (s, e, blo, bhi, into) in rngs:
        k = e + 1
        if k >= n or s < start:
            continue
        if c[k] >= bhi * (1 + patterns.BREAK):
            out.append((k, "up", s, e, blo, bhi))
        elif c[k] <= blo * (1 - patterns.BREAK):
            out.append((k, "down", s, e, blo, bhi))
    return out


def poc(s, e, blo, bhi, closes_only=False):
    a, b = math.log(blo), math.log(bhi)
    nb = max(1, int(math.ceil((b - a) / BIN)))
    mass = np.zeros(nb)
    for j in range(s, e + 1):
        if closes_only or h[j] <= lo[j]:
            x = min(max(math.log(c[j]), a), b)
            mass[min(nb - 1, int((x - a) / BIN))] += 1
            continue
        x0, x1 = max(math.log(lo[j]), a), min(math.log(h[j]), b)
        if x1 <= x0:
            x = min(max(math.log(c[j]), a), b)
            mass[min(nb - 1, int((x - a) / BIN))] += 1
            continue
        for k in range(nb):
            lo_k, hi_k = a + k * BIN, a + (k + 1) * BIN
            ov = min(hi_k, x1) - max(lo_k, x0)
            if ov > 0:
                mass[k] += ov / (x1 - x0)
    top = np.flatnonzero(mass >= mass.max() - 1e-12)
    mid = (nb - 1) / 2
    k = int(top[np.argmin(np.abs(top - mid))])
    return math.exp(min(a + (k + 0.5) * BIN, b))


def depth(side, level, blo, bhi):
    a, b, x = math.log(blo), math.log(bhi), math.log(level)
    return (b - x) / (b - a) if side == "up" else (x - a) / (b - a)


def level_at(side, f, blo, bhi):
    a, b = math.log(blo), math.log(bhi)
    return math.exp(b - f * (b - a)) if side == "up" else math.exp(a + f * (b - a))


def outcome(k, side, level):
    """(returned, held or None) within WINDOW rows after the break."""
    rows = range(k + 1, k + 1 + WINDOW)
    touch = next((t for t in rows if (lo[t] <= level if side == "up" else h[t] >= level)), None)
    if touch is None:
        return 0, None
    after = c[touch:touch + HOLD_ROWS]
    held = (after >= level * (1 - HOLD_TOL)).all() if side == "up" else (after <= level * (1 + HOLD_TOL)).all()
    return 1, int(held)


def rates(res):
    ret = np.mean([r for r, _ in res])
    held = [x for r, x in res if r and x is not None]
    return ret, (np.mean(held) if held else np.nan), len(held)


def run(B, label, closes_only=False):
    B = [b for b in B if b[0] + WINDOW + HOLD_ROWS < n]
    pocs = [poc(s, e, blo, bhi, closes_only) for (k, side, s, e, blo, bhi) in B]
    f = np.array([depth(b[1], p, b[4], b[5]) for b, p in zip(B, pocs)])
    real = [outcome(b[0], b[1], p) for b, p in zip(B, pocs)]
    R, Hd, nh = rates(real)
    # every break at every same-direction POC depth: M[i][j] = outcome of break i at depth f[j]
    M = [[outcome(b[0], b[1], level_at(b[1], f[j], b[4], b[5])) if B[j][1] == b[1] else None for j in range(len(B))]
         for b in B]
    groups = {s: [i for i, b in enumerate(B) if b[1] == s] for s in ("up", "down")}

    def permuted(idx_sets):
        rr, hh = [], []
        for _ in range(PERMS):
            res = []
            for idx in idx_sets:
                perm = rng.permutation(idx)
                res += [M[i][j] for i, j in zip(idx, perm)]
            r_, h_, _ = rates(res)
            rr.append(r_)
            hh.append(h_)
        return np.array(rr), np.array(hh)

    pr, ph = permuted(list(groups.values()))
    uni = []
    for b in B:
        res = [outcome(b[0], b[1], level_at(b[1], u, b[4], b[5])) for u in rng.uniform(0, 1, UNIFORM)]
        uni.append(rates(res)[:2])
    ur, uh = np.nanmean([u[0] for u in uni]), np.nanmean([u[1] for u in uni])
    cm.out(f"\n{label}: {len(B)} breaks ({len(groups['up'])} up, {len(groups['down'])} down), "
           f"{B[0] and d[B[0][0]]} to {d[B[-1][0]]}; POC depth from the broken edge: median {np.median(f):.2f}, "
           f"quartiles {np.quantile(f, 0.25):.2f}-{np.quantile(f, 0.75):.2f}")
    cm.out(f"   return within {WINDOW} rows: POC {R:.0%}   permuted depths {pr.mean():.0%} (luck {np.mean(pr >= R):.1%})"
           f"   uniform in the box {ur:.0%}")
    cm.out(f"   hold {HOLD_ROWS} rows, of {nh} returns: POC {Hd:.0%}   permuted {np.nanmean(ph):.0%} "
           f"(luck {np.nanmean(ph >= Hd):.1%})   uniform {uh:.0%}")
    halves = {}
    for name, sel in (("before 2021", [i for i, b in enumerate(B) if d[b[0]] < SPLIT]),
                      ("from 2021", [i for i, b in enumerate(B) if d[b[0]] >= SPLIT])):
        r_, h_, nh_ = rates([real[i] for i in sel])
        gs = [[i for i in sel if B[i][1] == s] for s in ("up", "down")]
        pr_, ph_ = permuted([g for g in gs if g])
        halves[name] = (r_ - pr_.mean(), h_ - np.nanmean(ph_))
        cm.out(f"   {name}: {len(sel)} breaks; return {r_:.0%} vs permuted {pr_.mean():.0%}; hold {h_:.0%} of {nh_} vs "
               f"{np.nanmean(ph_):.0%}")
    verdicts = []
    for key, obs, null, idx in (("return", R, pr, 0), ("hold", Hd, ph, 1)):
        edge = obs - np.nanmean(null)
        luck = np.nanmean(null >= obs)
        both = all(v[idx] >= 0.05 for v in halves.values())
        ok = edge >= 0.10 and luck <= 0.025 and both
        verdicts.append(f"{key}: edge {edge * 100:+.0f} pts, luck {luck:.1%}, halves "
                        f"{', '.join(f'{v[idx] * 100:+.0f}' for v in halves.values())} -> {'SEPARATES' if ok else 'describes only'}")
    cm.out("   " + " | ".join(verdicts))
    return B, pocs


def main():
    B = breaks()
    cm.out(f"18K (tgju) {d[start]} to {d[-1]}; boxes broken: {len(B)}")
    run(B, "PRIMARY, time at price over each day's low..high")
    run(B, "VARIANT (reported), closes only", closes_only=True)
    last = patterns.ranges(c)[-1]
    if last[1] == n - 1:
        p = poc(last[0], last[1], last[2], last[3])
        cm.out(f"\nthe box running at the data's end: {d[last[0]]} to {d[last[1]]}, {last[2] / 1e7:.2f}-{last[3] / 1e7:.2f}M, "
               f"POC {p / 1e7:.2f}M")


if __name__ == "__main__":
    main()
