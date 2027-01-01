"""The ceasefire's odds (collector/polymarket.py; SP_D_HANDOFF.md 130.21): NIGHT printed "No market priced the ceasefire tonight"
on all 21 stored nights from 12-11 while the markets were open, because the wording had changed ("effective", a year) and the
list call got 100 of the 300 it asked for. The cases here are the real markets of 2027-01-01 (tests/fixtures/
polymarket_20270101.json, slimmed to the fields the reader uses). No network.

    python tests/test_polymarket.py
"""

import contextlib
import io
import json
import os
import sys
import unittest
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import collector.polymarket as pm  # noqa: E402

with open(os.path.join(HERE, "fixtures", "polymarket_20270101.json"), encoding="utf-8") as f:
    FIX = json.load(f)
TODAY = date(2027, 1, 1)
NOW = datetime(2027, 1, 1, 17, 30)


def market(question, end="2027-01-03T04:59:00Z", prices='["0.8", "0.2"]', **more):
    return dict({"id": question, "question": question, "endDate": end, "outcomes": '["Yes", "No"]', "outcomePrices": prices,
                 "volume": "1000", "active": True, "closed": False, "acceptingOrders": True}, **more)


class Reply:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def api(search=None, listing=None, search_fails=False, list_fails=False):
    """A `requests.get` with the two routes: the search's events, and the list's pages."""
    calls = []

    def get(url, params=None, **kw):
        calls.append(url)
        if url == pm.SEARCH:
            if search_fails:
                raise ConnectionError("down")
            return Reply({"events": search if search is not None else FIX["search_events"]})
        if list_fails:
            raise ConnectionError("down")
        return Reply(listing if listing is not None else FIX["list_page_1"] if params["offset"] == 0 else [])
    get.calls = calls
    return get


def run(get, now=NOW):
    real = pm.requests.get
    pm.requests.get = get
    try:
        with io.StringIO() as out, contextlib.redirect_stdout(out):
            got = pm.read(now)
            return got, out.getvalue()
    finally:
        pm.requests.get = real


class TheWording(unittest.TestCase):
    def test_the_wording_of_the_day_is_read_with_its_year(self):
        got = pm.parse([market("US x Iran effective ceasefire continues through January 2, 2027?", "2027-01-03T04:59:00Z")], TODAY)
        self.assertEqual([(d, y) for d, y, _ in got], [(date(2027, 1, 2), 0.8)])

    def test_the_old_wording_stays_readable_its_year_from_the_markets_end(self):
        got = pm.parse([market("US x Iran ceasefire continues through November 8?", "2026-11-09T00:00:00Z")], date(2026, 10, 31))
        self.assertEqual([d for d, _, _ in got], [date(2026, 11, 8)])

    def test_the_year_fits_the_end_not_the_end_years_december(self):
        """December 31, 2026 ends on 2027-01-01 UTC: the year of the end date would make it December 31, 2027."""
        got = pm.parse([market("US x Iran ceasefire continues through December 31?", "2027-01-01T04:59:00Z")], date(2026, 12, 20))
        self.assertEqual([d for d, _, _ in got], [date(2026, 12, 31)])

    def test_israels_market_is_never_mixed_in(self):
        got, unparsed, _ = pm.classify([market("Israel x Iran ceasefire continues through January 2, 2027?", "2027-01-03T04:59:00Z")], TODAY)
        self.assertEqual((got, unparsed), ([], []), "not a ladder row and not an unparsed one: it is another market")

    def test_a_us_cuba_ceasefire_is_not_ours(self):
        self.assertEqual(pm.classify([market("US x Cuba effective ceasefire continues through January 8, 2027?")], TODAY), ([], [], 0))

    def test_a_market_that_is_closed_waiting_or_past_is_not_on_the_ladder(self):
        q = "US x Iran effective ceasefire continues through {}?"
        rows = [market(q.format("January 2, 2027"), closed=True), market(q.format("January 3, 2027"), active=False),
                market(q.format("January 4, 2027"), acceptingOrders=False), market(q.format("January 8, 2027")),
                market(q.format("December 31, 2026"), "2027-01-01T04:59:00Z")]
        got, unparsed, ended = pm.classify(rows, TODAY)
        self.assertEqual(([d for d, _, _ in got], unparsed, ended), ([date(2027, 1, 8)], [], 1))

    def test_yes_is_the_outcome_named_yes_whatever_its_place(self):
        got = pm.parse([market("US x Iran effective ceasefire continues through January 8, 2027?", outcomes='["No", "Yes"]',
                               prices='["0.3", "0.7"]')], TODAY)
        self.assertEqual(got[0][1], 0.7)

    def test_one_date_in_two_events_keeps_the_busier_market(self):
        q = "US x Iran effective ceasefire continues through January 8, 2027?"
        got = pm.parse([market(q, prices='["0.5", "0.5"]', volume="10", id="a"), market(q, prices='["0.6", "0.4"]', volume="900", id="b")], TODAY)
        self.assertEqual(got, [(date(2027, 1, 8), 0.6, 900.0)])


