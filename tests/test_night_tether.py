"""NIGHT's Tether line (SP_D_HANDOFF.md 130.6, the owner, 2026-12-16): tonight's Tether is tgju's latest tick of the
evening, against tgju's own daily close of the reference day, and no line when either is missing. Since 2027-01-01 (130.21) that
holds when NIGHT has no reading of ours to read against ("tgju's close of ..."); under "our reading of ..." the tick is set
against the Tether last night's message read (tests/test_tether_change.py), passed here as `before`. Until then it was tgju's
latest daily candle against itself: the candle of tonight is not out at 21:00, so yesterday's close was set against
yesterday's close ("0.0%" every night, 2026-12-12 to 12-15). No network.

    python tests/test_night_tether.py
"""

import os
import sys
import unittest
from datetime import datetime

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from alerts import telegram_nightly   # noqa: E402
from analysis import lens                            # noqa: E402
from collector import tgju                           # noqa: E402

# 12-12 (Saturday) to 12-15 (Tuesday), the 21:00 run: tgju's Tether candles stop at 12-14 (tonight's is not out)
TGJU = {"geram18": [{"date": "2026-12-14", "close": 258_000_000.0}, {"date": "2026-12-13", "close": 257_000_000.0}],
        "ons": [{"date": "2026-12-14", "close": 3690.0}], "price_dollar_rl": [{"date": "2026-12-14", "close": 2_900_000.0}],
        "crypto-tether-irr": [{"date": "2026-12-14", "close": 2_948_000.0}, {"date": "2026-12-13", "close": 2_941_000.0},
                              {"date": "2026-12-12", "close": 2_930_000.0}],
        "tether_history": [{"date": "2026-12-12", "close": 2_930_000.0}, {"date": "2026-12-13", "close": 2_941_000.0},
                           {"date": "2026-12-14", "close": 2_948_000.0}]}
REFERENCE = {"day": "2026-12-14", "at": datetime(2026, 12, 14, 17, 30), "price": 258_000_000.0, "world": 3690.0,
             "usd": 2_900_000.0, "fair": 259_000_000.0, "index_gap": -1.0}
LIVE = 2_959_000.0


BEFORE = 2_948_000.0          # last night's Tether: what the message of 12-14 read


def now_view(live=LIVE, reference=REFERENCE, candles=TGJU, today="2026-12-15", before=BEFORE):
    return lens.market_now(258_500_000.0, 3700.0, 2_905_000.0, candles, today, reference, live,
                           tether_before={"price": before, "how": "the Tether last night's message read"} if before else None)


class TheTetherLine(unittest.TestCase):
    def test_tonight_is_the_live_tick_against_the_close_of_the_reference_day(self):
        m = now_view()
        self.assertEqual((m["ref_date"], m["tether"]), ("2026-12-14", LIVE))
        self.assertAlmostEqual(m["tether_pct"], (LIVE / 2_948_000.0 - 1) * 100)
        self.assertNotAlmostEqual(m["tether_pct"], 0.0, places=2, msg="yesterday's close against itself was exactly 0.0")
        self.assertTrue(m["tether_record"], "above every close before today")
        self.assertFalse(now_view(2_944_000.0)["tether_record"], "below 12-14's close: not the highest")

    def test_yesterdays_close_is_never_tonights_price(self):
        for none in (None, 0, 0.0):
            m = now_view(none)
            self.assertEqual((m["tether"], m["tether_pct"], m["tether_record"]), (None, None, False), repr(none))

    def test_no_close_for_the_reference_day_is_no_tether_not_an_older_close(self):
        no_day = dict(TGJU, **{"crypto-tether-irr": [c for c in TGJU["crypto-tether-irr"] if c["date"] != "2026-12-14"]})
        m = now_view(candles=no_day, reference=None)                    # tgju's close is the basis only without our reading
        self.assertEqual((m["tether"], m["tether_pct"]), (None, None), "12-13's close is not the reference's")
        self.assertIsNone(now_view(candles=dict(TGJU, **{"crypto-tether-irr": []}), reference=None)["tether"])

    def test_under_our_reading_the_close_is_not_needed_and_last_nights_tether_is(self):
        m = now_view(candles=dict(TGJU, **{"crypto-tether-irr": []}))
        self.assertEqual(m["tether"], LIVE)
        self.assertAlmostEqual(m["tether_pct"], (LIVE / BEFORE - 1) * 100)
        m = now_view(before=None)
        self.assertEqual((m["tether"], m["tether_pct"]), (None, None), "nothing kept: no line, not a change against a close")

    def test_the_record_is_judged_against_the_closes_before_today_only(self):
        history = TGJU["tether_history"] + [{"date": "2026-12-15", "close": 9_000_000.0}]   # today's own, if it ever came
        self.assertTrue(now_view(candles=dict(TGJU, tether_history=history))["tether_record"])
        self.assertFalse(now_view(candles=dict(TGJU, tether_history=TGJU["tether_history"] + [
            {"date": "2026-12-01", "close": 3_000_000.0}]))["tether_record"], "an earlier, higher close")

    def test_the_reference_day_is_the_one_now_is_read_against(self):
        m = now_view(reference=None)                    # no stored reading of ours: tgju's last close, 12-14 here
        self.assertEqual((m["ref_source"], m["ref_date"]), ("tgju", "2026-12-14"))
        self.assertAlmostEqual(m["tether_pct"], (LIVE / 2_948_000.0 - 1) * 100)

    def test_the_four_nights_12_12_to_12_15_as_the_phones_ticks_and_the_message_recorded_them(self):
        """Neon, read-only (2026-12-16): the last tick at 20:59:5x each night, and what NIGHT printed, which was the
        latest daily close, yesterday's, set against itself. Rial; the evidence gave Tomans."""
        closes = {"2026-12-11": 2_948_920.0, "2026-12-12": 2_932_800.0, "2026-12-13": 2_936_490.0, "2026-12-14": 2_901_900.0}
        nights = (("2026-12-12", "2026-12-11", 2_927_720.0), ("2026-12-13", "2026-12-12", 2_952_990.0),
                  ("2026-12-14", "2026-12-13", 2_915_080.0), ("2026-12-15", "2026-12-14", 2_911_210.0))
        for today, ref, live in nights:
            rows = [{"date": d, "close": c} for d, c in sorted(closes.items(), reverse=True) if d < today]
            candles = dict(TGJU, **{"crypto-tether-irr": rows, "tether_history": rows})
            m = lens.market_now(258_500_000.0, 3700.0, 2_905_000.0, candles, today, dict(REFERENCE, day=ref), live,
                                tether_before={"price": closes[ref]})
            printed = rows[0]["close"]                       # the old line: the latest close, against the close of `ref`
            self.assertEqual(rows[0]["date"], ref, today)
            self.assertNotEqual(live, printed, today)
            self.assertEqual(m["tether"], live, today)
            self.assertAlmostEqual(m["tether_pct"], (live / closes[ref] - 1) * 100)
            self.assertNotAlmostEqual(m["tether_pct"], 0.0, places=1, msg=today)
        self.assertEqual([round(lens.pct(live, closes[ref]), 2) for _, ref, live in nights], [-0.72, 0.69, -0.73, 0.32])

    def test_the_message_prints_the_line_with_its_change_or_nothing(self):
        text = "\n".join(telegram_nightly._now({"market": now_view(), "discount": None}))
        self.assertIn("Tether 295,900", text)
        self.assertIn("+0.4%", text)
        self.assertIn("the highest on record", text)
        text = "\n".join(telegram_nightly._now({"market": now_view(None), "discount": None}))
        self.assertNotIn("Tether", text)


