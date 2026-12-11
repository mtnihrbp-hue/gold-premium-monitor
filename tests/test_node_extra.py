"""The phone's extra jobs (iran_node/node.py --extra): Nobitex's Tether, the cross-check of Ayyareh, Invi and Milli with
production's parsers, and fipiran's gold funds. No network and no Neon.

    python tests/test_node_extra.py
"""

import inspect
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "iran_node"))
import node  # noqa: E402

NOON = datetime(2026, 12, 11, 8, 22, tzinfo=timezone.utc)         # 11:52 Tehran: no fipiran slot
MORNING = datetime(2026, 12, 11, 5, 37, tzinfo=timezone.utc)      # 09:07 Tehran: the first slot
LATER = datetime(2026, 12, 11, 5, 52, tzinfo=timezone.utc)        # 09:22: the same slot
AFTERNOON = datetime(2026, 12, 11, 11, 37, tzinfo=timezone.utc)   # 15:07 Tehran: the second slot
BOOK = {"status": "ok", "lastUpdate": 1765440000000, "lastTradePrice": "2935000",
        "bids": [["2930000", "100"], ["2934000", "50"], ["2931000", "20"]],
        "asks": [["2940000", "70"], ["2936000", "30"], ["2938000", "10"]]}
AYYAREH = {"goldPrice": "25800000", "buyWageValue": 0.02, "sellWageValue": 0.01}
INVI = ('<html><script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"success":{"result":'
        '{"summary":{"current_price":"25835000"}}}}}}</script></html>')
MILLI = {"data": {"price18": "25678", "date": "2026-12-11T11:32:00"}}
CODES = [code for code, _ in node.GOLD_FUNDS]


class Answer:
    status_code = 200

    def __init__(self, body):
        self.body = body
        self.text = body if isinstance(body, str) else json.dumps(body)

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def fipiran(dates):
    """fipiran's answer: the node's funds with the given record date each (a code without one is absent)."""
    return {"items": [{"insCode": code, "regNo": str(k), "name": f"fund {k}", "fundType": 5, "date": f"{day}T00:00:00",
                       "statisticalNav": 1.0, "cancelNav": 1.0, "issueNav": 1.1, "netAsset": 5, "investedUnits": 7,
                       "dailyEfficiency": 0.5, "rankLastUpdate": "dropped"}
                      for k, (code, day) in enumerate(zip(CODES, dates)) if day]}


