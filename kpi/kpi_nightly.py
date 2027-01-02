"""KPI: the one nightly message (SP_D_HANDOFF.md 104.5, 105.4, 106.3, 109).

The numbers (analysis/nightly), their words (alerts/telegram_nightly), the record written before the outcome and judged
on the same series, a pull that writes nothing, and the switch that replaces the PAPER report's text, the LENS and the
evening's fallback.

    python kpi/kpi_nightly.py
"""

import json
import math
import os
import re
import statistics
import sys
import unittest
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

os.environ.pop("DATABASE_URL", None)

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from alerts import telegram_nightly as tn  # noqa: E402
from alerts import telegram_pulse  # noqa: E402
from analysis import nightly  # noqa: E402
from database import repository as repo  # noqa: E402
from database.models import Base, MarketSnapshot, NightlyForecast, NightlyMessage, PlatformPrice  # noqa: E402

TUESDAY = date(2026, 11, 10)          # 19 Aban: Sat 11-07, Sun 11-08 and Mon 11-09 are its week's sessions
WEDNESDAY = date(2026, 11, 11)
THURSDAY = date(2026, 11, 12)         # the week of 11-07 has closed: five sessions read
SIGMA = 0.014


def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def flows_for(today, this_week=(1000, 100, 2000, 100), weeks=60):
    """A year and more of ordinary fund weeks of five sessions, and this week's sessions up to yesterday."""
    out = {}
    start = nightly.week_of(today)
    for w in range(1, weeks + 1):
        for s in range(5):
            day = start - timedelta(days=7 * w) + timedelta(days=s)
            out[day] = [1000.0 + w * 3, 100.0, 1000.0, 100.0 + (w % 7)]
    for s in range((today - start).days):
        day = start + timedelta(days=s)
        if day.weekday() not in nightly.FUND_DAYS:
            continue
        out[day] = list(map(float, this_week))
    return out


def market(price=251577090.0):
    return {"ref_date": "2026-11-09", "price": price, "world": 4073.0, "usd": 2608000.0, "tether": 2647860.0,
            "price_pct": -1.5, "world_pct": -1.7, "usd_pct": -1.2, "tether_pct": 0.0, "tether_record": False,
            "gap_now": -2.0, "gap_then": -3.0}


def view(funds=None, pull=False, at=None, three=True, zone=None, closes=None):
    v = {"at": at or datetime(2026, 11, 10, 21, 0), "market": market(), "discount": {"now": -2.1, "then": -3.1, "index": "WallGold"},
         "three_day": nightly.three_day_line(251577090.0, SIGMA, zone, closes) if three else None,
         "funds": funds, "room": {"total": 1276917803.0, "afran": 524491240.0, "gold": 752420190.0, "grams": 3, "since": "2026-11-01"},
         "pull": pull, "odds": [], "news": None, "headlines": 0}
    v["funds_line"] = nightly.funds_line(funds, v["three_day"])
    return v


