"""The forward test's version 3 (RD_DATA_MAP.md 2.3, frozen 2026-12-11): the inputs on true dates from production's fetch,
the line it writes, E-8's line as a record, version 2's closing line. No network; the model fits are stood in for where
a test is about the line, not the model (the full run on the ledger branch's own inputs is in the hand-over).

    python tests/test_forward_v3.py
"""

import inspect
import json
import math
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "research"))

import engine_today as et  # noqa: E402
import forward_inputs as fi  # noqa: E402
import tgju_dates as td  # noqa: E402


def candle(day, close=100.0, low=None, high=None):
    return {"date": day, "open": close, "high": high if high is not None else close + 1,
            "low": low if low is not None else close - 1, "close": close}


class TheTrueDates(unittest.TestCase):
    def test_the_iranian_rows_move_a_day_up_to_the_switch_and_not_after(self):
        rows = [candle("2025-08-05", 1), candle("2025-08-06", 2), candle("2025-08-09", 3)]
        out = {r["date_tgju"]: r["date"] for r in td.corrected("geram18", rows)}
        self.assertEqual(out, {"2025-08-05": "2025-08-06", "2025-08-06": "2025-08-07", "2025-08-09": "2025-08-09"})

    def test_world_gold_is_not_moved_and_tether_drops_its_repeated_row(self):
        ons = td.corrected("ons", [candle("2025-08-05", 1)])
        self.assertEqual((ons[0]["date"], ons[0]["date_tgju"]), ("2025-08-05", "2025-08-05"))
        tether = td.corrected("crypto-tether-irr", [candle("2025-08-07", 1), candle("2025-08-08", 2), candle("2025-08-09", 3)])
        self.assertEqual([(r["date"], r["close"]) for r in tether], [("2025-08-08", 1), ("2025-08-09", 3)])

    def test_a_filler_thursday_before_the_cut_is_dropped_and_a_real_one_kept(self):
        filler = candle("2023-10-19", 5, low=5, high=5)                  # a Thursday, high == low == close
        real = candle("2023-10-19", 5, low=4, high=6)
        self.assertEqual(td.corrected("geram18", [filler]), [])
        self.assertEqual(len(td.corrected("geram18", [real])), 1)

    def test_two_rows_on_one_true_day_are_refused(self):
        with self.assertRaises(AssertionError):
            td.corrected("geram18", [candle("2025-08-06", 1), candle("2025-08-07", 2)])


class TheProductionFetch(unittest.TestCase):
    def test_every_page_is_read_until_a_short_one(self):
        asked = []

        def fetch(key, rows, start=0, order=None):
            asked.append((key, rows, start, order))
            return [candle("2020-01-01")] * (fi.PAGE if start < 2 * fi.PAGE else 5)

        out = fi.fetch_production("geram18", fetch)
        self.assertEqual(len(out), 2 * fi.PAGE + 5)
        self.assertEqual([a[2] for a in asked], [0, fi.PAGE, 2 * fi.PAGE])
        self.assertTrue(all(a[3] == "asc" for a in asked))

    def test_production_keeps_the_first_copy_before_today_and_not_invalid(self):
        rows = [candle("2026-12-08", 1), candle("2026-12-08", 9), candle("2026-12-09", 2), candle("2026-12-10", 3),
                candle("2026-12-11", 4)]
        out = fi.as_production(rows, date(2026, 12, 11), classify=lambda c: "INVALID" if c["close"] == 2 else "OK")
        self.assertEqual([(r["date"], r["close"]) for r in out], [("2026-12-08", 1), ("2026-12-10", 3)])
        self.assertEqual(set(out[0]), {"date", "open", "high", "low", "close"})

    def test_the_raw_fetch_is_kept_with_tgjus_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            fetch = lambda key, rows, start=0, order=None: [candle("2026-12-08", 7), candle("2026-12-12", 8)]
            raw = fi.refresh_production(tmp, fetch=fetch, today=date(2026, 12, 11))
            with open(os.path.join(tmp, "tgju_prod_raw.json"), encoding="utf-8") as f:
                kept = json.load(f)
        self.assertEqual(kept, raw)
        self.assertEqual(set(kept), {"geram18", "price_dollar_rl"})
        self.assertEqual([r["date"] for r in kept["geram18"]], ["2026-12-08"])


