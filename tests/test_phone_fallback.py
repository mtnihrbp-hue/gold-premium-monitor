"""The phone as production's fallback for tgju's Tether and etfbaz (src/analysis/phone_fallback.py, analysis/lens.py,
main._collect_room_inputs; SP_D_HANDOFF.md 130.11, the owner, 2026-12-22). Every path: the phone is asked only when the
runner's own read failed, a stale or far-off phone value is refused, the reads take the columns they use, and each use is
printed. An in-memory database and no network.

    python tests/test_phone_fallback.py
"""

import contextlib
import io
import os
import sys
import unittest
from datetime import date, datetime, timedelta

sys.path.insert(0, "src")
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from sqlalchemy import event  # noqa: E402

import main  # noqa: E402
from analysis import lens  # noqa: E402
from analysis import phone_fallback as pf  # noqa: E402
from database.connection import Base, get_session, init_db  # noqa: E402
from database.models import IranNodeReading, MarketDailyCandle  # noqa: E402

NOW = datetime(2026, 12, 22, 17, 30, 0)          # 21:00 Tehran, Tuesday
DAY = "2026-12-21"                               # the reference day
MARKETS = {"wallgold": {"status": "OK", "price": 250_000_000.0}}


def node_row(source, instrument, value, observed, detail=None, payload=None):
    return IranNodeReading(node="s10", source=source, instrument=instrument, observed_at=observed, value=value,
                           status="OK", detail=detail, payload=payload)


class Db(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.session = get_session()
        self.statements = []
        self.hook = lambda conn, cursor, statement, *a: self.statements.append(statement)
        event.listen(self.session.get_bind(), "before_cursor_execute", self.hook)

    def tearDown(self):
        event.remove(self.session.get_bind(), "before_cursor_execute", self.hook)
        for table in reversed(Base.metadata.sorted_tables):
            self.session.execute(table.delete())
        self.session.commit()
        self.session.close()

    def add(self, *rows):
        self.session.add_all(rows)
        self.session.commit()


class TheTick(Db):
    def phone(self):
        return pf.Phone(get_session)

    def test_a_tick_of_the_last_hour_is_the_phones_tick(self):
        self.add(node_row("tgju_live", pf.TETHER, 2_911_210, NOW - timedelta(minutes=2), (NOW - timedelta(minutes=3)).isoformat()),
                 node_row("tgju_live", pf.TETHER, 2_900_000, NOW - timedelta(minutes=20), (NOW - timedelta(minutes=21)).isoformat()))
        got = self.phone().tether_tick(NOW)
        self.assertEqual(got["price"], 2_911_210.0)
        self.assertEqual(got["at"], NOW - timedelta(minutes=3))

    def test_a_tick_older_than_60_minutes_is_not_tonights_price(self):
        self.add(node_row("tgju_live", pf.TETHER, 2_911_210, NOW - timedelta(minutes=5), (NOW - timedelta(minutes=61)).isoformat()))
        self.assertIsNone(self.phone().tether_tick(NOW))

    def test_a_tick_ahead_of_the_clock_and_a_broken_time_are_refused(self):
        self.add(node_row("tgju_live", pf.TETHER, 2_911_210, NOW, (NOW + timedelta(minutes=10)).isoformat()),
                 node_row("tgju_live", pf.TETHER, 2_911_210, NOW, "not a time"))
        self.assertIsNone(self.phone().tether_tick(NOW))

    def test_no_row_says_none_and_never_raises(self):
        self.assertIsNone(self.phone().tether_tick(NOW))
        self.assertIsNone(pf.Phone(lambda: (_ for _ in ()).throw(RuntimeError("Neon out of reach"))).tether_tick(NOW))
        self.assertIsNone(pf.Phone(lambda: None).tether_close(date(2026, 12, 21)))

    def test_the_day_close_is_the_last_tick_of_the_phones_row_and_the_payload_is_not_read(self):
        self.add(node_row("tgju_ticks", pf.TETHER, 2_936_490, datetime(2026, 12, 21, 20, 10), "2026-12-21, 603 ticks",
                          {"t": [1, 2], "p": [2_900_000, 2_936_490]}),
                 node_row("tgju_ticks", pf.TETHER, 2_901_900, datetime(2026, 12, 20, 20, 10), "2026-12-20, 590 ticks"))
        self.statements.clear()
        self.assertEqual(self.phone().tether_close(date(2026, 12, 21)), 2_936_490.0)
        self.assertEqual(self.phone().tether_close(date(2026, 12, 19)), None, "a day the phone did not save")
        reads = [s for s in self.statements if "iran_node_readings" in s]
        self.assertTrue(reads)
        for statement in reads:
            self.assertNotIn("payload", statement, "the day's every tick is not read (Neon's 5 GB cap)")
        self.statements.clear()
        self.phone().tether_tick(NOW)
        for statement in [s for s in self.statements if "iran_node_readings" in s]:
            self.assertNotIn("payload", statement)


class TheRoomInputs(Db):
    def candle(self, name, day, close):
        self.session.add(MarketDailyCandle(source="etfbaz", instrument=name, trade_date=day, open=close, high=close, low=close,
                                           close=close, unit="IRR", collected_at=NOW))
        self.session.commit()

    def test_a_value_within_ten_percent_of_the_last_close_is_kept_and_a_far_one_refused(self):
        self.add(node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_911_000, NOW - timedelta(minutes=10)),
                 node_row("etfbaz", "ETFBAZ_TEDPIX", 12_000_000, NOW - timedelta(minutes=10)))
        self.candle("ETFBAZ_USDT_IRR", date(2026, 12, 20), 2_800_000)         # +4%
        self.candle("ETFBAZ_TEDPIX", date(2026, 12, 20), 10_400_000)          # +15%
        kept, refused, unchecked = pf.Phone(get_session).etfbaz_today(NOW, ["ETFBAZ_USDT_IRR", "ETFBAZ_TEDPIX"], date(2026, 12, 22))
        self.assertEqual(kept, {"ETFBAZ_USDT_IRR": 2_911_000.0})
        self.assertEqual(refused, {"ETFBAZ_TEDPIX": (12_000_000.0, 10_400_000.0)})
        self.assertEqual(unchecked, [])

    def test_a_series_without_a_recent_close_is_kept_and_said_unjudged(self):
        self.add(node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_911_000, NOW - timedelta(minutes=10)),
                 node_row("etfbaz", "ETFBAZ_USD_IRR", 2_895_000, NOW - timedelta(minutes=10)))
        self.candle("ETFBAZ_USDT_IRR", date(2026, 11, 9), 2_000_000)           # idle since 11-09: it cannot judge
        kept, refused, unchecked = pf.Phone(get_session).etfbaz_today(NOW, ["ETFBAZ_USDT_IRR", "ETFBAZ_USD_IRR"], date(2026, 12, 22))
        self.assertEqual(set(kept), {"ETFBAZ_USDT_IRR", "ETFBAZ_USD_IRR"})
        self.assertEqual(refused, {})
        self.assertEqual(sorted(unchecked), ["ETFBAZ_USDT_IRR", "ETFBAZ_USD_IRR"])

    def test_only_rows_of_the_last_hour_and_the_latest_of_each_are_used(self):
        self.add(node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_000_000, NOW - timedelta(minutes=90)),
                 node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_900_000, NOW - timedelta(minutes=30)),
                 node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_911_000, NOW - timedelta(minutes=5)))
        kept, _, _ = pf.Phone(get_session).etfbaz_today(NOW, ["ETFBAZ_USDT_IRR"], date(2026, 12, 22))
        self.assertEqual(kept, {"ETFBAZ_USDT_IRR": 2_911_000.0})


