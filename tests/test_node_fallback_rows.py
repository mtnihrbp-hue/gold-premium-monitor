"""The phone's two fallback sources for production (iran_node/node.py read_tgju_live, read_etfbaz; SP_D_HANDOFF.md 130.11,
the owner, 2026-12-22: "tgju and etfbaz go on the phone as a fallback"): tgju's latest Tether tick and etfbaz's landing
items, in every 15-minute run, each isolated from the others. No network and no Neon.

    python tests/test_node_fallback_rows.py
"""

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "iran_node"))
import node  # noqa: E402

# 2026-12-22 20:30 Tehran
NOW = datetime(2026, 12, 22, 17, 0, 0, tzinfo=timezone.utc)
TEHRAN = datetime(2026, 12, 22, 20, 30, 0)

TICKS = [["<span>2,911,210</span>", "20:29:53"], ["2,911,500", "20:29:10"], ["2,905,000", "19:58:00"]]   # newest first


class TheTick(unittest.TestCase):
    def test_the_newest_tick_by_time_with_its_own_time_in_utc(self):
        price, at = node.latest_tick(TICKS, TEHRAN)
        self.assertEqual(price, 2911210)
        self.assertEqual(at, datetime(2026, 12, 22, 16, 59, 53))      # 20:29:53 Tehran

    def test_the_order_of_the_rows_does_not_matter(self):
        self.assertEqual(node.latest_tick(list(reversed(TICKS)), TEHRAN), node.latest_tick(TICKS, TEHRAN))

    def test_a_tick_still_ahead_of_now_is_yesterdays(self):
        self.assertIsNone(node.latest_tick([["2,900,000", "23:58:00"]], TEHRAN))

    def test_no_tick_and_a_broken_row_say_none(self):
        self.assertIsNone(node.latest_tick([], TEHRAN))
        self.assertIsNone(node.latest_tick([["x"], ["a", "not a time"]], TEHRAN))

    def test_a_tick_a_moment_ahead_is_accepted_as_clock_difference(self):
        got = node.latest_tick([["2,900,000", "20:31:00"]], TEHRAN)
        self.assertEqual(got[0], 2900000)


class TheRows(unittest.TestCase):
    def setUp(self):
        self.read, self.collector = node._tgju, node._collector

    def tearDown(self):
        node._tgju, node._collector = self.read, self.collector

    def test_the_tick_row_is_source_tgju_live_in_rial_with_the_ticks_own_time(self):
        asked = []
        node._tgju = lambda url: asked.append(url) or TICKS
        (row,) = node.read_tgju_live(NOW)
        self.assertEqual((row["source"], row["instrument"], row["status"]), ("tgju_live", "crypto-tether-irr", "OK"))
        self.assertEqual(row["value"], 2911210.0)
        self.assertEqual(row["detail"], "2026-12-22T16:59:53")
        self.assertIn("today-table-data/crypto-tether-irr?_=", asked[0], "no cached copy: a unique parameter")

    def test_a_day_without_ticks_is_no_row(self):
        node._tgju = lambda url: []
        self.assertEqual(node.read_tgju_live(NOW), [])

    def test_a_refused_read_is_one_error_row_saying_why(self):
        def refused(url):
            raise RuntimeError("403 Forbidden")
        node._tgju = refused
        (row,) = node.read_tgju_live(NOW)
        self.assertEqual((row["status"], row["source"], row["value"]), ("ERROR", "tgju_live", None))
        self.assertIn("403", row["detail"])

    def test_etfbaz_is_one_row_per_item_under_productions_names(self):
        node._collector = lambda module, function: (lambda: {"errors": [], "ETFBAZ_USDT_IRR": 2911000.0,
                                                             "ETFBAZ_TEDPIX": 10419889.2})
        rows = node.read_etfbaz()
        self.assertEqual({r["instrument"]: r["value"] for r in rows},
                         {"ETFBAZ_USDT_IRR": 2911000.0, "ETFBAZ_TEDPIX": 10419889.2})
        self.assertTrue(all(r["source"] == "etfbaz" and r["status"] == "OK" for r in rows))

    def test_etfbaz_failing_is_one_error_row_saying_why(self):
        node._collector = lambda module, function: (lambda: {"errors": ["landing: HTTPError"]})
        (row,) = node.read_etfbaz()
        self.assertEqual((row["source"], row["instrument"], row["status"]), ("etfbaz", "LANDING", "ERROR"))
        self.assertIn("HTTPError", row["detail"])


class TheHours(unittest.TestCase):
    """Only production's 21:00 run uses the fallbacks: 20:00 to 21:59 Tehran, 8 runs a day."""

    def test_the_window_is_20_00_to_21_59_tehran(self):
        tehran = lambda h, m: datetime(2026, 12, 22, h, m, tzinfo=timezone.utc) - timedelta(hours=3, minutes=30)
        runs = [(h, m) for h in range(24) for m in (0, 15, 30, 45) if node.fallback_due(tehran(h, m))]
        self.assertEqual(runs, [(20, 0), (20, 15), (20, 30), (20, 45), (21, 0), (21, 15), (21, 30), (21, 45)])
        self.assertFalse(node.fallback_due(tehran(19, 59)))
        self.assertTrue(node.fallback_due(tehran(21, 59)))
        self.assertFalse(node.fallback_due(tehran(22, 0)))