class TheRealDay(unittest.TestCase):
    def test_the_search_gives_the_whole_ladder(self):
        got, log = run(api())
        self.assertEqual((got["state"], got["via"]), ("ok", "search"))
        self.assertEqual([d for d, _, _ in got["odds"]],
                         [date(2027, 1, 2), date(2027, 1, 3), date(2027, 1, 4), date(2027, 1, 8), date(2027, 1, 15), date(2027, 1, 31),
                          date(2027, 2, 28), date(2027, 3, 31)])
        self.assertEqual(round(got["odds"][0][1], 3), 0.88)
        self.assertEqual(got["unparsed"], [])
        self.assertIn("read by search", log)
        self.assertNotIn("UNPARSED", log)

    def test_the_search_holds_dates_the_list_of_100_does_not(self):
        listed = pm.parse(FIX["list_page_1"], TODAY)
        self.assertEqual([d for d, _, _ in listed], [date(2027, 1, 2)], "the old route: the busiest date, the rest missed")
        self.assertGreater(len(run(api())[0]["odds"]), 4)

    def test_nothing_of_israels_is_in_the_ladder(self):
        got, _ = run(api())
        self.assertTrue(any("Israel" in m["question"] for e in FIX["search_events"] for m in e["markets"]), "the fixture has them")
        self.assertEqual(len({d for d, _, _ in got["odds"]}), len(got["odds"]))
        self.assertEqual(got["odds"][0][2], 112530.141978, "January 2's own US volume, not Israel's 462,371")

    def test_the_list_is_the_fallback_and_reads_what_it_has(self):
        got, log = run(api(search_fails=True))
        self.assertEqual((got["state"], got["via"]), ("ok", "list"))
        self.assertEqual([d for d, _, _ in got["odds"]], [date(2027, 1, 2)])
        self.assertIn("not read by search", log)


class TheThreeFailures(unittest.TestCase):
    def test_no_such_market(self):
        only_israel = [e for e in FIX["search_events"] if e["slug"].startswith("israel")]
        got, log = run(api(search=only_israel, listing=[]))
        self.assertEqual((got["state"], got["odds"], got["unparsed"]), ("none", [], []))
        self.assertIn("no open US x Iran ceasefire market", log)
        self.assertNotIn("UNPARSED", log)

    def test_a_search_that_finds_nothing_is_checked_against_the_list(self):
        get = api(search=[])
        got, _ = run(get)
        self.assertEqual((got["state"], got["via"]), ("ok", "list"))
        self.assertEqual(get.calls[0], pm.SEARCH)

    def test_the_api_was_not_read(self):
        got, log = run(api(search_fails=True, list_fails=True))
        self.assertEqual((got["state"], got["odds"], got["via"]), ("unread", [], None))
        self.assertIn("not read by search", log)
        self.assertIn("not read by list", log)
        self.assertNotIn("no open US x Iran ceasefire market", log, "an unread API is not 'no such market'")

    def test_markets_named_for_iran_and_a_ceasefire_that_cannot_be_read_are_loud(self):
        renamed = [{"slug": "x", "title": "x", "markets": [
            market("Will the US-Iran truce hold? Ceasefire through January 8, 2027"),
            market("Iran ceasefire: will the US strike by January 15, 2027?")]}]
        got, log = run(api(search=renamed, listing=[]))
        self.assertEqual(got["state"], "unparsed")
        self.assertEqual(len(got["unparsed"]), 2)
        self.assertIn("POLYMARKET: UNPARSED: 2 open markets", log)
        self.assertIn("a rename?", log)
        self.assertNotIn("no open US x Iran ceasefire market", log)

    def test_a_ladder_with_one_unread_market_is_read_and_still_loud(self):
        events = [{"slug": "x", "title": "x", "markets": FIX["search_events"][0]["markets"] + FIX["search_events"][2]["markets"]
                   + [market("US x Iran effective ceasefire holds for the month of January")]}]
        got, log = run(api(search=events))
        self.assertEqual(got["state"], "ok")
        self.assertEqual(len(got["unparsed"]), 1)
        self.assertIn("UNPARSED: 1 open markets", log)

    def test_ceasefire_odds_keeps_its_shape_and_never_raises(self):
        real = pm.requests.get
        pm.requests.get = api(search_fails=True, list_fails=True)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pm.ceasefire_odds(NOW), [])
        finally:
            pm.requests.get = real


if __name__ == "__main__":
    unittest.main(verbosity=1)