class TheNumbers(unittest.TestCase):
    def test_01_friday_is_not_a_trading_night(self):
        self.assertEqual(nightly.trading_nights_after(date(2026, 11, 8), 3), date(2026, 11, 11))     # Sunday to Wednesday (106.3)
        self.assertEqual(nightly.trading_nights_after(TUESDAY, 3), date(2026, 11, 14))               # over the Friday

    def test_02_the_low_edge_is_the_three_day_range(self):
        t = nightly.three_day_line(250_000_000.0, SIGMA, None)
        self.assertAlmostEqual(t["floor"], 250_000_000.0 * math.exp(-1.11 * SIGMA * math.sqrt(3)))
        self.assertAlmostEqual(t["high"], 250_000_000.0 * math.exp(1.89 * SIGMA * math.sqrt(3)))
        self.assertLess(t["floor_pct"], 0)
        self.assertGreater(t["high_pct"], 0)

    def test_03_the_chance_is_one_rate_every_night(self):
        """The zones barely moved it, and a month of 58% saw 38% (SP_D_HANDOFF.md 111.2, 113.5, 115)."""
        for zone in ("SELLERS", "BUYERS", "CROWDED", None):
            line = nightly.three_day_line(1e8, SIGMA, zone)
            self.assertNotIn("chance_higher", line, "no longer printed, so no longer made")
            self.assertNotIn("chance_above", line, "the floor's own 90% is no longer printed (130.23)")
            self.assertEqual(line["chance_inside"], 80)
            self.assertEqual((line["speed"], line["fast"], line["chance_inside_fast"]), (None, None, None), "no closes, no speed")

    def test_04_no_base_or_volatility_no_line(self):
        self.assertIsNone(nightly.three_day_line(None, SIGMA, None))
        self.assertIsNone(nightly.three_day_line(1e8, None, None))

    def test_05_the_fund_week_opens_on_saturday(self):
        self.assertEqual(nightly.week_of(date(2026, 11, 7)), date(2026, 11, 7))
        self.assertEqual(nightly.week_of(TUESDAY), date(2026, 11, 7))
        self.assertEqual(nightly.week_of(date(2026, 11, 13)), date(2026, 11, 7))      # Friday: still that week

    def test_06_under_three_sessions_no_zone(self):
        f = nightly.funds_view(flows_for(date(2026, 11, 8)), date(2026, 11, 8))     # Sunday, Saturday read
        self.assertEqual(f["n"], 1)
        self.assertIsNone(f["zone"])
        self.assertIsNone(nightly.funds_line(f, nightly.three_day_line(1e8, SIGMA, None)))
        self.assertTrue(f["today_missing"])

    def test_07_a_week_of_big_sellers_is_sellers(self):
        f = nightly.funds_view(flows_for(THURSDAY, this_week=(1000, 400, 4000, 100)), THURSDAY)
        self.assertEqual(f["n"], 5)
        self.assertEqual(f["zone"], "SELLERS")
        self.assertLess(f["buy_head"], f["sell_head"])

    def test_08_a_week_of_big_buyers_ranks_high(self):
        f = nightly.funds_view(flows_for(THURSDAY, this_week=(9000, 100, 1000, 400)), THURSDAY)
        self.assertEqual(f["zone"], "CROWDED")

    def test_09_the_chance_uses_the_week_that_ended(self):
        # a week in progress has not ended: the 3-day chance reads the one before, as the record was measured (102.1)
        f = nightly.funds_view(flows_for(TUESDAY, this_week=(1000, 400, 4000, 100)), TUESDAY)
        self.assertEqual(f["chance_zone"], f["last_zone"])
        thursday = date(2026, 11, 12)
        g = nightly.funds_view(flows_for(thursday, this_week=(1000, 400, 4000, 100)), thursday)
        self.assertEqual(g["chance_zone"], g["zone"])
        self.assertTrue(g["finished"])

    def test_10_the_line_takes_the_records_rates(self):
        three = nightly.three_day_line(1e8, SIGMA, None)
        for zone, lower, side, chance in (("SELLERS", 48, "drop", 23), ("BUYERS", 35, "rise", 30), ("CROWDED", 39, "drop", 19)):
            line = nightly.funds_line({"zone": zone}, three)
            self.assertEqual((line["lower"], line["side"], line["chance"], line["typical_lower"]), (lower, side, chance, 41))
            self.assertEqual(line["level"], three["floor"] if side == "drop" else three["high"])


    def test_10b_a_week_not_yet_closed_has_no_line(self):
        """On the third session the record's 46% is 36%, below any week's (SP_D_HANDOFF.md 111.1): no zone, no line."""
        f = nightly.funds_view(flows_for(TUESDAY, this_week=(1000, 400, 4000, 100)), TUESDAY)
        self.assertEqual(f["n"], 3)
        self.assertFalse(f["closed"])
        self.assertIsNone(f["zone"])
        self.assertIsNone(nightly.funds_line(f, nightly.three_day_line(1e8, SIGMA, None)))
        text = " ".join(tn._funds(view(f)))
        self.assertIn("this week so far", text)
        self.assertIn("Too early to call this week (it closes Wednesday). Last week (", text)
        self.assertNotIn("to close lower", text)

    def test_10c_wednesday_needs_its_own_session(self):
        flows = flows_for(WEDNESDAY, this_week=(1000, 400, 4000, 100))
        f = nightly.funds_view(flows, WEDNESDAY)
        self.assertFalse(f["closed"])
        self.assertIsNone(f["zone"])
        self.assertTrue(f["today_missing"])
        flows[WEDNESDAY] = [1000.0, 400.0, 4000.0, 100.0]
        g = nightly.funds_view(flows, WEDNESDAY)
        self.assertTrue(g["closed"])
        self.assertEqual((g["n"], g["zone"]), (5, "SELLERS"))
        text = " ".join(tn._funds(view(g)))
        self.assertIn("this week, Sat", text)
        self.assertIn("48% to close lower (typical 41%)", text)

    def test_10d_the_chance_still_reads_the_week_before_on_wednesday(self):
        flows = flows_for(WEDNESDAY, this_week=(1000, 400, 4000, 100))
        flows[WEDNESDAY] = [1000.0, 400.0, 4000.0, 100.0]
        g = nightly.funds_view(flows, WEDNESDAY)
        self.assertEqual(g["chance_zone"], g["last_zone"])         # 102.1: the last fund week that ended before the day