class TheRun(unittest.TestCase):
    """Each source's failure is isolated, as the node does now: a fallback that raises costs neither Daric nor the other."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = {name: getattr(node, name) for name in (
            "ENV_FILE", "SPOOL", "STATE_FILE", "LOG", "LOCK", "fallback_due", "read_daric", "read_wallgold", "read_goldika", "read_tsetmc",
            "read_tsetmc_live", "read_session", "read_tgju_live", "read_etfbaz", "log", "locked")}
        node.ENV_FILE = os.path.join(self.dir.name, "none.env")                # no settings: the readings wait in the spool
        node.SPOOL = os.path.join(self.dir.name, "spool.jsonl")
        node.STATE_FILE = os.path.join(self.dir.name, "state.json")
        node.LOG = os.path.join(self.dir.name, "log")
        node.locked = lambda: False
        node.fallback_due = lambda now=None: True
        ok = lambda source, instrument: {"source": source, "instrument": instrument, "bid": None, "ask": None, "value": 1.0,
                                         "status": "OK", "detail": None, "payload": None}
        node.read_daric = lambda: ok("daric", "DARIC_18K")
        node.read_wallgold = lambda: ok("wallgold", "WALLGOLD_18K")
        node.read_goldika = lambda: ok("goldika", "GOLDIKA_18K")
        node.read_tsetmc = lambda remember=True, any_minute=False: []
        node.read_tsetmc_live = lambda tehran=None, any_minute=False: []
        node.read_session = lambda **kw: []              # it asked TSETMC itself under --test: the network is no part of this
        self.ok = ok
        self.lines = []
        node.log = self.lines.append

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(node, name, value)
        self.dir.cleanup()

    def spooled(self):
        with open(node.SPOOL, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_both_fallbacks_go_with_the_run(self):
        node.read_tgju_live = lambda: [dict(self.ok("tgju_live", "crypto-tether-irr"), value=2911210.0,
                                            detail="2026-12-22T16:59:53")]
        node.read_etfbaz = lambda: [dict(self.ok("etfbaz", "ETFBAZ_USDT_IRR"), value=2911000.0)]
        node.main([])
        got = {(r["source"], r["instrument"]): r for r in self.spooled()}
        self.assertEqual(got[("tgju_live", "crypto-tether-irr")]["value"], 2911210.0)
        self.assertEqual(got[("etfbaz", "ETFBAZ_USDT_IRR")]["node"], "s10")
        self.assertIn(("daric", "DARIC_18K"), got)
        self.assertIn("etfbaz USDT_IRR 2,911,000", " ".join(self.lines))

    def test_a_fallback_that_raises_costs_neither_daric_nor_the_other(self):
        def boom():
            raise ValueError("boom")
        node.read_tgju_live = boom
        node.read_etfbaz = lambda: [dict(self.ok("etfbaz", "ETFBAZ_TEDPIX"), value=10419889.2)]
        node.main([])
        sources = {r["source"] for r in self.spooled()}
        self.assertEqual(sources, {"daric", "wallgold", "goldika", "etfbaz"})
        self.assertTrue(any("tgju live failed" in line for line in self.lines))

    def test_outside_20_to_22_the_fallbacks_are_not_read(self):
        node.fallback_due = lambda now=None: False
        asked = []
        node.read_tgju_live = lambda: asked.append("tgju") or []
        node.read_etfbaz = lambda: asked.append("etfbaz") or []
        node.main([])
        self.assertEqual(asked, [])
        self.assertEqual({r["source"] for r in self.spooled()}, {"daric", "wallgold", "goldika"})

    def test_a_missing_session_row_has_no_count_and_costs_the_run_nothing(self):
        """read_session's MISSING row (130.21) has no value: the run's summary must not format it (it raised on the first test)."""
        node.read_tgju_live = lambda: []
        node.read_etfbaz = lambda: []
        node.read_session = lambda **kw: [{"source": "tsetmc_session", "instrument": "SESSION", "bid": None, "ask": None,
                                           "value": None, "status": "MISSING", "detail": "20261229:0:p", "payload": {"x": None}}]
        node.main([])
        got = {(r["source"], r["instrument"]): r for r in self.spooled()}
        self.assertEqual(got[("tsetmc_session", "SESSION")]["status"], "MISSING")
        self.assertIn(("daric", "DARIC_18K"), got)
        self.assertTrue(any("missing in the lists" in line for line in self.lines))

    def test_the_test_run_sends_and_saves_nothing(self):
        node.read_tgju_live = lambda: []
        node.read_etfbaz = lambda: [dict(self.ok("etfbaz", "ETFBAZ_TEDPIX"), value=1.0)]
        node.main(["--test"])
        self.assertFalse(os.path.exists(node.SPOOL))


if __name__ == "__main__":
    unittest.main()
