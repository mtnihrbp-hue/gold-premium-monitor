"""Forward test v3, the size of each mark (the main session, 2026-12-11): how often a forecast with no skill passes
V3-R3 and V3-E1 on the same forward windows as rd_v3_power.py, and the smallest stricter mark whose size is at most
5-10%, with its power.

The windows: a forward test started at each month's start from 2018-01, judged L = 6, 12, 18 or 24 months later,
on the days whose outcome has closed by then (R3 41 trading days, E-1 21), from the aligned out-of-sample forecasts
(research/data/rd_dm/e8_prod/, RD_DATA_MAP.md 2.2-2.3).

The forecasts with no skill. Each keeps its forecast's distribution and persistence and loses only its timing:
- R3:  (a) R3 circularly shifted against its outcomes; (b) M0 + (R3 - M0) shifted, clipped to [0, 1].
- E-1: (a) X circularly shifted against the realised volatility; (b) H + (X - H) shifted: X's departure from H with no
       information in it. H alone and M0 alone score exactly 0 and never pass; they are not repeated.
  Shifts: every 25th position from 100 to n - 100 over the scored days (about 80 shifts), the same for every window.
  The size is the share of (shift, window) pairs that pass.

The marks:
- bar only:   the skill (R3: Brier against M0; E-1: X's squared error against H's) >= the bar;
- bar + luck: the same, and luck <= 5% within the window: the share of the window's own circular shifts of the
              forecast against its outcomes (all shifts more than the outcome's lag from zero) that score at least
              as well. The window's own data decides, as L1's and E-12's rules do. A window with fewer than 19 such
              shifts cannot reach 5% and does not pass.
The power is the share of the real forecast's windows that pass.

-> research/data/rd_dm/v3_size.txt
    python research/rd_v3_size.py
"""
import json
import os
import sys
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_fall_risk as e5  # noqa: E402

DM = os.path.join(HERE, "data", "rd_dm", "e8_prod")
sys.stdout.reconfigure(encoding="utf-8")
LINES = []
LS = (6, 12, 18, 24, 30, 36)
LUCK = 0.05


def out(s=""):
    print(s)
    LINES.append(s)


