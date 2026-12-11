"""Track E, the size of the direction pass mark (RD_PREDICTION.md 8.6): how often E-12's rule passes an input with no
skill, on the windows on hand, with rd_te_power.py's harness unchanged (the walk-forward logistic on the input's rank,
the periods, the luck test by whole-day shifts).

Nulls, no candidate input used:
- (a) noise: AR(1) noise with the target's persistence (rd_te_power.RHO), planted skill 0; 200 simulations.
- (b) the hour: the origin's Tehran hour (plus a tie-breaking jitter) as the input. It knows nothing but the time of
      day, which the base M0 (the training share) does not; it measures how far the rule rewards seasonality.
-> research/data/rd_te/size.txt
    python research/rd_te_size.py [nsim]
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_te_power as P  # noqa: E402

LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def main():
    nsim = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    rng = np.random.default_rng(23)
    res = {}
    for maker in (P.t1, P.t2):
        label, wins, y, periods, start = maker()
        rho = P.RHO[label[:2]]
        pw, pw_skill, med = P.power_on_hand(label, wins, y, periods, start, 0.0, nsim, rng, rho)
        res[label[:2]] = pw
        out(f"{label}\n   (a) noise, no skill, {nsim} simulations: passes the rule {pw:.1%} (the skill bar alone {pw_skill:.1%});"
            f" median skill P1/P2/P3/pooled " + " / ".join(f"{v * 100:+.1f}%" for v in med))
        days = np.array([w["day"] for w in wins])
        hour = np.array([w["t"].hour + w["t"].minute / 60 for w in wins], float) + rng.normal(0, 1e-6, len(wins))
        stop = periods[-1][2]
        p, b = P.walk(wins, hour, y, start, stop)
        cells = [P.skill(p, b, y, (days >= a) & (days < e)) for _, a, e in periods]
        pooled = P.skill(p, b, y, (days >= start) & (days < stop))
        daylist = sorted({w["day"] for w in wins})
        null = []
        for k in range(1, len(daylist)):
            ps, bs = P.walk(wins, P.shifted(wins, hour, k, daylist), y, start, stop)
            null.append(P.skill(ps, bs, y, (days >= start) & (days < stop)) or -1)
        luck = np.mean(np.array(null) >= pooled)
        ok2 = sum(1 for c in cells if c is not None and c >= 0.02) >= 2
        out(f"   (b) the hour as input: P1/P2/P3 " + " / ".join(f"{c * 100:+.1f}%" if c is not None else "-" for c in cells)
            + f", pooled {pooled * 100:+.1f}%; luck {luck:.0%} over {len(null)} whole-day shifts; passes: {ok2 and luck < 0.05}")
    a, b = res["T1"], res["T2"]
    out(f"\nPer-input size: T1 {a:.1%}, T2 {b:.1%}. With 7 independent no-skill inputs per target:"
        f" at least one false pass on T1 {1 - (1 - a) ** 7:.0%}, on T2 {1 - (1 - b) ** 7:.0%}, on either"
        f" {1 - ((1 - a) * (1 - b)) ** 7:.0%}; the replication rule (both T1 and T2): per input {a * b:.2%},"
        f" at least one of 7 {1 - (1 - a * b) ** 7:.1%}")
    with open(os.path.join(HERE, "data", "rd_te", "size.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
