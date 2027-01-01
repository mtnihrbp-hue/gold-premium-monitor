"""Nobitex's Tether as the last resort when tgju and the phone's copy of tgju both fail (src/analysis/phone_fallback.py,
analysis/lens.py; SP_D_HANDOFF.md 130.17, the owner, 2026-12-25). One source at both ends: Nobitex now against Nobitex at the
reference reading's own time, never against a tgju close; no reading near the reference time is no line; the 10% band and a
freshness limit hold; the source is printed. An in-memory database and no network.

    python tests/test_nobitex_tether.py
"""

import contextlib
import io
import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, "src")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from analysis import lens  # noqa: E402
from analysis import phone_fallback as pf  # noqa: E402
from database.connection import get_session  # noqa: E402
from database.models import IranNodeReading  # noqa: E402
from test_phone_fallback import DAY, MARKETS, Db, candles, node_row, refused  # noqa: E402

NOW = datetime(2026, 12, 22, 17, 30, 0)                  # 21:00 Tehran, Tuesday
REFERENCE_AT = datetime(2026, 12, 21, 17, 31, 0)         # yesterday's 21:00 run, the reference reading
REFERENCE = {"day": DAY, "at": REFERENCE_AT, "price": 249_500_000.0, "world": 3_575.0, "usd": 2_890_000.0, "fair": 255_000_000.0,
             "index_gap": -2.0}


def nobitex(value, observed, status="OK"):
    row = node_row("nobitex", pf.NOBITEX_INSTRUMENT, value, observed)
    row.status = status
    return row


class ThePickers(unittest.TestCase):
    def test_the_latest_reading_of_the_last_30_minutes(self):
        rows = [("USDTIRT", 100.0, None, NOW - timedelta(minutes=40)), ("USDTIRT", 101.0, None, NOW - timedelta(minutes=20)),
                ("USDTIRT", 102.0, None, NOW - timedelta(minutes=5))]
        self.assertEqual(pf.pick_latest(rows, NOW, 30), {"price": 102.0, "at": NOW - timedelta(minutes=5)})
        self.assertIsNone(pf.pick_latest(rows[:1], NOW, 30), "older than 30 minutes")
        self.assertIsNone(pf.pick_latest([("USDTIRT", 1.0, None, NOW + timedelta(minutes=10))], NOW, 30), "ahead of the clock")
        self.assertIsNone(pf.pick_latest([], NOW, 30))

    def test_the_reading_nearest_to_the_reference_within_20_minutes(self):
        at = REFERENCE_AT
        rows = [("USDTIRT", 1.0, None, at - timedelta(minutes=19)), ("USDTIRT", 2.0, None, at + timedelta(minutes=6)),
                ("USDTIRT", 3.0, None, at + timedelta(minutes=21))]
        self.assertEqual(pf.pick_near(rows, at, 20), {"price": 2.0, "at": at + timedelta(minutes=6)})
        self.assertIsNone(pf.pick_near(rows[2:], at, 20))
        self.assertIsNone(pf.pick_near([], at, 20))


class ThePhoneRows(Db):
    def phone(self):
        return pf.Phone(get_session)

    def test_tonights_reading_is_the_latest_ok_row_of_the_last_30_minutes(self):
        self.add(nobitex(2_930_000, NOW - timedelta(minutes=33)), nobitex(2_940_000, NOW - timedelta(minutes=8)),
                 nobitex(2_945_000, NOW - timedelta(minutes=2)),
                 node_row("nobitex", "OTHER", 9.0, NOW - timedelta(minutes=1)))
        self.assertEqual(self.phone().nobitex_now(NOW), {"price": 2_945_000.0, "at": NOW - timedelta(minutes=2)})

    def test_nobitex_halted_at_night_403_rows_are_no_reading_and_that_is_not_an_error(self):
        night = datetime(2026, 12, 22, 21, 30)                        # 01:00 Tehran
        self.add(nobitex(None, night - timedelta(minutes=10), status="ERROR"), nobitex(2_940_000, night - timedelta(hours=3)))
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertIsNone(self.phone().nobitex_now(night))
        self.assertEqual(said.getvalue(), "", "nothing raised, nothing alarmed")

    def test_the_reference_reading_is_the_one_nearest_its_time_and_the_payload_is_not_read(self):
        self.add(nobitex(2_900_000, REFERENCE_AT - timedelta(minutes=18)), nobitex(2_905_000, REFERENCE_AT + timedelta(minutes=4)),
                 nobitex(2_990_000, REFERENCE_AT + timedelta(minutes=45)), nobitex(2_800_000, NOW))
        self.statements.clear()
        self.assertEqual(self.phone().nobitex_at(REFERENCE_AT), {"price": 2_905_000.0, "at": REFERENCE_AT + timedelta(minutes=4)})
        reads = [s for s in self.statements if "iran_node_readings" in s]
        self.assertTrue(reads)
        for statement in reads:
            self.assertNotIn("payload", statement)

    def test_no_reading_near_the_reference_is_none(self):
        self.add(nobitex(2_900_000, REFERENCE_AT - timedelta(minutes=40)), nobitex(2_900_000, REFERENCE_AT + timedelta(minutes=40)))
        self.assertIsNone(self.phone().nobitex_at(REFERENCE_AT))


class FakePhone:
    def __init__(self, tick=None, close=None, now=None, ref=None):
        self.tick, self.close, self._now, self._ref, self.asked = tick, close, now, ref, []

    def tether_tick(self, now):
        self.asked.append("tick")
        return self.tick

    def tether_close(self, day):
        self.asked.append(f"close {day}")
        return self.close

    def nobitex_now(self, now):
        self.asked.append("nobitex now")
        return self._now

    def nobitex_at(self, at):
        self.asked.append(f"nobitex at {at:%H:%M}")
        return self._ref