class TheWords(unittest.TestCase):
    def test_11_the_locked_shape(self):
        text = tn.build_nightly_message(view(nightly.funds_view(flows_for(TUESDAY, (1000, 400, 4000, 100)), TUESDAY)))
        order = [text.index(x) for x in ("GOLDPremium: NIGHT", "<b>NOW</b> vs tgju's close of 18 Aban",
                                         "<b>GOLD FUNDS</b>", "<b>THE EVENT</b>", "<b>THE ROOM</b> (PAPER)", "Decision support")]
        self.assertEqual(order, sorted(order))
        self.assertIn("18K 25.16M (market, tgju): −1.5%", text)
        for gone in ("NEXT 3 DAYS", "usually lands between", "times in 10 since 2018", "to close above", "to close higher"):
            self.assertNotIn(gone, text, "the block left the message (the owner, 2027-01-02, war)")
        self.assertIn("Discount 2.1% below world price (was 3.1% below at the close of 18 Aban)", text)
        # 75.2 + 52.4 is 127.6 on what is printed, not the 127.7 total: the gold prints as the residual, 75.3
        self.assertIn("75.3M toman in gold (3 g), 52.4M in Afran (fixed income) since 10 Aban · total 127.7M", text)
        self.assertNotIn("Early look", text)

    def test_12_a_pull_says_so_and_now(self):
        early = tn.build_nightly_message(view(pull=True, at=datetime(2026, 11, 10, 17, 5)))
        self.assertIn(tn.EARLY.replace("<i>", "").replace("</i>", ""), early)
        self.assertNotIn("usually lands", early)
        self.assertNotIn("The rates are for the 21:00 close.", early, "it went with the block it was written for")
        late = tn.build_nightly_message(view(pull=True, at=datetime(2026, 11, 10, 22, 5)))
        self.assertIn("These numbers are from now.", late)

    def test_13_what_cannot_be_read_says_unknown(self):
        v = view(three=False)
        v["room"] = None
        text = tn.build_nightly_message(v)
        self.assertEqual(text.count("Unknown tonight."), 2)            # the funds, the room (NEXT 3 DAYS is no longer printed)

    def test_14_no_index_no_discount(self):
        v = view()
        v["discount"] = {"now": None, "then": -3.1, "index": "WallGold"}
        self.assertIn("Discount not read (WallGold)", tn.build_nightly_message(v))

    def test_15_too_early_names_last_week(self):
        sunday = date(2026, 11, 8)
        f = nightly.funds_view(flows_for(sunday), sunday)
        f.update(last_zone="SELLERS", last_ratio=1.664, last_typical=1.625)
        text = "\n".join(tn._funds(view(f)))
        self.assertIn("Too early to call this week (it closes Wednesday). Last week (", text)
        self.assertIn("sellers' per-head amount was 1.66 times the buyers' (typical 1.62): above usual, big holders "
                      "were selling.", text)
        self.assertIn("Sunday's not read yet", text)

    def test_15b_the_funds_sentence_measures_the_per_head_amounts(self):
        """SP_D_HANDOFF.md 126.3: the sellers' per-head amount over the buyers', beside its middle value over the
        weeks the zone is ranked in. A week that has closed without a call is not said to close on Wednesday."""
        flows = flows_for(THURSDAY, this_week=(1000, 400, 4000, 100))
        f = nightly.funds_view(flows, THURSDAY)
        weeks = {}
        for day in sorted(flows):
            weeks.setdefault(nightly.week_of(day), []).append(day)
        ratios = {}
        for key, days in weeks.items():
            bv, bc, sv, sc = (sum(flows[d][k] for d in days) for k in range(4))
            ratios[key] = (sv / sc) / (bv / bc)
        past = [ratios[k] for k in sorted(ratios) if k < nightly.week_of(THURSDAY)]
        self.assertAlmostEqual(f["ratio"], ratios[nightly.week_of(THURSDAY)])
        self.assertAlmostEqual(f["typical"], statistics.median(past[-nightly.TRAIL:]))
        self.assertAlmostEqual(f["last_ratio"], past[-1])
        self.assertAlmostEqual(f["last_typical"], statistics.median(past[:-1][-nightly.TRAIL:]))
        line = nightly.funds_line(f, nightly.three_day_line(1e8, SIGMA, None))
        v = view(f, zone=None)
        v["funds_line"] = line
        text = "\n".join(tn._funds(v))
        self.assertIn(f"Sellers' per-head amount {f['ratio']:.2f} times the buyers' (typical {f['typical']:.2f} over the "
                      "past year): above usual, big holders are selling. Next trade week vs ", text)
        v["funds_line"] = None                                       # closed, but no 3-day line
        closed = "\n".join(tn._funds(v))
        self.assertIn("Too early to call this week. Last week (", closed)
        self.assertNotIn("closes Wednesday", closed)

    def test_16_the_vocabulary(self):
        text = tn.build_nightly_message(view(nightly.funds_view(flows_for(TUESDAY, (1000, 400, 4000, 100)), TUESDAY)))
        for word in ("dip", "stall", "median", "cheap", "BUY", "SELL"):
            self.assertNotRegex(text, rf"\b{word}\b")
        self.assertTrue(text.endswith("<i>Decision support, not an instruction to trade.</i>"))
        self.assertEqual(set(re.findall(r"</?([a-z]+)>", text)), {"b", "i"})

    def test_17_one_session_and_the_full_week_read_right(self):
        sunday = date(2026, 11, 8)
        one = tn._money(dict(nightly.funds_view(flows_for(sunday), sunday), usual_net=4.2e12, net=-3.17e12))
        self.assertEqual(one, "Money: individuals took out 317B toman; a usual first session brings 420B in")
        two = tn._money({"net": 1e12, "n": 3, "usual_net": -1e12})
        self.assertEqual(two, "Money: individuals put in 100B toman; the usual first 3 sessions take 100B out")
        five = tn._money({"net": 1e12, "n": 5, "usual_net": 2e12})
        self.assertEqual(five, "Money: individuals put in 100B toman; a usual week brings 200B in")


    def test_17b_a_long_night_is_cut_between_blocks(self):
        text = "\n\n".join(["<b>A</b>\n" + "x" * 1800, "<b>B</b>\n" + "y" * 1800, "<b>C</b>\n" + "z" * 1800])
        pieces = tn.parts(text)
        self.assertEqual(len(pieces), 2)
        self.assertTrue(all(len(p) <= tn.MESSAGE_LIMIT for p in pieces))
        self.assertEqual("\n\n".join(pieces), text)
        self.assertEqual(tn.parts("short"), ["short"])


    def test_17c_the_note_says_the_chances_are_past_rates(self):
        tuesday = tn.build_nightly_message(view(nightly.funds_view(flows_for(TUESDAY, (1000, 400, 4000, 100)), TUESDAY)))
        self.assertNotIn("to close higher", tuesday)
        self.assertNotIn("The chances above", tuesday, "no chance is printed on an early week, so no note (2027-01-02)")
        thursday = tn.build_nightly_message(view(nightly.funds_view(flows_for(THURSDAY, (1000, 400, 4000, 100)), THURSDAY)))
        if "Next trade week" in thursday:                       # a closed week with a call: its chances print, and the note stands under them
            self.assertIn("The chances above are historical rates (since 2018), not tonight's forecast.", thursday)
            self.assertLess(thursday.index("Next trade week"), thursday.index("The chances above"))
            self.assertLess(thursday.index("The chances above"), thursday.index("<b>THE EVENT</b>"))
        self.assertNotIn("since 2017", thursday)
        none = view(three=False)
        self.assertNotIn("The chances above", tn.build_nightly_message(none))