def add_months(d, k):
    m = d.month - 1 + k
    return date(d.year + m // 12, m % 12 + 1, 1)


def circ_sq(f, y):
    """Mean of (f shifted by k - y)^2 for every circular shift k: mean f^2 + mean y^2 - 2 * xcorr(k)."""
    n = len(f)
    xc = np.real(np.fft.ifft(np.fft.fft(f) * np.conj(np.fft.fft(y)))) / n     # xc[k] = mean_i f[(i+k)%n] y[i]
    return np.mean(f ** 2) + np.mean(y ** 2) - 2 * xc


def main():
    rows = json.load(open(os.path.join(DM, "panel.json"), encoding="utf-8"))["rows"]
    dates = [date.fromisoformat(r["date"]) for r in rows]
    y = e5.target(rows)
    fr = json.load(open(os.path.join(DM, "fall_risk.json"), encoding="utf-8"))
    calm = json.load(open(os.path.join(DM, "calm_forecasts_b.json"), encoding="utf-8"))

    # R3: (index, forecast, M0, outcome); E-1: (index, X, H, actual)
    R = [(i, fr[r["date"]]["R3"], fr[r["date"]]["M0"], y[i]) for i, r in enumerate(rows)
         if r["date"] in fr and fr[r["date"]].get("R3") is not None and fr[r["date"]].get("M0") is not None
         and y[i] is not None]
    E = [(i, c["X"], c["H"], c["actual"]) for i, r in enumerate(rows) if (c := calm.get(r["date"]))
         and all(c.get(k) is not None for k in ("X", "H", "actual")) and dates[i] >= date(2018, 1, 1)]
    end = dates[-1]
    out(f"R3: {len(R)} days, {dates[R[0][0]]} to {dates[R[-1][0]]}.  E-1: {len(E)} days, {dates[E[0][0]]} to {dates[E[-1][0]]}.")

    def make(series, lag, name):
        idx = np.array([s[0] for s in series])
        f = np.array([s[1] for s in series], float)
        ref = np.array([s[2] for s in series], float)
        obs = np.array([s[3] for s in series], float)
        n = len(idx)
        shifts = list(range(100, n - 100, 25))
        if name == "R3":
            nulls = {"(a) R3 shifted": [np.roll(f, k) for k in shifts],
                     "(b) M0 + (R3-M0) shifted": [np.clip(ref + np.roll(f - ref, k), 0, 1) for k in shifts]}
        else:
            nulls = {"(a) X shifted": [np.roll(f, k) for k in shifts],
                     "(b) H + (X-H) shifted": [ref + np.roll(f - ref, k) for k in shifts]}
        windows = {}
        for L in LS:
            ws = []
            s = date(2018, 1, 1)
            while add_months(s, L) <= end:
                T = add_months(s, L)
                last = max(k for k, d in enumerate(dates) if d < T)
                sel = np.where((np.array([dates[i] >= s for i in idx])) & (idx + lag <= last))[0]
                if len(sel) >= 20:
                    ws.append(sel)
                s = add_months(s, 1)
            windows[L] = ws
        return f, ref, obs, nulls, windows, lag, len(shifts)

    def score(fc, ref, obs, sel, lag):
        """(skill, luck) of forecast fc against ref on the window sel."""
        fw, rw, ow = fc[sel], ref[sel], obs[sel]
        mr = np.mean((rw - ow) ** 2)
        if mr <= 0:
            return -np.inf, 1.0
        skill = 1 - np.mean((fw - ow) ** 2) / mr
        cs = 1 - circ_sq(fw, ow) / mr
        m = len(sel)
        far = [k for k in range(m) if lag < k < m - lag]
        if len(far) < 19:                          # luck cannot reach 5%: the window cannot pass bar + luck
            return skill, 1.0
        luck = (1 + np.sum(cs[far] >= skill)) / (1 + len(far))
        return skill, luck

    bars = {"R3": [0.02, 0.05] + [b / 100 for b in range(6, 31)],
            "E-1": [0.05] + [b / 100 for b in range(6, 41)]}
    for name, series, lag, registered in (("R3", R, 41, (0.05, 0.02)), ("E-1", E, 21, (0.05,))):
        f, ref, obs, nulls, windows, lag, nshift = make(series, lag, name)
        out(f"\n==== {name} (lag {lag}; {nshift} shifts per null)")
        real = {L: [score(f, ref, obs, sel, lag) for sel in windows[L]] for L in LS}
        nul = {nn: {L: [score(fc, ref, obs, sel, lag) for fc in fcs for sel in windows[L]] for L in LS}
               for nn, fcs in nulls.items()}

        def rate(res, bar, luck):
            return np.mean([(s >= bar) and (not luck or lk <= LUCK) for s, lk in res])

        for luck in (False, True):
            tag = "bar + luck <= 5%" if luck else "bar only"
            out(f"\n  {tag}: windows {', '.join(f'{L}m {len(windows[L])}' for L in LS)}")
            for bar in registered:
                out(f"   bar +{bar:.0%}:  power " + " / ".join(f"{rate(real[L], bar, luck):.0%}" for L in LS)
                    + "  |  size " + " ; ".join(f"{nn} " + " / ".join(f"{rate(nul[nn][L], bar, luck):.0%}" for L in LS)
                                                for nn in nul))
            for cap in (0.10, 0.05):
                cells = []
                for L in LS:
                    b = next((b for b in bars[name] if max(rate(nul[nn][L], b, luck) for nn in nul) <= cap), None)
                    cells.append(f"{L}m " + (f"+{b:.0%} (size {max(rate(nul[nn][L], b, luck) for nn in nul):.0%},"
                                             f" power {rate(real[L], b, luck):.0%})" if b is not None else "none"))
                out(f"   smallest bar with size <= {cap:.0%} under both nulls: " + "; ".join(cells))
        out("   the real skill, median and 10th-90th percentile of the windows: "
            + "; ".join(f"{L}m {np.median([s for s, _ in real[L]]):+.1%} ({np.percentile([s for s, _ in real[L]], 10):+.1%}"
                        f" to {np.percentile([s for s, _ in real[L]], 90):+.1%})" for L in LS))
    with open(os.path.join(HERE, "data", "rd_dm", "v3_size.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
