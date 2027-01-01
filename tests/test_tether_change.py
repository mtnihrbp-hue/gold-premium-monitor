"""NIGHT's Tether change is tonight's Tether against the Tether read last night (analysis/lens.py; SP_D_HANDOFF.md 130.21).
The header says "our reading of <yesterday>, 21:01"; the change was tgju's tick against tgju's daily close, and said +0.5,
+0.9, +0.9% on 12-29, 12-30 and 12-31 where the night before's message gave +1.18, +0.50, +1.73%. The figures below have the
shape of 12-29 (tick 2,950,000; the close +0.5% under it; last night's +1.18% under it). No network, no database.

    python tests/test_tether_change.py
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

from alerts import telegram_nightly as tn  # noqa: E402
from analysis import lens  # noqa: E402
from test_nobitex_tether import NOW, NOBITEX_NOW, REFERENCE, REFERENCE_AT, FakePhone  # noqa: E402
from test_phone_fallback import DAY, MARKETS, candles, refused  # noqa: E402

TICK = 2_950_000.0
CLOSE = 2_935_300.0                                   # tgju's daily close of the reference day: the tick is +0.50% on it
LAST_NIGHT = 2_915_600.0                              # last night's Tether: the tick is +1.18% on it
KEPT = {"day": DAY, "price": LAST_NIGHT, "src": "tgju"}


def view(previous=None, phone=None, tick=TICK, reference=REFERENCE, candles_=None, tether_raises=False):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        v = lens.build_view(MARKETS, 3_590.0, 2_895_000.0, NOW, fetch_candles=lambda: candles_ or candles(close_of_day=CLOSE),
                            fetch_odds=lambda now: [], news=lambda: (None, 0),
                            fetch_tether=refused if tether_raises else (lambda: tick), reference=reference, phone=phone,
                            previous_tether=previous)
    return v, out.getvalue()


class TheChange(unittest.TestCase):
    def test_it_is_against_last_nights_tether_not_tgjus_close(self):
        v, said = view(KEPT)
        m = v["market"]
        self.assertAlmostEqual(m["tether_pct"], (TICK / LAST_NIGHT - 1) * 100)
        self.assertAlmostEqual(m["tether_pct"], 1.18, places=2)
        self.assertNotAlmostEqual(m["tether_pct"], (TICK / CLOSE - 1) * 100, places=1, msg="the old basis: +0.50%")
        self.assertIn("LENS: Tether: tick from tgju against 2,915,600, the Tether last night's message read", said)

    def test_the_header_and_the_change_now_say_the_same_thing(self):
        v, _ = view(KEPT)
        text = "\n".join(tn._now(dict(v, discount=None)))
        self.assertIn("NOW</b> vs our reading of ", text)
        self.assertIn(f"Tether {TICK / 10:,.0f}: +1.2%", text)
        self.assertNotIn("+0.5%", text)

    def test_a_tether_kept_on_another_day_is_not_last_nights(self):
        v, said = view(dict(KEPT, day="2026-12-19"))
        self.assertIsNone(v["market"]["tether"])
        self.assertIsNone(v["market"]["tether_pct"])
        self.assertIn("no tgju Tether of last night's reading to compare with", said)

    def test_a_tether_of_another_source_is_not_last_nights(self):
        v, _ = view(dict(KEPT, src="nobitex"))
        self.assertIsNone(v["market"]["tether"])

    def test_nothing_kept_and_the_phone_has_its_tick_of_the_reference_time(self):
        then = {"price": LAST_NIGHT, "at": REFERENCE_AT - timedelta(minutes=2)}
        phone = FakePhone(tick=then)
        v, said = view(None, phone)
        self.assertAlmostEqual(v["market"]["tether_pct"], (TICK / LAST_NIGHT - 1) * 100)
        self.assertEqual(phone.asked, ["tick"])
        self.assertIn("the phone's tgju tick of 17:29Z, the reference reading's time", said)

    def test_the_first_night_after_the_merge_with_no_phone_has_no_tether_line_and_no_change(self):
        v, _ = view(None, None)
        self.assertIsNone(v["market"]["tether"])
        text = "\n".join(tn._now(dict(v, discount=None)))
        self.assertNotIn("Tether", text)
        self.assertNotIn("the last close not read", text, "no change is printed under the header it does not match")

    def test_a_tick_more_than_10_percent_from_last_night_is_refused(self):
        v, said = view(KEPT, tick=3_300_000.0)
        self.assertIsNone(v["market"]["tether"])
        self.assertIn("more than 10% from last night's 2,915,600", said)

    def test_the_highest_on_record_is_still_tgjus_history(self):
        high = candles(close_of_day=CLOSE)
        high["tether_history"].append({"date": "2026-12-01", "close": 2_960_000})
        v, _ = view(KEPT, tick=2_990_000.0, candles_=high)
        self.assertTrue(v["market"]["tether_record"])
        v, _ = view(KEPT, candles_=high)
        self.assertFalse(v["market"]["tether_record"])


class TheNobitexSource(unittest.TestCase):
    def test_nobitex_kept_last_night_is_the_other_end_and_the_phone_is_not_asked_for_it(self):
        phone = FakePhone(now=NOBITEX_NOW)
        v, said = view(dict(KEPT, src="nobitex", price=2_896_000.0), phone, tether_raises=True)
        self.assertAlmostEqual(v["market"]["tether_pct"], (NOBITEX_NOW["price"] / 2_896_000 - 1) * 100)
        self.assertEqual(phone.asked, ["tick", "nobitex now"])
        self.assertEqual(v["tether_state"]["src"], "nobitex")

    def test_a_tgju_tether_kept_is_not_the_other_end_of_nobitex(self):
        phone = FakePhone(now=NOBITEX_NOW, ref=None)
        v, _ = view(KEPT, phone, tether_raises=True)
        self.assertIsNone(v["market"]["tether"])
        self.assertEqual(phone.asked, ["tick", "nobitex now", "nobitex at 17:31"], "so the phone's Nobitex at that time is asked")


class TheKeptReading(unittest.TestCase):
    def test_tonights_reading_is_kept_even_when_no_change_could_be_printed(self):
        v, _ = view(None, None)
        self.assertEqual(v["tether_state"], {"day": "2026-12-22", "price": TICK, "src": "tgju"})
        self.assertIsNone(v["market"]["tether"])

    def test_no_tether_tonight_keeps_nothing(self):
        v, _ = view(KEPT, None, tether_raises=True)
        self.assertIsNone(v["tether_state"])

    def test_the_kept_reading_of_one_night_is_the_comparison_of_the_next(self):
        first, _ = view(None, None)
        reference = dict(REFERENCE, day="2026-12-22")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            second = lens.build_view(MARKETS, 3_590.0, 2_895_000.0, NOW + timedelta(days=1),
                                     fetch_candles=lambda: candles(close_of_day=CLOSE), fetch_odds=lambda now: [],
                                     news=lambda: (None, 0), fetch_tether=lambda: TICK * 1.01, reference=reference,
                                     previous_tether=first["tether_state"])
        self.assertAlmostEqual(second["market"]["tether_pct"], 1.0)


class TheOldPathStays(unittest.TestCase):
    def test_without_a_reading_the_header_names_tgjus_close_and_so_does_the_change(self):
        v, _ = view(KEPT, None, reference=None)
        m = v["market"]
        self.assertEqual(m["ref_source"], "tgju")
        self.assertAlmostEqual(m["tether_pct"], (TICK / CLOSE - 1) * 100)
        self.assertIn("tgju's close of", "\n".join(tn._now(dict(v, discount=None))))


class TheNightOf0101(unittest.TestCase):
    """2027-01-01's NIGHT printed Tether 301,496 at -0.2%; last night's message read 303,666: -0.7%."""
    TICK, LAST, CLOSE = 3_014_960.0, 3_036_660.0, 3_021_000.0

    def test_the_change_is_against_last_nights_message(self):
        kept = {"day": DAY, "price": self.LAST, "src": "tgju"}
        v, _ = view(kept, tick=self.TICK, candles_=candles(close_of_day=self.CLOSE))
        self.assertAlmostEqual(v["market"]["tether_pct"], -0.71, places=2)
        self.assertNotAlmostEqual(v["market"]["tether_pct"], (self.TICK / self.CLOSE - 1) * 100, places=1, msg="the old -0.2%")
        self.assertIn("Tether 301,496: −0.7%", "\n".join(tn._now(dict(v, discount=None))))


class TheTwoNightsKept(unittest.TestCase):
    def test_a_pull_after_nights_message_reads_last_nights_from_the_older_of_the_two(self):
        tonight = {"day": "2026-12-22", "price": 3_000_000.0, "src": "tgju"}      # kept by tonight's NIGHT
        last = {"day": DAY, "price": LAST_NIGHT, "src": "tgju"}                   # kept the night before
        v, _ = view([tonight, last])
        self.assertAlmostEqual(v["market"]["tether_pct"], (TICK / LAST_NIGHT - 1) * 100)
        v, _ = view([tonight])
        self.assertIsNone(v["market"]["tether"], "with only tonight's kept, and no phone, there is no line")

    def test_the_lookup_takes_a_single_reading_a_list_or_nothing(self):
        ref = {"day": DAY}
        one = {"day": DAY, "price": 5.0, "src": "tgju"}
        self.assertEqual(lens.kept_tether(one, ref, "tgju")["price"], 5.0)
        self.assertEqual(lens.kept_tether([None, one], ref, "tgju")["price"], 5.0)
        self.assertIsNone(lens.kept_tether([None, None], ref, "tgju"))
        self.assertIsNone(lens.kept_tether(None, ref, "tgju"))
        self.assertIsNone(lens.kept_tether([dict(one, price="x")], ref, "tgju"))

    def test_the_night_keeps_tonights_and_the_one_before_in_state(self):
        with open(os.path.join("src", "main.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('state["lens"]["tether_prev"] = kept["tether"]', src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
