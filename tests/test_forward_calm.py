"""The forward test's calm forecasts of the days after the stored file's end (research/engine_today.fill_from_ledger).

R3 trains only on rows that have a calm forecast, so the days after the stored file are filled from the ledger's own
lines (version 3's alone: version 2's were made on the panel of tgju's early labels). A data repair under the frozen rule,
not a change to it. Version 2's test, which rebuilt its line of 2026-12-09 with its own engine, went with that engine when
version 3 replaced it (RD_DATA_MAP.md 2.3); its 33 lines stay in the ledger as written.
"""

import json
import math
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "research"))

import engine_today  # noqa: E402



class TestFillFromLedger(unittest.TestCase):
    def test_a_missing_day_is_filled_and_a_stored_one_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = os.path.join(tmp, "v1.jsonl"), os.path.join(tmp, "v2.jsonl")
            for path, rows in ((first, [("2026-10-29", 0.02), ("2026-10-31", 0.03)]), (second, [("2026-11-03", 0.01)])):
                with open(path, "w", encoding="utf-8") as f:
                    f.writelines(json.dumps({"date": d, "calm_daily_vol": v}) + "\n" for d, v in rows)
            calm = {"2026-10-29": {"X": -4.0, "H": -3.9}}
            filled = engine_today.fill_from_ledger(calm, (first, second, os.path.join(tmp, "none.jsonl")))
        self.assertEqual(filled, 2)
        self.assertEqual(calm["2026-10-29"], {"X": -4.0, "H": -3.9})
        self.assertAlmostEqual(calm["2026-10-31"]["X"], math.log(0.03))
        self.assertAlmostEqual(calm["2026-11-03"]["X"], math.log(0.01))

    def test_the_engine_fills_before_it_scores(self):
        with open(os.path.join(ROOT, "research", "engine_today.py"), encoding="utf-8") as f:
            body = f.read()
        body = body[body.index("def main():"):body.index("def record(")]
        self.assertLess(body.index("fill_from_ledger(calm_series)"), body.index("record(rows[:k + 1]"))


if __name__ == "__main__":
    unittest.main()