class ThePanel(unittest.TestCase):
    def test_18k_and_the_dollar_are_production_and_the_rest_are_tgju_more(self):
        more = {"geram18": [candle("2025-08-05", 111)], "price_dollar_rl": [candle("2025-08-05", 222)],
                "sekee": [candle("2025-08-05", 333)], "ons": [candle("2025-08-05", 444)]}
        prod = {"geram18": [candle("2025-08-05", 11)], "price_dollar_rl": [candle("2025-08-05", 22)]}
        series = fi.tgju_series(more, prod)
        self.assertEqual(series["geram18"], [(date(2025, 8, 6), 11.0)])               # production's, on its true day
        self.assertEqual(series["price_dollar_rl"], [(date(2025, 8, 6), 22.0)])
        self.assertEqual(series["sekee"], [(date(2025, 8, 6), 333.0)])                # tgju_more's, moved too
        self.assertEqual(series["ons"], [(date(2025, 8, 5), 444.0)])                  # world gold as dated
        self.assertEqual(fi.tgju_series(more, {})["geram18"], [(date(2025, 8, 6), 111.0)])   # no production rows: tgju_more

    def test_the_rows_are_build_panels_own_on_those_series(self):
        import build_panel
        days = [date(2026, 3, 1) + timedelta(days=k) for k in range(40) if (date(2026, 3, 1) + timedelta(days=k)).weekday() != 4]
        more = {"geram18": [candle(d.isoformat(), 90.0) for d in days], "price_dollar_rl": [candle(d.isoformat(), 5.0) for d in days],
                "ons": [candle(d.isoformat(), 2000.0 + k) for k, d in enumerate(days)]}
        prod = {"geram18": [candle(d.isoformat(), 100.0 + k) for k, d in enumerate(days)],
                "price_dollar_rl": [candle(d.isoformat(), 6.0) for d in days]}
        others = ([(days[0], 1.0)], [(days[0], 1.0)], [(days[0], 1.0)], {})
        rows = fi.panel_rows(more, prod, others)
        self.assertEqual([r["date"] for r in rows], [d.isoformat() for d in days])
        self.assertEqual([r["g18"] for r in rows], [100.0 + k for k in range(len(days))])
        self.assertEqual({r["usd"] for r in rows}, {6.0})
        self.assertIsNone(rows[0]["ons_prev"])
        self.assertEqual(rows[5]["ons_prev"], 2004.0)                               # the day before's world gold
        self.assertEqual(rows, build_panel.build(fi.tgju_series(more, prod), *others))


class TheBands(unittest.TestCase):
    def rows(self, n):
        base = date(2020, 1, 1)
        return [{"date": (base + timedelta(days=k)).isoformat(), "g18": 100.0 * math.exp(0.001 * k + 0.01 * math.sin(k))}
                for k in range(n)]

    def test_the_two_bands_from_the_closed_days(self):
        rows = self.rows(900)
        x = -4.0
        calm = {r["date"]: {"X": x} for r in rows}
        y = [x + (0.1 if k % 2 else -0.2) if k < 880 else None for k in range(900)]
        out = et.bands(rows, calm, y, x)
        i = 899
        window = range(i - 771, i - 21)
        errors = sorted(y[j] - x for j in window if y[j] is not None)
        self.assertAlmostEqual(out["vol"][0], x + errors[0], places=9)               # two values only: the percentiles are them
        self.assertAlmostEqual(out["vol"][1], x + errors[-1], places=9)
        moves = [math.log(rows[j + 21]["g18"] / rows[j + 1]["g18"]) for j in window]
        half = 1.2816 * math.exp(x) * math.sqrt(20)
        self.assertAlmostEqual(out["move"][0], sum(moves) / len(moves) - half, places=9)
        self.assertAlmostEqual(out["move"][1], sum(moves) / len(moves) + half, places=9)

    def test_too_few_closed_days_is_no_band(self):
        rows = self.rows(200)
        out = et.bands(rows, {r["date"]: {"X": -4.0} for r in rows}, [-4.0] * 200, -4.0)
        self.assertEqual(out, {"vol": None, "move": None})

    def test_a_day_the_outcome_has_not_closed_is_not_used(self):
        rows = self.rows(900)
        calm = {r["date"]: {"X": -4.0} for r in rows}
        wide = et.bands(rows, calm, [-3.0] * 900, -4.0)["vol"]                       # every closed error is +1
        self.assertAlmostEqual(wide[0], -3.0, places=9)
        none = et.bands(rows, calm, [None] * 900, -4.0)
        self.assertIsNone(none["vol"])