NOBITEX_NOW = {"price": 2_918_000.0, "at": NOW - timedelta(minutes=3)}
NOBITEX_REF = {"price": 2_896_000.0, "at": REFERENCE_AT - timedelta(minutes=2)}


class TheView(unittest.TestCase):
    def view(self, candles_, phone, tether_raises=True, tether=None, reference=REFERENCE):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            view = lens.build_view(MARKETS, 3_590.0, 2_895_000.0, NOW, fetch_candles=lambda: candles_, fetch_odds=lambda now: [],
                                   news=lambda: (None, 0), fetch_tether=refused if tether_raises else (lambda: tether),
                                   reference=reference, phone=phone)
        return view["market"], out.getvalue()

    def test_tgju_and_the_phones_tick_failing_nobitex_is_read_at_both_ends_and_said(self):
        phone = FakePhone(now=NOBITEX_NOW, ref=NOBITEX_REF)
        market, said = self.view(candles(), phone)
        self.assertEqual(market["tether"], 2_918_000.0)
        self.assertAlmostEqual(market["tether_pct"], (2_918_000 / 2_896_000 - 1) * 100)
        self.assertNotAlmostEqual(market["tether_pct"], (2_918_000 / 2_936_490 - 1) * 100, places=2, msg="never against tgju's close")
        self.assertFalse(market["tether_record"], "tgju's history is another market's")
        self.assertEqual(phone.asked, ["tick", "nobitex now", "nobitex at 17:31"])
        self.assertIn("LENS: Tether: Nobitex 2,918,000 of 17:27Z against Nobitex 2,896,000 of 17:29Z, the reference reading's own time", said)

    def test_not_asked_when_tgju_or_the_phones_tgju_tick_answers(self):
        phone = FakePhone(now=NOBITEX_NOW, ref=NOBITEX_REF)
        self.view(candles(), phone, tether_raises=False, tether=2_911_210.0)
        self.assertEqual(phone.asked, ["tick"], "only the tgju tick at the reference time, last night's, when none was kept (130.21)")
        phone = FakePhone(tick={"price": 2_915_080.0, "at": datetime(2026, 12, 22, 17, 29)}, now=NOBITEX_NOW, ref=NOBITEX_REF)
        market, _ = self.view(candles(), phone)
        self.assertEqual(phone.asked, ["tick", "tick"], "tonight's tick, then the one at the reference reading's time")
        self.assertEqual(market["tether"], 2_915_080.0)
        self.assertTrue(market["tether_from"].startswith("tick from the phone against 2,915,080"))

    def test_no_reading_near_the_reference_is_no_tether_line(self):
        market, said = self.view(candles(), FakePhone(now=NOBITEX_NOW, ref=None))
        self.assertIsNone(market["tether"])
        self.assertIsNone(market["tether_pct"])
        self.assertIn("Nobitex has no reading near the reference reading's time", market["tether_refused"])
        self.assertIn("LENS: Tether: refused, Nobitex has no reading near", said)

    def test_no_reading_of_the_last_hour_is_no_tether_line(self):
        market, said = self.view(candles(), FakePhone(now=None, ref=NOBITEX_REF))
        self.assertIsNone(market["tether"])
        self.assertIn("Nobitex has no reading of the last hour", market["tether_refused"])

    def test_the_10_percent_band_between_its_own_two_ends(self):
        far = {"price": 3_300_000.0, "at": NOW - timedelta(minutes=3)}            # +13.9% on its own 2,896,000
        market, said = self.view(candles(), FakePhone(now=far, ref=NOBITEX_REF))
        self.assertIsNone(market["tether"])
        self.assertIn("more than 10% from its own 2,896,000", market["tether_refused"])
        near = {"price": 3_150_000.0, "at": NOW}                                  # +8.8%: inside
        market, _ = self.view(candles(), FakePhone(now=near, ref=NOBITEX_REF))
        self.assertEqual(market["tether"], 3_150_000.0)

    def test_without_a_reference_reading_there_is_no_reference_time_and_nobitex_is_not_asked(self):
        phone = FakePhone(now=NOBITEX_NOW, ref=NOBITEX_REF)
        market, _ = self.view(candles(), phone, reference=None)
        self.assertEqual(phone.asked, ["tick"])
        self.assertIsNone(market["tether"])

    def test_tgjus_daily_candles_are_not_needed_and_not_used(self):
        phone = FakePhone(now=NOBITEX_NOW, ref=NOBITEX_REF)
        market, _ = self.view(candles(rows=False, history=False), phone)
        self.assertEqual(market["tether"], 2_918_000.0)
        self.assertAlmostEqual(market["tether_pct"], (2_918_000 / 2_896_000 - 1) * 100)

    def test_nobitex_at_night_when_it_has_stopped_is_no_line_and_no_error(self):
        market, said = self.view(candles(), FakePhone(now=None, ref=NOBITEX_REF))
        self.assertIsNone(market["tether"])
        self.assertNotIn("Traceback", said)


class TheNodeAgreement(unittest.TestCase):
    def test_the_names_the_node_writes_are_the_names_production_reads(self):
        sys.path.insert(0, os.path.join("iran_node"))
        import inspect
        import node
        self.assertIn("USDTIRT", inspect.getsource(node.read_nobitex))
        self.assertIn('_reading("nobitex", "USDTIRT")', inspect.getsource(node.read_nobitex))
        self.assertEqual((pf.NOBITEX, pf.NOBITEX_INSTRUMENT), ("nobitex", "USDTIRT"))
        self.assertIn("lastTradePrice", inspect.getsource(node.read_nobitex), "`value` is the last trade, in rial")


if __name__ == "__main__":
    unittest.main()
