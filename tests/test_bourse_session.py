"""NIGHT on a day the funds' bourse was closed (SP_D_HANDOFF.md 130.17; the owner, 2026-12-25): the phone's evidence of the day
(iran_node/node.read_session, database.repository.get_session_evidence, analysis/nightly.session_state), the funds' view and the
message's three states (traded and not published, closed, unknown), and the follow-up that only a traded day leaves. The
test cases are the closures of Tuesday 2026-12-22 (announced the day before) and Wednesday 12-23 (a public holiday).

    python tests/test_bourse_session.py
"""

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "iran_node"))
os.environ.setdefault("DATABASE_URL", "sqlite://")
from alerts import telegram_nightly as tn        # noqa: E402
from analysis import funds_followup as ff        # noqa: E402
from analysis import nightly                     # noqa: E402
import node                                      # noqa: E402

with open(os.path.join(HERE, "fixtures", "funds_days_1219_1220.json"), encoding="utf-8") as _f:
    FLOWS = {date.fromisoformat(k): v for k, v in json.load(_f).items()}
FLOWS[date(2026, 12, 21)] = [x * 1.1 for x in FLOWS[date(2026, 12, 20)]]    # Monday: a session made from Sunday's, for the shape
with open(os.path.join(HERE, "fixtures", "tsetmc_daily_lists_1222.json"), encoding="utf-8") as _f:
    LISTS = json.load(_f)                                                   # the real daily records of three funds, as of 12-22
TUESDAY, WEDNESDAY = date(2026, 12, 22), date(2026, 12, 23)


def utc(day, hour, minute=0):
    return datetime.combine(day, datetime.min.time()) + timedelta(hours=hour, minutes=minute) - timedelta(hours=3, minutes=30)


def before(day):
    return {d: v for d, v in FLOWS.items() if d < day}


def block(funds):
    return "\n".join(tn._funds_block({"funds": funds, "funds_line": None}))


class TheState(unittest.TestCase):
    def test_traded_closed_unknown(self):
        s = nightly.session_state
        self.assertEqual(s(91013.0, 3, 0), "traded")
        self.assertEqual(s(None, 0, 40), "traded", "a fund seen trading in its session says so too")
        self.assertEqual(s(0.0, 3, 0), "closed")
        self.assertEqual(s(0.0, 2, 0), "closed")
        self.assertEqual(s(0.0, 1, 0), "unknown", "one fund answering is not enough to say the bourse was shut")
        self.assertEqual(s(None, 0, 0), "unknown", "the phone wrote nothing")
        self.assertEqual(s(0.0, 3, 5), "traded", "a live reading of the day outweighs the count")
        self.assertEqual(s(None, 3, 0), "unknown")

    def test_the_saved_records_of_12_22_and_12_23(self):
        """TSETMC's own records of three funds as of 12-22: the closure of 12-22 is a row of 0, 12-23 has no row at all."""
        def trades(code, day):
            return max([x["zTotTran"] for x in LISTS[code] if str(x["dEven"]) == day.strftime("%Y%m%d")] or [0.0])
        for day, expected in ((date(2026, 12, 21), "traded"), (date(2026, 12, 20), "traded"), (date(2026, 12, 19), "traded"),
                              (date(2026, 12, 16), "traded"), (TUESDAY, "closed"), (WEDNESDAY, "closed")):
            counts = [trades(code, day) for code in LISTS]
            self.assertEqual(nightly.session_state(max(counts), len(counts), 0), expected, day)