class TheRecord(unittest.TestCase):
    def rows(self, day=THURSDAY):
        f = nightly.funds_view(flows_for(day, (1000, 400, 4000, 100)), day)
        return nightly.forecast_rows(day, view(f), datetime(2026, 11, 12, 17, 30))

    def test_18_the_message_commits_to_two_rows(self):
        rows = self.rows()
        self.assertEqual([r["forecaster"] for r in rows], ["three_day", "funds_week"])
        self.assertEqual(rows[0]["due_date"], date(2026, 11, 16))         # over the Friday (106.3)
        self.assertEqual(rows[1]["due_date"], date(2026, 11, 18))         # 7 days after the week's last session (100.3)

    def test_18a_the_three_day_rows_are_v3_with_the_range_and_the_speed_and_the_funds_week_is_v1(self):
        rows = self.rows()
        self.assertEqual([(r["forecaster"], r["version"]) for r in rows], [("three_day", "v3"), ("funds_week", "v1")])
        self.assertEqual(sorted(rows[0]["forecast"]), ["chance_inside", "chance_inside_fast", "fast", "floor", "high", "sigma", "speed"])
        self.assertEqual(rows[0]["forecast"]["chance_inside"], 80)
        self.assertEqual((rows[0]["forecast"]["speed"], rows[0]["forecast"]["fast"], rows[0]["forecast"]["chance_inside_fast"]),
                         (None, None, None), "no closes were given: the row says so, and guesses nothing")
        json.dumps(rows[0]["forecast"])

    def test_18b_a_week_not_yet_closed_commits_only_to_the_three_days(self):
        f = nightly.funds_view(flows_for(TUESDAY, (1000, 400, 4000, 100)), TUESDAY)
        rows = nightly.forecast_rows(TUESDAY, view(f), datetime(2026, 11, 10, 17, 30))
        self.assertEqual([r["forecaster"] for r in rows], ["three_day"])

    def test_19_no_line_no_row(self):
        self.assertEqual(nightly.forecast_rows(TUESDAY, view(three=False), datetime(2026, 11, 10, 17, 30)), [])

    def test_20_a_day_is_written_once(self):
        s = session()
        row = self.rows()[0]
        self.assertTrue(repo.save_nightly_forecast(s, **row))
        self.assertFalse(repo.save_nightly_forecast(s, **dict(row, base_price=999.0)))
        self.assertEqual(s.query(NightlyForecast).count(), 1)
        self.assertEqual(float(s.query(NightlyForecast).one().base_price), 251577090.0)

    def test_20b_the_funds_line_is_kept_once_a_week(self):
        s = session()
        row = self.rows()[1]
        self.assertTrue(repo.save_nightly_forecast(s, **dict(row, local_date=WEDNESDAY)))
        self.assertFalse(repo.save_nightly_forecast(s, **row), "Thursday: the week already has its row")
        self.assertFalse(repo.save_nightly_forecast(s, **dict(row, local_date=date(2026, 11, 13))), "nor Friday")
        self.assertTrue(repo.save_nightly_forecast(s, **dict(row, local_date=date(2026, 11, 18))), "the next week has its own")
        self.assertEqual(s.query(NightlyForecast).count(), 2)

    def test_21_due_rows_only_and_once(self):
        s = session()
        for row in self.rows():
            repo.save_nightly_forecast(s, **row)
        self.assertEqual(repo.due_nightly_forecasts(s, date(2026, 11, 15)), [])
        due = repo.due_nightly_forecasts(s, date(2026, 11, 16))
        self.assertEqual([r.forecaster for r in due], ["three_day"])
        due[0].resolved_at = datetime(2026, 11, 16, 17, 30)
        s.commit()
        self.assertEqual(repo.due_nightly_forecasts(s, date(2026, 11, 16)), [])

    def test_22_judged_on_the_same_series(self):
        v1 = {"floor": 97.0, "chance_higher": 60}                               # a row written before 2027-01-01
        out = nightly.score("three_day", 100.0, v1, 101.0, {date(2026, 11, 14): 101.0})
        self.assertTrue(out["higher"] and out["above_floor"])
        self.assertAlmostEqual(out["change_pct"], 1.0)
        out = nightly.score("three_day", 100.0, v1, 96.0, {})
        self.assertFalse(out["higher"] or out["above_floor"])
        out = nightly.score("three_day", 100.0, v1, 98.0, {})      # between the floor and the base
        self.assertFalse(out["higher"])
        self.assertTrue(out["above_floor"])
        out = nightly.score("three_day", 100.0, {"floor": 97.0}, 101.0, {})    # a "v2" row committed to the floor alone
        self.assertNotIn("higher", out)
        self.assertTrue(out["above_floor"])
        v3 = {"floor": 97.0, "high": 105.0, "chance_inside": 80, "speed": 0.5, "fast": False, "chance_inside_fast": None}
        for price, inside, below, above in ((101.0, True, False, False), (96.0, False, True, False), (106.0, False, False, True)):
            out = nightly.score("three_day", 100.0, v3, price, {date(2026, 11, 14): price})
            self.assertEqual((out["inside"], out["below"], out["above"], out["higher"]), (inside, below, above, price > 100.0), price)
            self.assertAlmostEqual(out["change_pct"], price - 100.0)
            self.assertNotIn("above_floor", out, "a v3 row is judged on the range")

    def test_22b_a_line_judged_late_says_so(self):
        import main
        from database.repository import save_nightly_forecast
        thursday, friday, saturday = date(2026, 11, 12), date(2026, 11, 13), date(2026, 11, 14)
        self.assertEqual([nightly.trading_nights_late(thursday, d) for d in (thursday, friday, saturday, date(2026, 11, 16))],
                         [0, 0, 1, 3])
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        make = sessionmaker(bind=engine)
        with make() as s:                                  # due on Monday the 9th and on Tuesday the 10th
            for night, due in ((date(2026, 11, 4), date(2026, 11, 9)), (date(2026, 11, 5), date(2026, 11, 10))):
                save_nightly_forecast(s, local_date=night, forecaster="three_day", version="v1", recorded_at=datetime(2026, 11, 5),
                                      base_price=2.5e8, due_date=due, forecast={"floor": 1.0})
        real = main.get_session
        try:
            main.get_session = make
            main._record_nightly(view(), datetime(2026, 11, 10, 17, 30))        # 21:00 on Tuesday the 10th
        finally:
            main.get_session = real
        with make() as s:
            late = [r.outcome["late_nights"] for r in
                    s.query(NightlyForecast).filter(NightlyForecast.resolved_at.isnot(None)).order_by(NightlyForecast.local_date)]
        self.assertEqual(late, [1, 0])

    def test_23_the_week_counts_any_night_at_the_level(self):
        nights = {date(2026, 11, 11): 99.0, date(2026, 11, 12): 96.5, date(2026, 11, 14): 101.0}
        out = nightly.score("funds_week", 100.0, {"side": "drop", "level": 97.0}, 101.0, nights)
        self.assertTrue(out["reached"])
        self.assertFalse(out["lower"])
        self.assertEqual(out["nights"], 3)
        out = nightly.score("funds_week", 100.0, {"side": "rise", "level": 105.0}, 101.0, nights)
        self.assertFalse(out["reached"])

    def test_24_the_nights_come_from_the_three_day_rows(self):
        s = session()
        for d, base in ((date(2026, 11, 10), 100.0), (date(2026, 11, 11), 101.0), (date(2026, 11, 12), 102.0)):
            repo.save_nightly_forecast(s, local_date=d, forecaster="three_day", version="v1", recorded_at=datetime(2026, 11, 10),
                                       base_price=base, due_date=d + timedelta(days=4), forecast={"floor": 1.0})
        self.assertEqual(repo.nightly_prices(s, date(2026, 11, 10), date(2026, 11, 12)),
                         {date(2026, 11, 11): 101.0, date(2026, 11, 12): 102.0})

    def test_25_a_held_forecast_goes_back(self):
        import json
        from persistence import spool
        row = self.rows()[0]
        decoded = json.loads(json.dumps(row, default=spool._encode), object_hook=spool._decode)
        self.assertEqual(decoded, row)
        s = session()
        writers = repo.spool_writers(s, [{"kind": "forecast", "payload": row}])
        writers["forecast"](s, row)
        writers["forecast"](s, row)
        s.commit()
        self.assertEqual(s.query(NightlyForecast).count(), 1)

    def test_26_the_discount_then_is_the_index_at_the_days_last_reading(self):
        s = session()
        for hour, wall, fair in ((14, 96.0, 100.0), (17, 97.0, 100.0)):           # UTC: both on 18 Aban (11-09) in Tehran
            snap = MarketSnapshot(timestamp=datetime(2026, 11, 9, hour, 30), fair_price=fair, premium_percent=-3.0,
                                  world_gold_usd=4000, usd_irr=260000, signal="WAIT", collection_mode="scheduled")
            s.add(snap)
            s.flush()
            s.add(PlatformPrice(snapshot_id=snap.id, platform_name="WallGold", price_irr=wall, timestamp=snap.timestamp))
            s.add(PlatformPrice(snapshot_id=snap.id, platform_name="Milli", price_irr=50.0, timestamp=snap.timestamp))
        s.commit()
        self.assertAlmostEqual(repo.index_gap_on(s, date(2026, 11, 9), "WallGold"), -3.0)
        self.assertIsNone(repo.index_gap_on(s, date(2026, 11, 8), "WallGold"))


