"""The gold funds' morning follow-up (analysis/funds_followup.py, alerts/telegram_nightly.py, main._funds_followup;
SP_D_HANDOFF.md 130.11, 130.12; the owner, 2026-12-22). The renders of the nights of 12-19 and 12-20 and the mornings after
them are fixtures: tests/fixtures/funds_days_1219_1220.json holds the funds' daily totals of the real record (the seed and
TSETMC's own days) from 2025-09-02 to 2026-12-21. An in-memory database; no network.

    python tests/test_funds_followup.py
"""

import contextlib
import io
import json
import os
import re
import sys
import unittest
from datetime import date, datetime, timedelta

sys.path.insert(0, "src")
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from sqlalchemy import event  # noqa: E402

import main  # noqa: E402
from alerts import telegram_nightly as tn  # noqa: E402
from analysis import funds_followup as ff  # noqa: E402
from analysis import nightly  # noqa: E402
from database.connection import Base, get_session, init_db  # noqa: E402
from database.models import IranNodeReading  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FLOWS = {date.fromisoformat(k): v for k, v in json.load(open(os.path.join(HERE, "fixtures", "funds_days_1219_1220.json"),
                                                            encoding="utf-8")).items()}


def utc(day, hour, minute=0):
    """UTC time of Tehran `day` at hour:minute (Tehran is UTC+3:30)."""
    return datetime.combine(day, datetime.min.time()) + timedelta(hours=hour, minutes=minute) - timedelta(hours=3, minutes=30)


def block_at(night, with_session):
    """NIGHT's funds block at 21:00 of `night`, the session of that day in or not."""
    flows = {d: v for d, v in FLOWS.items() if d <= night and (with_session or d < night)}
    funds = nightly.funds_view(flows, night, "traded")
    return funds, tn._funds_block({"funds": funds, "funds_line": None})


LAST_WEEK = ("Too early to call this week (it closes Wednesday). Last week (21–25 Azar), sellers' per-head amount was 1.94 "
             "times the buyers' (typical 1.64): above usual, big holders were selling.")