class TheView(unittest.TestCase):
    def test_a_traded_day_without_its_flow_keeps_todays_wording(self):
        funds = nightly.funds_view(before(TUESDAY), TUESDAY, "traded")
        self.assertTrue(funds["today_missing"])
        self.assertEqual(funds["session"], "traded")
        self.assertIn(tn.PENDING.format("Tuesday"), block(funds))
        self.assertIsNotNone(ff.note({}, funds, utc(TUESDAY, 21)))

    def test_a_closed_tuesday_is_not_a_missing_session_and_promises_nothing(self):
        funds = nightly.funds_view(before(TUESDAY), TUESDAY, "closed")
        self.assertFalse(funds["today_missing"])
        self.assertTrue(funds["shut"])
        self.assertFalse(funds["closed"], "Wednesday is still ahead: the week is not over")
        text = block(funds)
        for words in ("not read yet", "not published", "tomorrow", "follow"):
            self.assertNotIn(words, text)
        self.assertIn("this week so far", text)
        self.assertEqual(funds["n"], 3)
        state = {}
        self.assertIsNone(ff.note(state, funds, utc(TUESDAY, 21)))
        self.assertEqual(state, {}, "no follow-up is noted")

    def test_a_closed_wednesday_ends_the_week_on_its_three_sessions(self):
        flows = {d: v for d, v in FLOWS.items() if d <= date(2026, 12, 21)}
        funds = nightly.funds_view(flows, WEDNESDAY, "closed")
        self.assertFalse(funds["today_missing"])
        self.assertTrue(funds["closed"] and funds["zone"], "a week of three sessions that has ended is read as a week")
        text = block(funds)
        for words in ("not read yet", "not published", "tomorrow", "follow", "closes Wednesday"):
            self.assertNotIn(words, text)
        self.assertIsNone(ff.note({}, funds, utc(WEDNESDAY, 21)))
        same = nightly.funds_view({d: v for d, v in FLOWS.items() if d <= date(2026, 12, 21)}, date(2026, 12, 21), "closed")
        self.assertFalse(same["shut"], "a day with its session in was never shut")

    def test_when_the_phone_could_not_say_nothing_is_promised(self):
        for session in ("unknown", None):
            funds = nightly.funds_view(before(TUESDAY), TUESDAY, session)
            self.assertTrue(funds["today_missing"])
            self.assertEqual(funds["session"], "unknown")
            text = block(funds)
            self.assertIn("Tuesday's not read yet", text, "the header's own clause stays: a fact, not a promise")
            for words in ("tomorrow", "follow", "not published yet"):
                self.assertNotIn(words, text)
            state = {}
            self.assertIsNone(ff.note(state, funds, utc(TUESDAY, 21)))
            self.assertEqual(state, {})

    def test_the_whole_message_on_a_closed_day(self):
        sys.path.insert(0, os.path.join(HERE, "..", "kpi"))
        import kpi_nightly
        funds = nightly.funds_view(before(TUESDAY), TUESDAY, "closed")
        text = tn.build_nightly_message(kpi_nightly.view(funds, at=utc(TUESDAY, 21)))
        for words in ("not read yet", "tomorrow morning", "not published yet"):
            self.assertNotIn(words, text)
        self.assertIn("GOLD FUNDS", text)