class TheMessagesKept(unittest.TestCase):
    """SP_D_HANDOFF.md sections 116.3 and 117: every NIGHT message as sent, with its chart, one row a Tehran day."""

    AT_2100 = datetime(2026, 11, 10, 17, 35)                 # UTC: 21:05 Tehran
    PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256))
    TEXT = "<b>NIGHT</b>\n\n" + "a" * tn.MESSAGE_LIMIT + "\n\nthe end · ۱۹"

    def night(self, answer, chart=None, make=None, state=None):
        """One 21:00 run's nightly part, Telegram answering `answer`; returns (the database, the parts sent)."""
        import io
        from contextlib import redirect_stdout
        import main
        if make is None:
            engine = create_engine("sqlite:///:memory:")
            Base.metadata.create_all(engine)
            make = sessionmaker(bind=engine)
        sent = []
        real = (main.get_session, main._nightly_view, main._record_nightly, tn.build_nightly_message, tn._send)
        try:
            main.get_session = make
            main._nightly_view = lambda *a, **k: {"odds_state": {}, "three_day": None, "funds": None, "room": None}
            main._record_nightly = lambda view_, now_: None
            tn.build_nightly_message = lambda v: self.TEXT
            tn._send = lambda text: sent.append(text) or answer
            with redirect_stdout(io.StringIO()) as out:
                main._nightly_run({}, None, None, self.AT_2100, {} if state is None else state,
                                  {"nightly": {"send": True}}, (lambda price: chart) if chart else None)
        finally:
            main.get_session, main._nightly_view, main._record_nightly, tn.build_nightly_message, tn._send = real
        self.assertNotIn("the end", out.getvalue(), "the message is never printed")
        self.assertNotIn("PNG", out.getvalue(), "nor the picture")
        return make, sent

    def rows(self, make):
        with make() as s:
            return [(r.local_date, r.accepted, r.telegram_message_id, r.text, r.chart_png, r.chart_accepted)
                    for r in s.query(NightlyMessage)]

    def test_32_the_text_as_sent_and_the_charts_bytes(self):
        make, sent = self.night(4711, {"png": self.PNG, "accepted": True})
        self.assertGreater(len(sent), 1, "a message sent in parts is kept whole")
        self.assertEqual("\n\n".join(sent), self.TEXT, "the parts joined are the text kept")
        self.assertEqual(self.rows(make), [(TUESDAY, True, 4711, self.TEXT, self.PNG, True)])

    def test_33_a_refused_send_is_kept(self):
        make, _ = self.night(False, {"png": self.PNG, "accepted": False})
        self.assertEqual(self.rows(make), [(TUESDAY, False, None, self.TEXT, self.PNG, False)])

    def test_34_a_day_changes_only_for_a_later_accepted_attempt(self):
        make, _ = self.night(False, {"png": self.PNG, "accepted": True})
        self.night(False, None, make)
        self.night(99, None, make)                          # the report ran once: no chart on the later run
        self.assertEqual(self.rows(make), [(TUESDAY, True, 99, self.TEXT, self.PNG, True)])
        self.night(False, {"png": b"x", "accepted": False}, make)
        self.assertEqual(self.rows(make), [(TUESDAY, True, 99, self.TEXT, self.PNG, True)])
        with make() as s:                                   # an older attempt, written back late, changes nothing
            self.assertFalse(repo.save_nightly_message(s, TUESDAY, datetime(2000, 1, 1), True, "old"))

    def test_35_held_while_neon_is_out_of_reach_and_written_back(self):
        import tempfile
        from sqlalchemy.exc import OperationalError
        from persistence import spool

        class Refused:
            def query(self, *a):
                raise OperationalError("select", {"text": "the end"}, Exception("refused"))

            def rollback(self):
                pass

            close = rollback

        folder = tempfile.mkdtemp()
        os.environ["RECORD_SPOOL_FILE"] = os.path.join(folder, "spool.jsonl")
        self.addCleanup(os.environ.pop, "RECORD_SPOOL_FILE", None)
        self.night(False, {"png": self.PNG, "accepted": True}, Refused)
        self.night(55, None, Refused)
        held = spool.held()
        self.assertEqual([e["kind"] for e in held], ["message", "message"])
        self.assertEqual(held[0]["payload"]["chart_png"], self.PNG)
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        make = sessionmaker(bind=engine)
        with make() as s:
            self.assertEqual(spool.flush(s, repo.spool_writers(s, held), held), (2, 0, 0))
        self.assertEqual(self.rows(make), [(TUESDAY, True, 55, self.TEXT, self.PNG, True)])

    def test_36_the_model_is_the_migrations_table(self):
        with open(os.path.join(ROOT, "sql", "neon_migration_nightly_messages.sql"), encoding="utf-8") as f:
            sql = f.read()
        body = sql[sql.index("CREATE TABLE IF NOT EXISTS nightly_messages ("):]
        body = body[:body.index("\n);")]
        columns = re.findall(r"^    (\w+) (?:SERIAL|DATE|TIMESTAMP|BOOLEAN|BIGINT|TEXT|BYTEA)\b(.*?),?$", body, re.M)
        table = NightlyMessage.__table__
        self.assertEqual([name for name, _ in columns], [c.name for c in table.columns])
        for name, rest in columns:
            self.assertEqual(table.columns[name].nullable, "NOT NULL" not in rest and "PRIMARY KEY" not in rest, name)
        self.assertIn("uq_nightly_messages_day", [c.name for c in table.constraints])