def table(*rows):
    """tgju's table of today: each row a price cell and a Tehran time, newest first."""
    return {"data": [[f"<span>{price:,}</span>", clock] for price, clock in rows]}


NOW = datetime(2026, 12, 15, 17, 31)            # 21:01 Tehran


class TheLiveTick(unittest.TestCase):
    def test_the_latest_tick_of_the_evening(self):
        tick = tgju.parse_tick(table((2_959_000, "20:58:12"), (2_958_000, "20:40:00"), (2_950_000, "11:02:03")), NOW)
        self.assertEqual((tick["price"], tick["at"]), (2_959_000.0, datetime(2026, 12, 15, 17, 28, 12)))
        # newest wherever it stands in the table, not the first row
        self.assertEqual(tgju.parse_tick(table((2_950_000, "11:02:03"), (2_959_000, "20:58:12")), NOW)["price"], 2_959_000.0)

    def test_none_when_there_is_no_recent_tick(self):
        self.assertIsNone(tgju.parse_tick({"data": []}, NOW), "no tick")
        self.assertIsNone(tgju.parse_tick({}, NOW))
        self.assertIsNone(tgju.parse_tick(table((2_950_000, "19:30:00")), NOW), "an hour and a half old")
        self.assertIsNone(tgju.parse_tick(table((2_950_000, "23:30:00")), NOW), "tonight's time of day is still ahead: yesterday's")
        self.assertIsNone(tgju.parse_tick({"data": [["x", "ab:cd"], ["<b>-</b>", "20:59:00"], [], None]}, NOW), "unreadable rows")
        edge = tgju.parse_tick(table((2_950_000, "20:01:30")), NOW)
        self.assertEqual(edge["price"], 2_950_000.0, "59.5 minutes old: still tonight's")

    def test_the_fetch_asks_for_a_copy_of_its_own_and_fails_loudly(self):
        seen = []

        class Reply:
            def raise_for_status(self):
                pass

            def json(self):
                return table((2_959_000, "20:58:12"))

        real = tgju.requests.get
        try:
            tgju.requests.get = lambda url, **kw: (seen.append((url, kw)), Reply())[1]
            tick = tgju.fetch_live_tick("crypto-tether-irr", NOW)
            self.assertEqual(tick["price"], 2_959_000.0)
            url, kw = seen[0]
            self.assertTrue(url.endswith("/today-table-data/crypto-tether-irr"))
            self.assertIn("_", kw["params"], "a unique parameter: tgju's caches have served stale lists")
            tgju.requests.get = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("down"))
            with self.assertRaises(ConnectionError):
                tgju.fetch_live_tick("crypto-tether-irr", NOW)
        finally:
            tgju.requests.get = real

    def test_the_view_says_no_tether_when_the_tick_cannot_be_read(self):
        seed_view = lens.build_view({}, 3700.0, 2_905_000.0, datetime(2026, 12, 15, 17, 31),
                                    fetch_candles=lambda: TGJU, fetch_odds=lambda now: [], news=lambda: (None, 0),
                                    reference=REFERENCE, fetch_tether=lambda: LIVE,
                                    previous_tether={"day": "2026-12-14", "price": BEFORE, "src": "tgju"})
        self.assertEqual(seed_view["market"]["tether"], LIVE)
        real = tgju.requests.get
        try:
            tgju.requests.get = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("down"))
            view = lens.build_view({}, 3700.0, 2_905_000.0, datetime(2026, 12, 15, 17, 31), fetch_candles=lambda: TGJU,
                                   fetch_odds=lambda now: [], news=lambda: (None, 0), reference=REFERENCE)
        finally:
            tgju.requests.get = real
        self.assertEqual((view["market"]["tether"], view["market"]["tether_pct"]), (None, None))


if __name__ == "__main__":
    unittest.main()