class TheLine(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = {n: getattr(et, n) for n in ("DATA", "LEDGER", "LEDGER_V2", "CALM_FILE", "calm_today", "risk_today",
                                                  "load_calm")}
        et.DATA = self.dir.name
        et.LEDGER = os.path.join(self.dir.name, "shadow_ledger_v3.jsonl")
        et.LEDGER_V2 = os.path.join(self.dir.name, "shadow_ledger_v2.jsonl")
        et.CALM_FILE = os.path.join(self.dir.name, "calm_forecasts_v3.json")
        self.r3 = 0.35
        et.calm_today = lambda rows: {"X": math.log(0.01), "H": math.log(0.012), "P": math.log(0.02), "used": [], "y": [None] * len(rows)}
        et.risk_today = lambda rows, calm: {"R3": self.r3, "M0": 0.13, "R3_inputs": {}}
        et.load_calm = lambda: {}
        self.days = [(date(2026, 12, 1) + timedelta(days=k)).isoformat() for k in range(10)]
        self.price = {d: 100.0 for d in self.days}
        with open(et.LEDGER_V2, "w", encoding="utf-8") as f:
            for d in ("2026-11-29", "2026-11-30"):
                f.write(json.dumps({"date": d, "state": "gold", "entry": None, "R10": 0.5}) + "\n")

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(et, name, value)
        self.dir.cleanup()

    def panel(self, upto):
        rows = [{"date": d, "g18": self.price[d], "usd": 5.0, "tether": 1.0, "coin": 1.0, "gvz_prev": 20.0, "fi": None}
                for d in self.days if d <= upto]
        with open(os.path.join(self.dir.name, "panel.json"), "w", encoding="utf-8") as f:
            json.dump({"rows": rows}, f)

    def run_main(self, upto):
        self.panel(upto)
        argv, sys.argv = sys.argv, ["engine_today.py", "--no-refresh"]
        try:
            et.main()
        finally:
            sys.argv = argv
        return et.read_ledger(et.LEDGER)

    def test_the_first_day_closes_version_2_once_and_writes_the_first_line(self):
        lines = self.run_main("2026-12-03")
        self.assertEqual(len(lines), 1)                                              # the last closed day only, not a backfill
        line = lines[0]
        self.assertEqual((line["version"], line["date"], line["position"]), (3, "2026-12-03", "hold gold"))
        self.assertNotIn("R10", line)
        self.assertNotIn("state", line)                                              # E-8's state is nested, a record
        self.assertEqual(set(line["e8"]), {"state", "action", "entry"})
        self.assertAlmostEqual(line["calm_daily_vol"], 0.01)
        self.assertAlmostEqual(line["calm_har_daily_vol"], 0.012)
        self.assertAlmostEqual(line["calm_persist_daily_vol"], 0.02)
        self.assertEqual((line["R3"], line["M0"]), (0.35, 0.13))
        v2 = et.read_ledger(et.LEDGER_V2)
        self.assertEqual(len(v2), 3)
        self.assertEqual((v2[-1]["closed"], v2[-1]["date"], v2[-1]["state"], v2[-1]["last_line"]),
                         ("stopped, superseded by v3", "2026-12-03", "gold", "2026-11-30"))
        self.assertEqual([x["date"] for x in v2[:2]], ["2026-11-29", "2026-11-30"])
        self.assertEqual(v2[0]["R10"], 0.5)                                          # its own lines untouched
        self.assertEqual(self.run_main("2026-12-03"), lines)                         # a second run: nothing new
        self.assertEqual(len(et.read_ledger(et.LEDGER_V2)), 3, "the closing line is written once")

    def test_a_missed_day_is_caught_up_and_marked_late(self):
        self.run_main("2026-12-03")
        lines = self.run_main("2026-12-05")
        self.assertEqual([(l["date"], l.get("late")) for l in lines], [("2026-12-03", None), ("2026-12-04", True), ("2026-12-05", None)])
        self.assertEqual(len(et.read_ledger(et.LEDGER_V2)), 3)

    def test_e8_is_a_record_with_the_frozen_rule_and_acts_on_nothing(self):
        lines = self.run_main("2026-12-03")                                          # R3 0.35 >= 0.30: in
        self.assertEqual((lines[-1]["e8"]["state"], lines[-1]["e8"]["entry"]["date"]), ("half", "2026-12-03"))
        self.assertAlmostEqual(lines[-1]["e8"]["entry"]["sigma"], 0.01)
        self.r3 = 0.2                                                                # the risk has passed, but under 5 days
        self.price["2026-12-04"] = 101.0
        lines = self.run_main("2026-12-04")
        self.assertEqual(lines[-1]["e8"]["state"], "half")
        self.price.update({"2026-12-05": 102.0, "2026-12-06": 102.0, "2026-12-07": 102.0, "2026-12-08": 102.0, "2026-12-09": 102.0})
        lines = self.run_main("2026-12-09")
        back = {l["date"]: l["e8"] for l in lines}
        self.assertEqual(back["2026-12-07"]["state"], "half")                        # 4 days in: not yet
        self.assertEqual((back["2026-12-08"]["state"], back["2026-12-08"]["action"]),    # 5 days in, R3 < 0.30, above the entry close
                         ("gold", "back: the risk has passed and the price recovered"))
        self.assertEqual((back["2026-12-09"]["state"], back["2026-12-09"]["action"]), ("gold", "hold"))
        for line in lines:
            self.assertEqual(line["position"], "hold gold")
            self.assertNotIn("return", json.dumps(line))

    def test_the_hard_stop_is_the_frozen_one(self):
        self.run_main("2026-12-03")                                                  # in, sigma 0.01
        self.price["2026-12-04"] = 100.0 * math.exp(3.0 * 0.01 * 1.01)                # a rise past 3 sigma sqrt(1)
        lines = self.run_main("2026-12-04")
        self.assertEqual((lines[-1]["e8"]["state"], lines[-1]["e8"]["action"]), ("gold", "back: the hard stop"))

    def test_version_2s_closing_line_is_written_only_when_there_is_a_ledger_and_it_is_open(self):
        self.assertTrue(et.close_version_2("2026-12-03"))
        self.assertFalse(et.close_version_2("2026-12-04"))
        os.remove(et.LEDGER_V2)
        self.assertFalse(et.close_version_2("2026-12-03"))

    def test_the_calm_history_is_filled_from_version_3s_own_lines_only(self):
        with open(et.LEDGER, "w", encoding="utf-8") as f:
            f.write(json.dumps({"date": "2026-12-03", "calm_daily_vol": 0.02}) + "\n")
        calm = {}
        self.assertEqual(et.fill_from_ledger(calm), 1)                               # not version 2's lines, on the old panel
        self.assertAlmostEqual(calm["2026-12-03"]["X"], math.log(0.02))


class TheBuild(unittest.TestCase):
    def test_r10_and_world_gold_are_out_of_the_line(self):
        record, risk = inspect.getsource(et.record), inspect.getsource(et.risk_today)
        self.assertNotIn('"R10"', record + risk)
        self.assertNotIn("e5.R10", risk)
        self.assertNotIn("ons", risk)
        self.assertIn("e5.R3", risk)

    def test_the_engine_fills_before_it_scores(self):
        body = inspect.getsource(et.main)
        self.assertLess(body.index("fill_from_ledger(calm_series)"), body.index("record(rows[:k + 1]"))

    def test_the_workflow_writes_version_3_and_keeps_what_the_line_was_scored_from(self):
        with open(os.path.join(ROOT, ".github", "workflows", "forward-test.yml"), encoding="utf-8") as f:
            text = f.read()
        for name in ("shadow_ledger_v3.jsonl", "shadow_ledger_v2.jsonl", "tgju_prod_raw.json", "calm_forecasts_v3.json",
                     "tgju_more.json", "gvz.csv", "vix.csv", "macro.json", "version 3"):
            self.assertIn(name, text, name)
        self.assertNotIn("git add -N data/shadow_ledger_v2.jsonl", text)
        self.assertIn("pip install $(grep -E '^(requests|scikit-learn)==' requirements.txt)", text)    # no new dependency


if __name__ == "__main__":
    unittest.main()