class TheSwitch(unittest.TestCase):
    def source(self):
        with open(os.path.join(ROOT, "src", "main.py"), encoding="utf-8") as f:
            return f.read()

    def test_27_a_pull_writes_nothing(self):
        src = self.source()
        body = src[src.index("def _send_nightly_pull"):src.index("def _send_direction_report")]
        for name in ("save_", "_record_nightly", "spool.hold", "state["):
            self.assertNotIn(name, body, name)

    def test_27a_a_pull_adds_and_commits_nothing(self):
        """The pull run end to end on a session that notes every write; only the network is stood in for."""
        import copy
        import main
        from analysis import lens
        from persistence import spool
        from sqlalchemy import event
        from sqlalchemy.orm import Session
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        writes, reads, sent = [], [], []

        @event.listens_for(engine, "before_cursor_execute")
        def statements(conn, cursor, statement, *rest):
            (reads if statement.lstrip().upper().startswith("SELECT") else writes).append(statement.split()[0])

        def noted(name):
            return lambda self, *a, **k: writes.append(name)

        names = ("add", "add_all", "merge", "delete", "commit")
        real_session = {n: getattr(Session, n) for n in names}
        stubs = {"get_session": sessionmaker(bind=engine), "get_world_gold_price": lambda: 4000.0,
                 "get_usd_sell_rate": lambda: 260000.0, "_calm_sigma": lambda now_: SIGMA,
                 "get_market_prices": lambda: {name: {"status": "OK", "price": 251577090.0}
                                               for name in ("WallGold", "Milli")}}
        real_main = {n: getattr(main, n) for n in stubs}
        real = (lens.build_view, tn.build_nightly_message, tn._send, spool.hold)
        state = {"lens": {"date": "2026-11-09", "odds": {}}, "quote_holds": {}}
        before = copy.deepcopy(state)
        try:
            for n in names:
                setattr(Session, n, noted(n))
            for n, stub in stubs.items():
                setattr(main, n, stub)
            lens.build_view = lambda *a, **k: {"at": datetime(2026, 11, 10, 18, 0), "odds_state": {"x": 1},
                                               "market": {"ref_date": "2026-11-09", "price": 251577090.0}}
            tn.build_nightly_message = lambda v: "the message"
            tn._send = lambda text: sent.append(text) or True
            spool.hold = lambda *a, **k: writes.append("spool")
            main._send_nightly_pull(state)
        finally:
            for n in names:
                setattr(Session, n, real_session[n])
            for n, f in real_main.items():
                setattr(main, n, f)
            lens.build_view, tn.build_nightly_message, tn._send, spool.hold = real
        self.assertEqual(sent, ["the message\n\n#analyze"])
        self.assertTrue(reads)                          # it did reach the database
        self.assertEqual(writes, [])
        self.assertEqual(state, before)

    def test_27b_the_day_is_marked_only_when_telegram_took_the_message(self):
        import main
        saved = (main._nightly_view, main._record_nightly, tn.build_nightly_message, tn._send)
        sent, recorded, accept = [], [], [False]
        try:
            main._nightly_view = lambda *a, **k: {"odds_state": {"x": 1}, "three_day": None, "funds": None, "room": None}
            main._record_nightly = lambda view_, now_: recorded.append(view_)
            tn.build_nightly_message = lambda v: "a" * tn.MESSAGE_LIMIT + "\n\nb"
            tn._send = lambda text: sent.append(text) or accept[0]
            at_2100 = datetime(2026, 11, 10, 17, 35)                 # UTC: 21:05 Tehran
            state, on = {}, {"nightly": {"send": True}}
            main._nightly_run({}, None, None, at_2100, state, on)
            self.assertEqual((state, recorded, len(sent)), ({}, [], 1))     # and the second part is not sent alone
            accept[0] = True
            main._nightly_run({}, None, None, at_2100, state, on)
            self.assertEqual(state["lens"], {"date": "2026-11-10", "odds": {"x": 1}})
            self.assertEqual((len(recorded), len(sent)), (1, 3))
        finally:
            main._nightly_view, main._record_nightly, tn.build_nightly_message, tn._send = saved

    def test_28_the_breakout_push_is_the_flag_only(self):
        self.assertEqual(telegram_pulse.PUSHED, ("FLAG",))
        self.assertIn("kind not in PUSHED", self.source())

    def test_29_the_switch_replaces_the_old_messages(self):
        src = self.source()
        part = src[src.index("if _nightly_on(config):\n            _nightly_run"):]
        self.assertIn("_evening_fallback(markets, now, state)", part[:220])
        self.assertIn("_lens_run(markets, world, usd, now, state, config)", part[:260])

    def test_29b_the_report_keeps_its_rows_and_sends_the_chart_alone(self):
        src = self.source()
        body = src[src.index("def _paper_report"):src.index("def _usable")]
        self.assertLess(body.index('kind="REPORT"'), body.index("if _nightly_on():"))
        self.assertLess(body.index("if _nightly_on():"), body.index("send_paper_report(text, png)"))
        self.assertIn("_send_photo(png,", body)

    def test_30_the_record_is_on_the_write_back_list(self):
        import json
        import main
        with open(os.path.join(ROOT, "config", "config.json"), encoding="utf-8") as f:
            on = json.load(f)["spool"]["write_back"]
        for kind in ("forecast", "message"):
            self.assertIn(kind, main.WRITE_BACK_KINDS)
            self.assertIn(kind, on)

    def test_31_nothing_compares_a_rounded_threshold(self):
        with open(os.path.join(ROOT, "src", "analysis", "nightly.py"), encoding="utf-8") as f:
            self.assertNotIn("round(", f.read())


    def test_32_the_room_names_its_cash_when_it_is_worth_naming(self):
        room = {"total": 1308429607.0, "afran": 0.0, "gold": 1287777850.0, "cash": 20651757.0, "grams": 5,
                "since": "2026-11-25"}
        self.assertEqual(tn._room(room), ["<b>THE ROOM</b> (PAPER)", "130.8M toman: 5 g of gold and 2.1M cash, since 4 Azar"])
        self.assertEqual(tn._room(dict(room, since=None))[1], "130.8M toman: 5 g of gold and 2.1M cash")
        # under 0.1M toman of cash (1,000,000 rial) the room is all in gold, as before; so when the cash is not read
        for cash in (0.0, 999999.0, None):
            self.assertEqual(tn._room(dict(room, cash=cash))[1], "130.8M toman, all in gold (5 g) since 4 Azar")
        self.assertEqual(tn._room(dict(room, cash=1000000.0))[1][-18:], "0.1M cash, since 4 Azar"[-18:])
        # the Afran line: the cash from 0.1M toman; the gold is the residual of the printed figures, so the parts
        # add up exactly on what is printed and the gold's value is never dropped
        def twin(gold, afran, cash):
            return tn._room(dict(room, gold=gold, afran=afran, cash=cash, total=gold + afran + cash, grams=3,
                                 since="2026-11-01"))[1]
        self.assertEqual(twin(750e6, 520e6, 20e6), "75.0M toman in gold (3 g), 52.0M in Afran (fixed income) "
                                                   "and 2.0M cash since 10 Aban · total 129.0M")
        self.assertEqual(twin(752420190.0, 524491240.0, 21000000.0),         # 75.2 + 52.4 + 2.1 = 129.7: gold 75.3
                         "75.3M toman in gold (3 g), 52.4M in Afran (fixed income) and 2.1M cash since 10 Aban · "
                         "total 129.8M")
        self.assertEqual(twin(750e6, 520e6, 0.5e6), "75.0M toman in gold (3 g), 52.0M in Afran (fixed income) "
                                                    "since 10 Aban · total 127.0M")
        self.assertEqual(twin(752420190.0, 524491240.0, 0.0),                 # 52.4 + 75.3 = 127.7
                         "75.3M toman in gold (3 g), 52.4M in Afran (fixed income) since 10 Aban · total 127.7M")
        # the sum holds exactly on the printed figures, whatever the row: no "N g of gold" in this branch
        import random
        rng = random.Random(7)
        for _ in range(300):
            g, a_, c = (rng.uniform(1e8, 2e9), rng.uniform(1e8, 1e9), rng.choice((0.0, rng.uniform(0, 5e7))))
            line = twin(g, a_, c)
            self.assertNotIn("g of gold", line.replace(" g)", ""))
            figs = [float(x) for x in re.findall(r"(\d[\d,]*\.\d)M", line)]
            parts, total = figs[:-1], figs[-1]
            self.assertAlmostEqual(sum(parts), total, places=6, msg=line)
        # every number is the PAPER row's: total (value), grams (holding) and cash
        for part in ("130.8", "5 g", "2.1M"):
            self.assertIn(part, tn._room(room)[1])

    def test_33_the_nightly_room_carries_the_rows_cash(self):
        import main
        from analysis import paper
        from database.models import PaperAccount, PaperActivity
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        session = sessionmaker(bind=engine)()
        try:
            account = PaperAccount(name=paper.ROOM, policy="room", venue="Daric", start_cash=1.35e9, started_at=datetime(2026, 10, 5))
            session.add(account)
            session.flush()
            session.add(PaperActivity(account_id=account.id, at=datetime(2026, 11, 25, 9, 0), local_date=date(2026, 11, 25),
                                      kind="TRADE", action="BUY", grams=5, price=255528140, cash=20651757, holding=5,
                                      value=1308429607, trade_no=1))
            session.flush()
            room = main._nightly_room(session)
            self.assertEqual((room["total"], room["cash"], room["grams"], room["since"]),
                             (1308429607.0, 20651757.0, 5, "2026-11-25"))
            self.assertAlmostEqual(room["gold"], 1308429607.0 - 20651757.0)
        finally:
            session.close()


