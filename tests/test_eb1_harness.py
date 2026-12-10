"""Eb-1: the one harness reproduces SP_D_HANDOFF.md 66.2 exactly.

The inputs are pinned in tests/fixtures/eb1_inputs.csv: tgju's 18K closes (research/data is not in git) and the
fixed-income level carried to each of those days, as they stood for the study. A later rebuild of the seed
therefore does not move the table.

    python tests/test_eb1_harness.py
"""

import csv
import os
import sys
import unittest
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "research"))
import rd_benchmarks as h  # noqa: E402

TERMS = dict(lag=h.LAG, transit_days=h.TRANSIT_DAYS, cost=h.COST)

# 66.2 as written: wealth, yearly rate, worst drop, worst 250 days, days in gold; for P1, P2, P3.
TABLE = {
    "B1": (("5.08", "40.3%", "-45.2%", "-26.2%", "100%"),
           ("5.28", "51.6%", "-37.2%", "-21.8%", "100%"),
           ("10.10", "131.9%", "-24.9%", "+64.5%", "100%")),
    "B2": (("2.70", "23.0%", "-0.1%", "+17.0%", "0%"),
           ("2.47", "25.4%", "-5.8%", "+10.5%", "0%"),
           ("2.28", "35.0%", "-0.0%", "+27.0%", "0%")),
    "B3": (("4.32", "35.6%", "-33.9%", "-13.9%", "70%"),
           ("4.35", "44.4%", "-25.0%", "-10.6%", "70%"),
           ("6.72", "100.0%", "-17.0%", "+53.2%", "70%")),
    "B4": (("5.55", "42.9%", "-34.0%", "-9.8%", "65%"),
           ("4.78", "47.9%", "-28.3%", "-21.8%", "64%"),
           ("8.74", "120.1%", "-27.9%", "+37.5%", "77%")),
    "B5": (("5.44", "42.4%", "-34.1%", "-15.7%", "78%"),
           ("5.07", "50.1%", "-31.0%", "-21.0%", "79%"),
           ("9.20", "124.2%", "-23.3%", "+49.6%", "86%")),
}
# 66.2 gives B5's moves and B4's changes of posture; B3's are the script's own.
MOVES = {"B1": (0, 0, 0), "B2": (0, 0, 0), "B3": (57, 48, 33), "B4": (45, 46, 20), "B5": (409, 392, 179)}


def pinned_inputs():
    gold, level = [], {}
    with open(os.path.join(HERE, "fixtures", "eb1_inputs.csv"), encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            day = date.fromisoformat(row["date"])
            gold.append((day, float(row["close_18k"])))
            if row["fixed_income"]:
                level[day] = float(row["fixed_income"])
    return gold, level


class TheTableOf662(unittest.TestCase):
    def test_every_cell(self):
        gold, level = pinned_inputs()
        for rule, periods in TABLE.items():
            for (name, start, end), expected, moves_expected in zip(h.PERIODS, periods, MOVES[rule]):
                with self.subTest(rule=rule, period=name):
                    wealth, moves, share, s, e = h.simulate(rule, gold, level, start, end, **TERMS)
                    x, rate, drop, worst_year = h.stats(wealth, s, e)
                    got = (f"{x:.2f}", f"{rate:.1%}", f"{drop:.1%}", f"{worst_year:+.1%}", f"{share:.0%}")
                    self.assertEqual(got, expected)
                    self.assertEqual(moves, moves_expected)

    def test_the_mix_eb5_is_measured_against(self):
        # 115.1: 70% gold ends at 128 from 1, 2015-2026, with a worst drop inside the owner's 35%.
        gold, level = pinned_inputs()
        wealth, _, _, s, e = h.simulate("B3", gold, level, date(2015, 3, 15), date(2026, 10, 1), **TERMS)
        x, _, drop, _ = h.stats(wealth, s, e)
        self.assertEqual((f"{x:.0f}", f"{drop:.1%}"), ("128", "-33.9%"))


class TheDelayAndCostsAreStated(unittest.TestCase):
    """A flat market, then 18K goes 100 -> 110 (the trend rule turns to gold) -> 120, fixed income flat."""

    def setUp(self):
        prices = [100.0] * 60 + [110.0] + [120.0] * 5
        self.gold = [(date(2020, 1, 1) + timedelta(days=n), p) for n, p in enumerate(prices)]
        self.level = {d: 1.0 for d, _ in self.gold}

    def final(self, **terms):
        wealth, moves, _, _, _ = h.simulate("B4", self.gold, self.level, date(2020, 1, 1), date(2020, 12, 31),
                                            **terms)
        self.assertEqual(moves, 1)
        return wealth[-1]

    def test_none_of_the_three_has_a_default(self):
        for left_out in TERMS:
            with self.subTest(left_out=left_out), self.assertRaises(TypeError):
                h.simulate("B1", self.gold, self.level, date(2020, 1, 1), date(2020, 12, 31),
                           **{k: v for k, v in TERMS.items() if k != left_out})

    def test_each_one_counts(self):
        # Bought at the signal's own close, with nothing lost on the way: the whole of 110 -> 120.
        self.assertAlmostEqual(self.final(lag=0, transit_days=0, cost=0.0), 120 / 110)
        # A day later the price is already 120.
        self.assertAlmostEqual(self.final(lag=1, transit_days=0, cost=0.0), 1.0)
        # So is it for money that arrives a day later.
        self.assertAlmostEqual(self.final(lag=0, transit_days=1, cost=0.0), 1.0)
        self.assertAlmostEqual(self.final(lag=0, transit_days=0, cost=0.01), 0.99 * 120 / 110)


if __name__ == "__main__":
    unittest.main()