class TheEvidence(unittest.TestCase):
    """database.repository.get_session_evidence on an in-memory database."""

    def setUp(self):
        from database.connection import Base, get_session, init_db
        init_db()
        self.session = get_session()
        from database import models
        self.models = models
        self.session.query(models.IranNodeReading).delete()
        self.session.commit()
        self.statements = []
        from sqlalchemy import event
        self.engine = self.session.get_bind()
        event.listen(self.engine, "before_cursor_execute", self._log)

    def tearDown(self):
        from sqlalchemy import event
        event.remove(self.engine, "before_cursor_execute", self._log)
        self.session.close()

    def _log(self, conn, cursor, statement, *a):
        self.statements.append(statement)

    def add(self, source, detail, value=None, status="OK", at=None, instrument="SESSION"):
        self.session.add(self.models.IranNodeReading(node="s10", source=source, instrument=instrument, observed_at=at or utc(TUESDAY, 19),
                                                     value=value, status=status, detail=detail, payload={"x": 1} if value is None else None))
        self.session.commit()

    def read(self, day=TUESDAY):
        from database.repository import get_session_evidence
        return get_session_evidence(self.session, day, utc(day, 0))

    def test_nothing_is_unknown(self):
        self.assertEqual(self.read(), (None, 0, 0))

    def test_a_closed_day_row(self):
        self.add("tsetmc_session", "20261222:3", 0.0)
        self.assertEqual(self.read(), (0.0, 3, 0))
        self.assertEqual(nightly.session_state(*self.read()), "closed")

    def test_a_traded_day_by_its_count_or_by_a_live_reading_of_the_day(self):
        self.add("tsetmc_session", "20261222:3", 91013.0)
        self.assertEqual(nightly.session_state(*self.read()), "traded")
        self.session.query(self.models.IranNodeReading).delete()
        self.add("tsetmc_live", "20261222-101500", None, instrument="CLIENTTYPE_1", at=utc(TUESDAY, 13))
        self.assertEqual(self.read(), (None, 0, 1))
        self.assertEqual(nightly.session_state(*self.read()), "traded")

    def test_other_days_other_sources_and_errors_are_not_evidence(self):
        self.add("tsetmc_session", "20261221:3", 91013.0, at=utc(date(2026, 12, 21), 19))
        self.add("tsetmc_live", "20261221-101500", None, instrument="CLIENTTYPE_1", at=utc(TUESDAY, 13))      # yesterday's price on a closed day
        self.add("tsetmc_live", "LIVE", None, status="ERROR", instrument="LIVE", at=utc(TUESDAY, 13))
        self.add("tsetmc_session", "20261222:3", 0.0, status="ERROR")
        self.assertEqual(self.read(), (None, 0, 0))
        self.assertEqual(nightly.session_state(*self.read()), "unknown")

    def test_the_latest_row_of_the_day_counts_and_no_payload_is_read(self):
        self.add("tsetmc_session", "20261222:1", 0.0, at=utc(TUESDAY, 19))
        self.add("tsetmc_session", "20261222:3", 0.0, at=utc(TUESDAY, 20))
        self.statements.clear()
        self.assertEqual(self.read(), (0.0, 3, 0))
        reads = [s for s in self.statements if "iran_node_readings" in s]
        self.assertTrue(reads)
        for statement in reads:
            self.assertNotIn("payload", statement)


class FakeTsetmc:
    """requests.get for TSETMC's daily record: a list per fund code, or an exception, or an empty answer."""

    def __init__(self, lists):
        self.lists, self.asked = lists, []

    def __call__(self, url, headers=None, timeout=None):
        code = url.split("/GetClosingPriceDailyList/")[1].split("/")[0]
        self.asked.append(url)
        answer = self.lists.get(code, "down")
        if answer == "down":
            raise ConnectionError("TSETMC slow")

        class Response:
            status_code = 200

            def json(self):
                return {"closingPriceDaily": answer}
        return Response()