class TheRoomInputsRun(Db):
    """main._collect_room_inputs at 21:05 Tehran: the phone only when the runner's etfbaz read failed."""

    def setUp(self):
        super().setUp()
        from collector import etfbaz, tablokhani
        self.etfbaz, self.tablokhani = etfbaz.collect, tablokhani.collect
        tablokhani.collect = lambda: {"afran_close": None, "tedpix": None, "tse_state": None, "errors": [], "flows": {}}
        self.runner = {"errors": []}
        etfbaz.collect = lambda: dict(self.runner, errors=list(self.runner["errors"]))
        self.get_session = main.get_session
        main.get_session = lambda: get_session()

    def tearDown(self):
        from collector import etfbaz, tablokhani
        etfbaz.collect, tablokhani.collect = self.etfbaz, self.tablokhani
        main.get_session = self.get_session
        super().tearDown()

    def run_inputs(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main._collect_room_inputs(NOW + timedelta(minutes=5))
        self.session.expire_all()
        stored = {r.instrument: float(r.close) for r in self.session.query(MarketDailyCandle).filter(MarketDailyCandle.source == "etfbaz")}
        return stored, out.getvalue()

    def test_the_runner_failing_the_phones_rows_fill_the_room_inputs(self):
        self.runner = {"errors": ["landing: HTTPError"]}
        self.add(node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_911_000, NOW - timedelta(minutes=2)),
                 node_row("etfbaz", "ETFBAZ_TEDPIX", 10_419_889.2, NOW - timedelta(minutes=2)))
        stored, said = self.run_inputs()
        self.assertEqual(stored, {"ETFBAZ_USDT_IRR": 2_911_000.0, "ETFBAZ_TEDPIX": 10_419_889.2})
        self.assertIn("etfbaz not read by the runner; from the phone: ", said)
        self.assertIn("ETFBAZ_USDT_IRR 2,911,000", said)

    def test_the_runner_reading_the_phone_is_not_asked(self):
        self.runner = {"errors": [], "ETFBAZ_USDT_IRR": 2_920_000.0}
        self.add(node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_911_000, NOW - timedelta(minutes=2)))
        stored, said = self.run_inputs()
        self.assertEqual(stored, {"ETFBAZ_USDT_IRR": 2_920_000.0})
        self.assertNotIn("the phone", said)

    def test_the_runner_failing_the_phone_fills_only_what_the_runner_did_not_read(self):
        self.runner = {"errors": ["landing: partial"], "ETFBAZ_USDT_IRR": 2_920_000.0}
        self.add(node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_911_000, NOW - timedelta(minutes=2)),
                 node_row("etfbaz", "ETFBAZ_TEDPIX", 10_419_889.2, NOW - timedelta(minutes=2)))
        stored, _ = self.run_inputs()
        self.assertEqual(stored, {"ETFBAZ_USDT_IRR": 2_920_000.0, "ETFBAZ_TEDPIX": 10_419_889.2})

    def test_a_phone_value_far_from_the_last_close_is_refused_and_said(self):
        self.runner = {"errors": ["landing: HTTPError"]}
        self.session.add(MarketDailyCandle(source="etfbaz", instrument="ETFBAZ_TEDPIX", trade_date=date(2026, 12, 21),
                                           open=9_000_000, high=9_000_000, low=9_000_000, close=9_000_000, unit="POINTS",
                                           collected_at=NOW))
        self.session.commit()
        self.add(node_row("etfbaz", "ETFBAZ_TEDPIX", 10_419_889.2, NOW - timedelta(minutes=2)))
        stored, said = self.run_inputs()
        self.assertEqual(stored, {"ETFBAZ_TEDPIX": 9_000_000.0}, "nothing new stored: the refused value never entered")
        self.assertIn("refused, more than 10% from the last close: ETFBAZ_TEDPIX 10,419,889 (was 9,000,000)", said)

    def test_no_phone_row_of_the_last_hour_means_nothing_is_stored(self):
        self.runner = {"errors": ["landing: HTTPError"]}
        self.add(node_row("etfbaz", "ETFBAZ_USDT_IRR", 2_911_000, NOW - timedelta(minutes=95)))
        stored, said = self.run_inputs()
        self.assertEqual(stored, {})
        self.assertIn("from the phone: nothing", said)