class TheRenders(unittest.TestCase):
    def test_night_of_12_19_saturday_session_not_in(self):
        _, lines = block_at(date(2026, 12, 19), with_session=False)
        self.assertEqual(lines, [
            "<b>GOLD FUNDS</b> · no session of this week read yet",
            LAST_WEEK,
            "<i>Saturday's session is not published yet; its figures follow in a short message tomorrow morning.</i>"])

    def test_morning_of_12_20_carries_saturdays_session(self):
        funds, _ = block_at(date(2026, 12, 19), with_session=True)
        self.assertEqual(tn.build_funds_followup(funds, date(2026, 12, 19)).split("\n"), [
            "<i>Saturday's session is included here: it was not published when last night's report went out.</i>",
            "<b>GOLD FUNDS</b> · this week so far, Sat 28 Azar (1 session)",
            "Money: individuals took out 825B toman; a usual first session brings 320B in",
            "Buyers: 61,690 a day, as usual",
            "Per head: sellers 251M toman, buyers 129M",
            LAST_WEEK])

    def test_night_of_12_20_sunday_session_not_in_the_fragment_is_said_once(self):
        _, lines = block_at(date(2026, 12, 20), with_session=False)
        self.assertEqual(lines, [
            "<b>GOLD FUNDS</b> · this week so far, Sat 28 Azar (1 session)",
            "Money: individuals took out 825B toman; a usual first session brings 320B in",
            "Buyers: 61,690 a day, as usual",
            "Per head: sellers 251M toman, buyers 129M",
            LAST_WEEK,
            "<i>Sunday's session is not published yet; its figures follow in a short message tomorrow morning.</i>"])
        self.assertNotIn("not read yet", "\n".join(lines))

    def test_morning_of_12_21_carries_sundays_session(self):
        funds, _ = block_at(date(2026, 12, 20), with_session=True)
        self.assertEqual(tn.build_funds_followup(funds, date(2026, 12, 20)).split("\n"), [
            "<i>Sunday's session is included here: it was not published when last night's report went out.</i>",
            "<b>GOLD FUNDS</b> · this week so far, Sat 28 – Sun 29 Azar (2 sessions)",
            "Money: individuals took out 932B toman; the usual first 2 sessions bring 678B in",
            "Buyers: 57,891 a day, as usual",
            "Per head: sellers 238M toman, buyers 110M",
            LAST_WEEK])

    def test_a_night_with_its_session_says_nothing_of_a_missing_one(self):
        _, lines = block_at(date(2026, 12, 20), with_session=True)
        self.assertNotIn("not published yet", "\n".join(lines))
        self.assertNotIn("follow", "\n".join(lines))

    def test_thursday_and_friday_have_no_session_to_wait_for(self):
        thursday = date(2026, 12, 17)
        funds = nightly.funds_view({d: v for d, v in FLOWS.items() if d <= thursday}, thursday)
        self.assertFalse(funds["today_missing"])
        self.assertNotIn("not published", "\n".join(tn._funds_block({"funds": funds, "funds_line": None})))

    def test_a_closed_week_in_the_morning_has_no_forecast_sentence(self):
        wednesday = date(2026, 12, 16)
        funds = nightly.funds_view({d: v for d, v in FLOWS.items() if d <= wednesday}, wednesday)
        self.assertTrue(funds["closed"] and funds["zone"])
        text = tn.build_funds_followup(funds, wednesday)
        self.assertIn("Wednesday's session is included here", text)
        self.assertIn("Sellers' per-head amount", text)
        for forecast in ("Next trade week", "to close lower", "chance", "Too early"):
            self.assertNotIn(forecast, text)
        # no word the reader has not met: every word after the follow-up's own first line is in NIGHT's block of that day
        sys.path.insert(0, os.path.join(HERE, "..", "kpi"))
        import kpi_nightly
        three = nightly.three_day_line(251_577_090.0, kpi_nightly.SIGMA, funds["chance_zone"])
        line = nightly.funds_line(funds, three)
        self.assertIsNotNone(line, "NIGHT's own Wednesday block carries the forecast sentence")
        night = "\n".join(tn._funds_block({"funds": funds, "funds_line": line}))
        self.assertIn("Next trade week", night)
        words = lambda s: set(re.findall(r"[A-Za-z']+", s))
        morning = "\n".join(text.split("\n")[1:])
        self.assertEqual(words(morning) - words(night), set(), "only words NIGHT printed that night")
        self.assertIn(tn.NOW_WORDS[funds["zone"]], night)
        self.assertEqual(morning.count("Sellers' per-head amount"), 1)

    def test_the_message_and_the_nightly_text_go_through_the_same_block(self):
        night = date(2026, 12, 20)
        funds = nightly.funds_view({d: v for d, v in FLOWS.items() if d < night}, night, "traded")
        sys.path.insert(0, os.path.join(HERE, "..", "kpi"))
        import kpi_nightly                      # its complete NIGHT view, for the whole message
        text = tn.build_nightly_message(kpi_nightly.view(funds, at=utc(night, 21)))
        self.assertEqual(text.count(tn.PENDING.format("Sunday")), 1)
        self.assertNotIn("not read yet", text)