class TheExtraJobs(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = {n: getattr(node, n) for n in ("STATE_FILE", "SPOOL", "LOG", "LOCK", "ENV_FILE")}
        for name in self.saved:
            setattr(node, name, os.path.join(self.dir.name, name.lower()))
        self.real = (node.requests.get, node.requests.post)
        self.asked, self.down, self.dates = [], set(), ["2026-12-08"] * 17 + [None, "2026-12-05"]

        def get(url, **kwargs):
            self.asked.append(url)
            for name in self.down:
                if name in url:
                    raise node.requests.ConnectionError("no line")
            if "nobitex" in url:
                return Answer(BOOK)
            if "ayyareh" in url:
                return Answer(AYYAREH)
            if "invi.ir" in url:
                return Answer(INVI)
            if "milli.gold" in url:
                return Answer(MILLI)
            raise AssertionError(url)

        def post(url, **kwargs):
            self.asked.append(url)
            if "fipiran" in self.down:
                raise node.requests.ConnectionError("no line")
            return Answer(fipiran(self.dates))

        node.requests.get, node.requests.post = get, post

    def tearDown(self):
        node.requests.get, node.requests.post = self.real
        for name, value in self.saved.items():
            setattr(node, name, value)
        self.dir.cleanup()

    def spool(self, source=None):
        return [r for r in node.load_spool() if source in (None, r["source"])]

    def test_nobitex_bid_and_ask_are_the_best_of_the_book_as_served(self):
        node.run_extra(False, NOON)
        row = self.spool("nobitex")[0]
        self.assertEqual((row["bid"], row["ask"], row["value"], row["status"], row["instrument"]),
                         (2934000.0, 2936000.0, 2935000.0, "OK", "USDTIRT"))
        self.assertEqual(row["payload"]["bids"][0], [2934000.0, 50.0])
        self.assertEqual(row["payload"]["asks"][0], [2936000.0, 30.0])
        self.assertEqual(row["node"], "s10")

    def test_the_cross_check_uses_production_parsers(self):
        node.run_extra(False, NOON)
        rows = {r["source"]: r for r in self.spool()}
        self.assertEqual(rows["ayyareh"]["value"], 258000000.0)                       # goldPrice x 10
        self.assertAlmostEqual(rows["ayyareh"]["ask"], 258000000.0 * 1.02)
        self.assertAlmostEqual(rows["ayyareh"]["bid"], 258000000.0 * 0.99)
        self.assertEqual(rows["invi"]["value"], 25835000.0 * 1000)                    # the page's unit x 1000
        self.assertEqual(rows["milli"]["value"], 25678000.0)                          # price18 x 1000
        self.assertEqual(rows["milli"]["detail"], "2026-12-11T08:02:00")              # Tehran 11:32, as UTC
        from collector import ayyareh, invi, milli
        self.assertIs(node._collector("ayyareh", "get_ayyareh_price"), ayyareh.get_ayyareh_price)
        self.assertIs(node._collector("invi", "get_invi_price"), invi.get_invi_price)
        self.assertIs(node._collector("milli", "get_milli_price"), milli.get_milli_price)

    def test_one_source_down_costs_the_others_nothing(self):
        for failing in ("nobitex", "ayyareh", "invi.ir", "milli.gold"):
            self.down = {failing}
            node.save_spool([])
            node.run_extra(False, NOON)
            rows = self.spool()
            self.assertEqual(len(rows), 4, failing)
            bad = [r for r in rows if r["status"] != "OK"]
            self.assertEqual(len(bad), 1, failing)
            self.assertIn("ConnectionError", bad[0]["detail"])

    def test_the_rows_fit_the_table(self):
        node.run_extra(False, MORNING)
        for row in self.spool():
            self.assertEqual(set(row), set(node.COLUMNS))
            self.assertLessEqual(len(row["source"]), 20)
            self.assertLessEqual(len(row["instrument"]), 40)
            self.assertLessEqual(len(row["status"]), 10)
        self.assertTrue(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", self.spool()[0]["observed_at"]))

    def test_fipiran_is_asked_in_its_slots_only_once_each(self):
        node.run_extra(False, NOON)
        self.assertFalse([u for u in self.asked if "fipiran" in u])
        node.run_extra(False, MORNING)
        self.assertEqual(len([u for u in self.asked if "fipiran" in u]), 1)
        rows = self.spool("fipiran")
        self.assertEqual(len(rows), 18)                                   # one fund has no record
        self.assertEqual({r["detail"] for r in rows}, {"2026-12-08", "2026-12-05"})
        self.assertEqual(rows[0]["payload"]["investedUnits"], 7)
        self.assertNotIn("rankLastUpdate", rows[0]["payload"])
        node.run_extra(False, LATER)                                      # the same slot
        self.assertEqual(len([u for u in self.asked if "fipiran" in u]), 1)

    def test_a_record_is_saved_once_per_fund_and_date(self):
        node.run_extra(False, MORNING)
        node.run_extra(False, AFTERNOON)                                  # nothing new
        self.assertEqual(len(self.spool("fipiran")), 18)
        self.dates[0] = "2026-12-09"                                      # one fund's record moves on
        node.run_extra(False, datetime(2026, 12, 11, 17, 37, tzinfo=timezone.utc))   # 21:07
        rows = self.spool("fipiran")
        self.assertEqual(len(rows), 19)
        self.assertEqual(rows[-1]["detail"], "2026-12-09")

    def test_fipiran_down_is_one_error_row_and_the_next_slot_asks_again(self):
        self.down = {"fipiran"}
        node.run_extra(False, MORNING)
        rows = self.spool("fipiran")
        self.assertEqual([(r["status"], r["instrument"]) for r in rows], [("ERROR", "FUNDCOMPARE")])
        self.assertEqual(len(self.spool()), 5)                            # the other four read as usual
        self.down = set()
        node.run_extra(False, LATER)                                      # a failed ask does not use the slot up
        self.assertEqual(len(self.spool("fipiran")), 1 + 18)

    def test_the_test_run_saves_and_sends_nothing(self):
        node.run_extra(True, NOON)
        self.assertEqual(self.spool(), [])
        self.assertFalse(os.path.exists(node.STATE_FILE))
        with open(node.LOG, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("TEST extra: nobitex bid 2,934,000 ask 2,936,000 last 2,935,000; ayyareh 258,000,000", text)
        self.assertIn("fipiran 18 funds, records of 2026-12-05, 2026-12-08 (nothing saved)", text)

    def test_the_fifteen_minute_run_is_untouched_and_the_cron_lines_do_not_meet(self):
        self.assertNotIn("nobitex", inspect.getsource(node.main).lower())
        self.assertNotIn("fipiran", inspect.getsource(node.main).lower())
        with open(os.path.join(HERE, "..", "iran_node", "setup.sh"), encoding="utf-8") as f:
            script = f.read()
        self.assertEqual(script.count("| crontab -"), 1)
        self.assertIn('"*/15 * * * * $PREFIX/bin/python $NODE >/dev/null 2>&1"', script)
        self.assertIn('"6-59/10 * * * * $PREFIX/bin/python $NODE --ticks >/dev/null 2>&1"', script)
        self.assertIn('"7-59/15 * * * * $PREFIX/bin/python $NODE --extra >/dev/null 2>&1"', script)
        extra = {7, 22, 37, 52}
        self.assertFalse(extra & {0, 15, 30, 45}, "the 15-minute run's minutes")
        self.assertFalse(extra & set(range(6, 60, 10)), "the ticks' minutes")


if __name__ == "__main__":
    unittest.main()