def candles(close_of_day=2_936_490, history=True, rows=True):
    """tgju's candles as lens.build_view reads them: Tuesday 12-22 is tonight, 12-21 the reference day."""
    out = {"geram18": [{"date": DAY, "close": 249_000_000.0}], "ons": [{"date": DAY, "close": 3_580.0}],
           "price_dollar_rl": [{"date": DAY, "close": 2_890_000.0}]}
    if rows:
        out["crypto-tether-irr"] = [{"date": DAY, "close": close_of_day}, {"date": "2026-12-20", "close": 2_901_900}]
    if history:
        out["tether_history"] = [{"date": f"2026-{m:02d}-{d:02d}", "close": 2_880_000 + i * 1000}
                                 for i, (m, d) in enumerate([(11, 1), (11, 2), (12, 20), (12, 21)])]
    return out


class FakePhone:
    def __init__(self, tick=None, close=None):
        self.tick, self.close, self.asked = tick, close, []

    def tether_tick(self, now):
        self.asked.append("tick")
        return self.tick

    def tether_close(self, day):
        self.asked.append(f"close {day}")
        return self.close


def refused(*a, **k):
    raise RuntimeError("HTTPError")


class TheNightView(unittest.TestCase):
    def view(self, candles_, tether=2_911_210.0, phone=None, tether_raises=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            view = lens.build_view(MARKETS, 3_590.0, 2_895_000.0, datetime(2026, 12, 22, 17, 30), fetch_candles=lambda: candles_,
                                   fetch_odds=lambda now: [], news=lambda: (None, 0),
                                   fetch_tether=refused if tether_raises else (lambda: tether), phone=phone)
        return view["market"], out.getvalue()

    def test_tgjus_own_reads_working_the_phone_is_not_asked(self):
        phone = FakePhone(tick=2_900_000.0, close=2_800_000.0)
        market, said = self.view(candles(), phone=phone)
        self.assertEqual(phone.asked, [])
        self.assertEqual(market["tether"], 2_911_210.0)
        self.assertEqual(market["tether_from"], f"tick from tgju, close of {DAY} from tgju")

    def test_the_tick_refused_the_phones_tick_is_used_and_said(self):
        phone = FakePhone(tick={"price": 2_915_080.0, "at": datetime(2026, 12, 22, 17, 29, 58)})
        market, said = self.view(candles(), tether_raises=True, phone=phone)
        self.assertEqual(market["tether"], 2_915_080.0)
        self.assertEqual(market["tether_from"], f"tick from the phone, close of {DAY} from tgju")
        self.assertAlmostEqual(market["tether_pct"], (2_915_080 / 2_936_490 - 1) * 100)
        self.assertIn("LENS: the phone's Tether tick 2,915,080 at 17:29Z", said)
        self.assertIn("LENS: Tether: tick from the phone", said)

    def test_the_daily_candle_refused_the_phones_last_tick_of_the_day_is_the_close(self):
        phone = FakePhone(close=2_936_490.0)
        market, said = self.view(candles(rows=False), phone=phone)
        self.assertEqual(phone.asked, [f"close {DAY}"])
        self.assertEqual(market["tether"], 2_911_210.0)
        self.assertAlmostEqual(market["tether_pct"], (2_911_210 / 2_936_490 - 1) * 100)
        self.assertEqual(market["tether_from"], f"tick from tgju, close of {DAY} from the phone")

    def test_both_ends_from_the_phone(self):
        phone = FakePhone(tick={"price": 2_911_210.0, "at": datetime(2026, 12, 22, 17, 29, 0)}, close=2_936_490.0)
        market, _ = self.view(candles(rows=False), tether_raises=True, phone=phone)
        self.assertEqual(market["tether_from"], f"tick from the phone, close of {DAY} from the phone")
        self.assertEqual(market["tether"], 2_911_210.0)

    def test_the_close_is_asked_only_when_there_is_a_tick(self):
        phone = FakePhone(tick=None, close=2_936_490.0)
        market, _ = self.view(candles(rows=False), tether=None, phone=phone)
        self.assertEqual(phone.asked, [])
        self.assertIsNone(market["tether"])

    def test_the_phone_tick_far_from_the_close_is_refused_with_no_line(self):
        phone = FakePhone(tick={"price": 3_400_000.0, "at": datetime(2026, 12, 22, 17, 29, 0)})       # +15.8%
        market, said = self.view(candles(), tether_raises=True, phone=phone)
        self.assertIsNone(market["tether"])
        self.assertIsNone(market["tether_pct"])
        self.assertIn("more than 10% from the close", market["tether_refused"])
        self.assertIn("LENS: Tether: refused", said)

    def test_the_phone_close_far_from_tgjus_last_close_is_refused(self):
        phone = FakePhone(close=2_000_000.0)
        market, _ = self.view(candles(rows=False), tether=1_950_000.0, phone=phone)          # tick agrees with the close, not tgju
        self.assertIsNone(market["tether"])
        self.assertIn("more than 10% from tgju's last", market["tether_refused"])

    def test_the_phone_having_nothing_there_is_no_tether_line(self):
        market, said = self.view(candles(), tether_raises=True, phone=FakePhone())
        self.assertIsNone(market["tether"])
        self.assertIn("the phone has no Tether tick of the last hour", said)
        market, _ = self.view(candles(), tether_raises=True, phone=None)
        self.assertIsNone(market["tether"], "without a phone: no line, as before")

    def test_the_history_refused_the_highest_on_record_is_dropped_never_judged_on_part(self):
        phone = FakePhone(close=2_500_000.0)
        market, _ = self.view(candles(history=False, rows=False), tether=2_600_000.0, phone=phone)
        self.assertEqual(market["tether"], 2_600_000.0)
        self.assertFalse(market["tether_record"])
        market, _ = self.view(candles(history=True), tether=9_000_000.0)                   # tgju's own read: judged as before
        self.assertTrue(market["tether_record"])


class ThePhoneAndProductionAgree(unittest.TestCase):
    """The node writes what production reads: one name for each source, instrument and unit."""

    def test_the_names_the_node_writes_are_the_names_production_reads(self):
        sys.path.insert(0, os.path.join("iran_node"))
        import node
        self.assertEqual((node.LIVE_SOURCE, node.LIVE_INSTRUMENT), ("tgju_live", pf.TETHER))
        from collector import etfbaz
        self.assertEqual(set(etfbaz.SYMBOLS.values()), {n for n in main.ROOM_INPUTS if n.startswith("ETFBAZ_")},
                         "the node's rows carry the room inputs' own names")
        self.assertEqual(pf.TICK_MAX_AGE_MINUTES, 60)

    def test_the_ticks_table_is_the_one_the_node_saves_under(self):
        import inspect
        sys.path.insert(0, os.path.join("iran_node"))
        import node
        self.assertIn('"source": "tgju_ticks"', inspect.getsource(node.save_ticks))
        from database import repository
        self.assertIn('"tgju_ticks"', inspect.getsource(repository.get_node_ticks_close))
        self.assertIn(pf.TETHER, node.TICK_SYMBOLS)


if __name__ == "__main__":
    unittest.main()