class TheState(unittest.TestCase):
    def pending(self, day=date(2026, 12, 20)):
        funds = nightly.funds_view({d: v for d, v in FLOWS.items() if d < day}, day, "traded")
        state = {}
        self.assertIsNotNone(ff.note(state, funds, utc(day, 21)))
        return state

    def test_a_night_lacking_its_session_leaves_the_follow_up_pending(self):
        state = self.pending()
        self.assertEqual(state[ff.KEY]["day"], "2026-12-20")
        self.assertFalse(state[ff.KEY]["sent"])

    def test_a_night_with_its_session_and_a_weekend_night_leave_nothing(self):
        state = {}
        day = date(2026, 12, 20)
        self.assertIsNone(ff.note(state, nightly.funds_view({d: v for d, v in FLOWS.items() if d <= day}, day), utc(day, 21)))
        thursday = date(2026, 12, 17)
        self.assertIsNone(ff.note(state, nightly.funds_view({d: v for d, v in FLOWS.items() if d <= thursday}, thursday), utc(thursday, 21)))
        self.assertIsNone(ff.note(state, None, utc(day, 21)))
        self.assertEqual(state, {})

    def test_the_evening_waits_and_the_morning_tries_until_noon_then_gives_up(self):
        state, day = self.pending(), date(2026, 12, 20)
        self.assertEqual(ff.step(state, utc(day, 21, 30))[0], "wait")
        nxt = day + timedelta(days=1)
        for hour in (6, 7, 10, 11):                  # the old first run and the new window's
            self.assertEqual(ff.step(state, utc(nxt, hour))[0], "try", hour)
        action, pending = ff.step(state, utc(nxt, 12))
        self.assertEqual((action, pending["day"]), ("give_up", "2026-12-20"))
        self.assertNotIn(ff.KEY, state, "given up: nothing is asked again")
        self.assertEqual(ff.step(state, utc(nxt, 13))[0], "wait")

    def test_a_day_late_is_given_up_not_tried(self):
        state = self.pending()
        self.assertEqual(ff.step(state, utc(date(2026, 12, 22), 7))[0], "give_up")

    def test_sent_is_sent_once(self):
        state, nxt = self.pending(), date(2026, 12, 21)
        ff.mark_sent(state, 77, utc(nxt, 7))
        self.assertEqual(state[ff.KEY]["message_id"], 77)
        self.assertEqual(ff.step(state, utc(nxt, 8))[0], "wait")
        self.assertEqual(ff.step(state, utc(nxt, 11))[0], "wait")

    def test_a_new_night_replaces_an_old_follow_up(self):
        state = self.pending(date(2026, 12, 19))
        later = date(2026, 12, 20)
        ff.note(state, nightly.funds_view({d: v for d, v in FLOWS.items() if d < later}, later, "traded"), utc(later, 21))
        self.assertEqual(state[ff.KEY]["day"], "2026-12-20")


