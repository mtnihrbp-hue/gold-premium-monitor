"""The phone's save of tgju's ticks (iran_node/node.py --ticks): once a day after 23:30 Tehran, one row per symbol,
a copy on the phone, and each saved day checked against tgju's daily candle. No network and no Neon.

    python tests/test_node_ticks.py
"""

import gzip
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "iran_node"))
import node  # noqa: E402

LATE = datetime(2026, 12, 10, 20, 6, tzinfo=timezone.utc)         # 23:36 Tehran, Thursday
LATER = datetime(2026, 12, 10, 20, 16, tzinfo=timezone.utc)       # 23:46
EVENING = datetime(2026, 12, 10, 17, 36, tzinfo=timezone.utc)     # 21:06: too early
MORNING = datetime(2026, 12, 11, 6, 36, tzinfo=timezone.utc)      # 10:06 the next day
# tgju's answer: price, time, change; newest first
TODAY = {"geram18": [["263,392,000", "16:59:53", ""], ["263,643,000", "12:00:00", ""], ["262,473,000", "11:30:00", ""],
                     ["263,433,000", "11:00:08", ""]],
         "price_dollar_rl": [["2,910,000", "16:59:58", ""]],
         "crypto-tether-irr": [],
         "ons": [["3,717.06", "22:09:37", ""], ["3,762.12", "05:33:50", ""]]}
CANDLE = {"geram18": ["263,433,000", "262,473,000", "263,643,000", "263,392,000", "", "", "2026/12/10", ""],
          "price_dollar_rl": ["2,910,000", "2,910,000", "2,910,000", "2,910,000", "", "", "2026/12/10", ""],
          "ons": ["3,762.12", "3,696.32", "3,804.57", "3,699.61", "", "", "2026/12/10", ""]}


class Answer:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return {"data": self.data}


class TheTicks(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = {n: getattr(node, n) for n in ("STATE_FILE", "SPOOL", "LOG", "LOCK", "ENV_FILE", "TICK_DIR")}
        for name in self.saved:
            setattr(node, name, os.path.join(self.dir.name, name.lower()))
        self.real_get, self.asked, self.down = node.requests.get, [], False

        def get(url, **kwargs):
            self.asked.append(url)
            if self.down:
                raise node.requests.ConnectionError("no line")
            symbol = url.split("?")[0].rsplit("/", 1)[1]
            if "today-table-data" in url:
                return Answer(TODAY[symbol])
            return Answer([CANDLE[symbol]] if symbol in CANDLE else [])

        node.requests.get = get

    def tearDown(self):
        node.requests.get = self.real_get
        for name, value in self.saved.items():
            setattr(node, name, value)
        self.dir.cleanup()

    def log_text(self):
        with open(node.LOG, encoding="utf-8") as f:
            return f.read()

    def test_before_23_30_nothing_is_asked(self):
        self.assertEqual(node.run_ticks(False, EVENING), 0)
        self.assertEqual(self.asked, [])
        self.assertEqual(node.load_spool(), [])

    def test_one_row_per_symbol_a_day_and_a_copy_on_the_phone(self):
        node.run_ticks(False, LATE)
        rows = node.load_spool()
        self.assertEqual([r["instrument"] for r in rows], ["geram18", "price_dollar_rl", "ons"])   # Tether had none
        gold = rows[0]
        self.assertEqual(gold["payload"], {"t": [39608, 41400, 43200, 61193],
                                           "p": [263433000, 262473000, 263643000, 263392000]})
        self.assertEqual((gold["source"], gold["value"], gold["status"], gold["detail"], gold["node"]),
                         ("tgju_ticks", 263392000, "OK", "2026-12-10, 4 ticks", "s10"))
        self.assertEqual(set(gold), set(node.COLUMNS))
        self.assertEqual(rows[2]["payload"]["p"], [3762.12, 3717.06])
        with gzip.open(os.path.join(node.TICK_DIR, "geram18_2026-12-10.json.gz"), "rt", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["p"], gold["payload"]["p"])
        node.run_ticks(False, LATER)                              # ten minutes on: nothing a second time
        self.assertEqual(len(node.load_spool()), 3)

    def test_a_line_down_is_tried_again(self):
        self.down = True
        node.run_ticks(False, LATE)
        self.assertEqual(node.load_spool(), [])
        self.down = False
        node.run_ticks(False, LATER)
        self.assertEqual(len(node.load_spool()), 3)

    def test_the_next_day_each_save_is_set_beside_its_candle_once(self):
        node.run_ticks(False, LATE)
        node.run_ticks(False, MORNING)
        said = self.log_text()
        self.assertIn("ticks check 2026-12-10 geram18: open, high, low and last equal the daily candle", said)
        self.assertIn("ticks check 2026-12-10 ons: differs: high ticks 3762.12 candle 3804.57", said)
        self.assertIn("close ticks 3717.06 candle 3699.61", said)
        asked = len(self.asked)
        node.run_ticks(False, MORNING)
        self.assertEqual(len(self.asked), asked)                  # checked once

    def test_the_test_run_saves_and_sends_nothing(self):
        node.run_ticks(True, EVENING)
        self.assertEqual(len(self.asked), 4)
        self.assertEqual(node.load_spool(), [])
        self.assertFalse(os.path.exists(node.TICK_DIR))
        self.assertFalse(os.path.exists(node.STATE_FILE))

    def test_setup_keeps_both_cron_lines(self):
        with open(os.path.join(HERE, "..", "iran_node", "setup.sh"), encoding="utf-8") as f:
            script = f.read()
        self.assertEqual(script.count("| crontab -"), 1)
        self.assertIn('"*/15 * * * * $PREFIX/bin/python $NODE >/dev/null 2>&1"', script)
        self.assertIn('"6-59/10 * * * * $PREFIX/bin/python $NODE --ticks >/dev/null 2>&1"', script)


if __name__ == "__main__":
    unittest.main()