class TheRange(unittest.TestCase):
    """NEXT 3 DAYS as R&D registered it (RD_PREDICTION 9.1, rd-orderflow 7e7ef80; the owner, 2027-01-02): the range and, in a fast
    week, the speed line. tests/fixtures/next3_checks.json holds R&D's three check nights."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "fixtures", "next3_checks.json"),
                  encoding="utf-8") as f:
            cls.checks = json.load(f)

    def line(self, night):
        c = self.checks["nights"][night]
        return nightly.three_day_line(c["base"], c["sigma"], None, nightly.recent_closes(c["closes"], night))

    def test_40_the_three_check_nights_reproduce_what_r_and_d_got(self):
        for night, want in self.checks["expected"].items():
            t = self.line(night)
            self.assertEqual(round(t["speed"], 2), want["speed"], night)
            self.assertEqual(t["fast"], want["fast"], night)
            if "floor_m" in want:
                self.assertEqual((round(t["floor"] / 1e7, 2), round(t["high"] / 1e7, 2)), (want["floor_m"], want["high_m"]), night)
        self.assertEqual(self.line("2026-12-14")["chance_inside_fast"], 70)
        self.assertIsNone(self.line("2026-12-27")["chance_inside_fast"])

    def test_41_the_fast_line_prints_only_when_the_market_is_fast(self):
        closes = lambda night: nightly.recent_closes(self.checks["nights"][night]["closes"], night)
        c = self.checks["nights"]["2026-12-14"]
        t = nightly.three_day_line(c["base"], c["sigma"], None, closes("2026-12-14"))
        self.assertTrue(t["fast"] and t["chance_inside_fast"] == 70, "the fast week is still found and recorded")
        v = view()
        v["three_day"] = t
        text = tn.build_nightly_message(v)
        for gone in ("moving faster", "stayed inside this range", "usually lands"):
            self.assertNotIn(gone, text, "the speed line is no longer printed either (2027-01-02, war)")
        self.assertFalse(hasattr(tn, "_next"), "NEXT 3 DAYS is gone from the surface")

    def test_42_the_three_day_line_is_still_computed_stored_and_scored_and_the_words_never_print(self):
        c = self.checks["nights"]["2027-01-01"]
        t = nightly.three_day_line(c["base"], c["sigma"], None, nightly.recent_closes(c["closes"], "2027-01-01"))
        self.assertEqual((round(t["floor"] / 1e7, 2), round(t["high"] / 1e7, 2), t["chance_inside"]), (24.49, 26.43, 80))
        v = view()
        v["three_day"] = t
        rows = nightly.forecast_rows(THURSDAY, v, datetime(2026, 11, 12, 17, 30))
        self.assertEqual([(r["forecaster"], r["version"]) for r in rows][:1], [("three_day", "v3")], "the record goes on")
        v["pull"], v["at"] = True, datetime(2027, 1, 2, 17, 5)
        self.assertNotIn("usually lands", tn.build_nightly_message(v))
        src_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
        for folder, _, files in os.walk(os.path.join(src_dir, "alerts")):
            for name in files:
                if name.endswith(".py"):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        source = f.read()
                    for words in ("usually lands between", "times in 10 since 2018", "moving faster than usual this week"):
                        self.assertNotIn(words, source, f"{name} prints a retired claim's words")

    def test_43_a_close_that_is_missing_is_no_speed_never_a_guess(self):
        rows = self.checks["nights"]["2027-01-01"]["closes"]
        self.assertEqual(len(nightly.recent_closes(rows, "2027-01-01")), 5)
        self.assertIsNone(nightly.recent_closes(rows[-4:], "2027-01-01"), "four closes are not five")
        self.assertIsNone(nightly.recent_closes(rows[:-1] + [dict(rows[-1], close=None)], "2027-01-01"), "a close without a number")
        self.assertIsNone(nightly.recent_closes(rows[:-1] + [dict(rows[-1], close=0)], "2027-01-01"))
        self.assertEqual(nightly.recent_closes(rows[:-1] + [dict(rows[-1], date="2027-01-01")], "2027-01-01")[-1], rows[-2]["close"],
                         "tonight's own candle is not a close before tonight")
        self.assertIsNone(nightly.recent_closes(rows, "2027-01-09"), "the newest close is more than four days old")
        self.assertIsNone(nightly.recent_closes(None, "2027-01-01"))
        c = self.checks["nights"]["2027-01-01"]
        t = nightly.three_day_line(c["base"], c["sigma"], None, None)
        self.assertEqual((t["speed"], t["fast"], t["chance_inside_fast"]), (None, None, None))
        self.assertIsNotNone(t["floor"], "the range still stands without a speed")
        self.assertIsNone(nightly.speed([1, 2, 3, 4], 5, 0.01))
        self.assertIsNone(nightly.speed([1, 2, 3, 4, 5], None, 0.01))

    def test_44_the_speed_has_a_floor_and_the_rows_carry_it(self):
        flat = [2.5e8] * 5
        self.assertAlmostEqual(nightly.speed(flat, 2.5e8, 0.014), 0.2, msg="a still market is 0.2 sigmas, not 0")
        rows = nightly.forecast_rows(date(2027, 1, 1), view(closes=self.checks["nights"]["2026-12-14"]["closes"] and
                                     nightly.recent_closes(self.checks["nights"]["2026-12-14"]["closes"], "2026-12-14")),
                                     datetime(2027, 1, 1, 17, 30))
        forecast = rows[0]["forecast"]
        self.assertEqual(rows[0]["version"], "v3")
        self.assertIsInstance(forecast["speed"], float)
        self.assertIn(forecast["fast"], (True, False))
        self.assertEqual(forecast["chance_inside_fast"], 70 if forecast["fast"] else None)


if __name__ == "__main__":
    unittest.main(verbosity=1)