class ThePhone(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = (node.STATE_FILE, node.requests.get)
        node.STATE_FILE = os.path.join(self.dir.name, "state.json")

    def tearDown(self):
        node.STATE_FILE, node.requests.get = self.saved
        self.dir.cleanup()

    def at(self, day, hour, minute=0):
        return utc(day, hour, minute).replace(tzinfo=timezone.utc)

    def run_at(self, lists, day, hour, minute=0, **kwargs):
        node.requests.get = FakeTsetmc(lists)
        return node.read_session(now=self.at(day, hour, minute), **kwargs), node.requests.get

    def test_the_real_closure_of_12_22_is_a_row_of_zero_trades(self):
        rows, fake = self.run_at(LISTS, TUESDAY, 19)
        row, = rows
        self.assertEqual((row["source"], row["instrument"], row["status"], row["value"], row["detail"]),
                         ("tsetmc_session", "SESSION", "OK", 0.0, "20261222:3"))
        self.assertEqual(row["payload"], {c: 0.0 for c, _ in node.SESSION_FUNDS})
        self.assertEqual(len(fake.asked), 3)
        self.assertEqual(nightly.session_state(row["value"], int(row["detail"].split(":")[1]), 0), "closed")

    def test_12_23_has_no_row_in_any_list_and_is_closed_too(self):
        rows, _ = self.run_at(LISTS, WEDNESDAY, 19)
        self.assertEqual((rows[0]["value"], rows[0]["detail"]), (0.0, "20261223:3"))

    def test_a_traded_day_carries_the_greatest_count(self):
        rows, _ = self.run_at(LISTS, date(2026, 12, 21), 20)
        self.assertEqual((rows[0]["value"], rows[0]["detail"]), (91013.0, "20261221:3"))
        self.assertEqual(rows[0]["payload"]["34144395039913458"], 91013.0)

    def test_it_is_asked_once_a_day_from_18_30_in_the_first_quarter_of_an_hour_saturday_to_wednesday(self):
        self.assertEqual(self.run_at(LISTS, TUESDAY, 18, 15)[0], [], "before 18:30")
        self.assertEqual(self.run_at(LISTS, TUESDAY, 19, 30)[0], [], "not in the first quarter")
        self.assertEqual(self.run_at(LISTS, date(2026, 12, 24), 19)[0], [], "Thursday")
        self.assertEqual(self.run_at(LISTS, date(2026, 12, 25), 19)[0], [], "Friday")
        self.assertTrue(self.run_at(LISTS, TUESDAY, 19)[0])
        again, fake = self.run_at(LISTS, TUESDAY, 20)
        self.assertEqual((again, fake.asked), ([], []), "written once: not asked again")
        self.assertTrue(self.run_at(LISTS, WEDNESDAY, 19)[0], "the next day is a new question")
        with open(node.STATE_FILE, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["session_done"], ["20261222", "20261223"])

    def test_testing_reads_any_minute_and_remembers_nothing(self):
        rows, _ = self.run_at(LISTS, TUESDAY, 10, 7, remember=False, any_minute=True)
        self.assertTrue(rows)
        self.assertFalse(os.path.exists(node.STATE_FILE))

    def test_fewer_than_two_funds_answering_with_no_trade_writes_nothing_and_asks_again_next_hour(self):
        one = {"34144395039913458": LISTS["34144395039913458"]}
        rows, _ = self.run_at(one, TUESDAY, 19)
        self.assertEqual(rows, [])
        if os.path.exists(node.STATE_FILE):
            with open(node.STATE_FILE, encoding="utf-8") as f:
                self.assertNotIn("20261222", f.read())
        self.assertEqual(self.run_at({}, TUESDAY, 19)[0], [], "TSETMC down: nothing")
        self.assertTrue(self.run_at(LISTS, TUESDAY, 20)[0], "the next hour it answers")

    def test_one_fund_that_has_traded_is_enough_for_a_traded_day(self):
        rows, _ = self.run_at({"34144395039913458": LISTS["34144395039913458"]}, date(2026, 12, 21), 19)
        self.assertEqual((rows[0]["value"], rows[0]["detail"]), (91013.0, "20261221:1"))

    def test_an_empty_list_is_not_an_answer(self):
        rows, _ = self.run_at({c: [] for c, _ in node.SESSION_FUNDS}, TUESDAY, 19)
        self.assertEqual(rows, [])

    def test_the_row_can_be_sent_as_every_other_row_is(self):
        rows, _ = self.run_at(LISTS, TUESDAY, 19)
        row = dict(rows[0], node="s10", observed_at=utc(TUESDAY, 19))
        params = [json.dumps(row[c]) if c == "payload" and row[c] is not None else row[c] for c in node.COLUMNS]
        self.assertEqual(len(params), len(node.COLUMNS))
        json.dumps(params, default=str)

    def test_main_keeps_a_failing_session_read_from_costing_the_other_readings(self):
        import inspect
        source = inspect.getsource(node.main)
        self.assertIn("read_session(remember=not testing, any_minute=testing)", source)
        self.assertIn("tsetmc session failed", source)


if __name__ == "__main__":
    unittest.main()