class TheRun(unittest.TestCase):
    """main._funds_followup against an in-memory database: the phone's rows, a fake Telegram."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.session = get_session()
        self.statements, self.sent = [], []
        self.hook = lambda conn, cursor, statement, *a: self.statements.append(statement)
        event.listen(self.session.get_bind(), "before_cursor_execute", self.hook)
        self.saved = (tn.send_nightly, main._nightly_on, main._fund_days, main.get_session)
        tn.send_nightly = lambda text: self.sent.append(text) or (4242 if self.accept else False)
        self.accept = True
        main._nightly_on = lambda config=None: True
        main._fund_days = lambda session: {d: v for d, v in FLOWS.items() if d <= date(2026, 12, 20)}
        main.get_session = lambda: get_session()
        self.state = {}
        night = date(2026, 12, 20)
        ff.note(self.state, nightly.funds_view({d: v for d, v in FLOWS.items() if d < night}, night, "traded"), utc(night, 21))

    def tearDown(self):
        tn.send_nightly, main._nightly_on, main._fund_days, main.get_session = self.saved
        event.remove(self.session.get_bind(), "before_cursor_execute", self.hook)
        for table in reversed(Base.metadata.sorted_tables):
            self.session.execute(table.delete())
        self.session.commit()
        self.session.close()

    def funds_in(self, count, day="20261220", start=0):
        self.session.add_all(IranNodeReading(
            node="s10", source="tsetmc", instrument=f"CLIENTTYPE_{k:04d}", observed_at=utc(date(2026, 12, 20), 22, 5), status="OK",
            detail=day, payload={"buy_I_Value": 1e9 * (k + 1), "buy_I_Count": 100, "sell_I_Value": 2e9, "sell_I_Count": 90})
            for k in range(start, start + count))
        self.session.commit()

    def run_at(self, now):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main._funds_followup(now, self.state, {})
        return out.getvalue()

    def test_when_the_session_is_in_the_block_goes_once(self):
        self.funds_in(19)
        said = self.run_at(utc(date(2026, 12, 21), 7))
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(self.sent[0].startswith("<i>Sunday's session is included here: it was not published when last night's "
                                                "report went out.</i>\n<b>GOLD FUNDS</b> · this week so far, Sat 28 – Sun 29 Azar"))
        self.assertTrue(self.state[ff.KEY]["sent"])
        self.assertIn("FUNDS follow-up sent: Sunday 2026-12-20", said)
        self.assertIn("characters, message 4242", said)
        self.assertNotIn("GOLD FUNDS", said, "the log keeps lengths, never the text")
        for hour in (8, 10, 11, 12):
            self.run_at(utc(date(2026, 12, 21), hour))
        self.assertEqual(len(self.sent), 1, "sent once")

    def test_a_refused_message_is_sent_by_the_next_run(self):
        self.funds_in(19)
        self.accept = False
        self.run_at(utc(date(2026, 12, 21), 7))
        self.assertFalse(self.state[ff.KEY]["sent"])
        self.accept = True
        self.run_at(utc(date(2026, 12, 21), 10))
        self.assertTrue(self.state[ff.KEY]["sent"])
        self.assertEqual(len(self.sent), 2)

    def test_the_session_arriving_late_in_the_morning_is_sent_by_that_run(self):
        morning = date(2026, 12, 21)
        self.assertIn("has 0 funds", self.run_at(utc(morning, 7)))
        self.funds_in(14)
        self.assertIn("has 14 funds", self.run_at(utc(morning, 10)))
        self.assertEqual(self.sent, [])
        self.funds_in(5, start=14)
        self.run_at(utc(morning, 11))
        self.assertEqual(len(self.sent), 1)

    def test_the_give_up_path_logs_and_sends_nothing(self):
        morning = date(2026, 12, 21)
        self.funds_in(14)
        for hour in (7, 10, 11):
            self.run_at(utc(morning, hour))
        said = self.run_at(utc(morning, 12))
        self.assertIn("FUNDS follow-up: Sunday 2026-12-20 still not published at 12:00; given up", said)
        self.assertEqual(self.sent, [])
        self.assertNotIn(ff.KEY, self.state)
        self.run_at(utc(morning, 13))
        self.assertEqual(self.sent, [], "given up: not asked again")

    def test_a_wednesday_the_phone_says_was_a_traded_day_without_its_flow_says_pending_then_gives_up_quietly(self):
        wednesday = date(2026, 12, 23)                    # as if it had traded and TSETMC had not published its flow
        self.state.clear()
        funds = nightly.funds_view({d: v for d, v in FLOWS.items() if d <= date(2026, 12, 20)}, wednesday, "traded")
        self.assertTrue(funds["today_missing"])
        self.assertIn("Wednesday's session is not published yet", "\n".join(tn._funds_block({"funds": funds, "funds_line": None})))
        ff.note(self.state, funds, utc(wednesday, 21))
        morning = wednesday + timedelta(days=1)
        for hour in (7, 10, 11):
            self.run_at(utc(morning, hour))
        self.assertIn("given up", self.run_at(utc(morning, 12)))
        self.assertEqual(self.sent, [])

    def test_the_probe_reads_no_payload_while_the_session_is_missing(self):
        self.funds_in(14)
        self.statements.clear()
        self.run_at(utc(date(2026, 12, 21), 7))
        reads = [s for s in self.statements if "iran_node_readings" in s]
        self.assertTrue(reads, "the probe asked")
        for statement in reads:
            self.assertIn("count(", statement.lower())
            self.assertNotIn("payload", statement, "a COUNT, never the day's records")

    def test_nothing_is_asked_in_the_evening_or_without_a_pending_follow_up(self):
        self.funds_in(19)
        self.statements.clear()
        self.run_at(utc(date(2026, 12, 20), 21, 30))
        self.state.pop(ff.KEY)
        self.run_at(utc(date(2026, 12, 21), 7))
        self.assertEqual(self.statements, [])
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
