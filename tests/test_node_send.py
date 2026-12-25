"""The phone's send to Neon (iran_node/node.py send, send_again, deliver; SP_D_HANDOFF.md 130.17): one connection for the
run, a failure that may pass is tried again, a row that arrived whose answer was lost is never stored twice, a run sends
for a bounded time and the rows it could not send stay in order for the next. No network and no Neon.

    python tests/test_node_send.py
"""

import json
import os
import sys
import unittest

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "iran_node"))
import node  # noqa: E402

URL = "postgresql://iran_node:x@ep-test.example.neon.tech/db"


def row(n):
    return {"node": "phone", "source": "s", "instrument": "i", "observed_at": f"2026-12-25T10:{n:02d}:00", "bid": None,
            "ask": None, "value": float(n), "status": "OK", "detail": "", "payload": None}


class Reply:
    def __init__(self, status=200, code=None, message=""):
        self.status_code = status
        self._body = {"code": code, "message": message} if code else {}
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


class Http:
    """A fake Session over a Neon that keeps a table with the identity key; `script` is what each call does first."""

    def __init__(self, script=()):
        self.script = list(script)
        self.table = []
        self.calls = 0
        self.timeouts = []

    def post(self, url, timeout=None, headers=None, data=None):
        self.calls += 1
        self.timeouts.append(timeout)
        step = self.script.pop(0) if self.script else None
        params = json.loads(data)["params"]
        key = tuple(params[:4]) + (params[node.COLUMNS.index("detail")],)
        if step == "lost":                       # the row arrives, the answer does not
            if key not in [k for k, _ in self.table]:
                self.table.append((key, params))
            raise requests.exceptions.ReadTimeout("answer lost")
        if isinstance(step, Exception):
            raise step
        if isinstance(step, Reply):
            return step
        if key in [k for k, _ in self.table]:
            return Reply(409, "23505", f'duplicate key value violates unique constraint "{node.IDENTITY}"')
        self.table.append((key, params))
        return Reply()


class Clock:
    def __init__(self):
        self.t = 0.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def run(rows, script=(), clock=None):
    http, clock = Http(script), clock or Clock()
    result = node.deliver(rows, URL, http, clock.sleep, clock)
    return http, clock, result


class TheSend(unittest.TestCase):
    def test_a_clean_run_sends_every_row_once_on_the_one_connection(self):
        http, clock, (sent, dup, unsent, refused, failure) = run([row(1), row(2), row(3)])
        self.assertEqual((sent, dup, unsent, refused, failure), (3, 0, [], [], None))
        self.assertEqual(http.calls, 3)
        self.assertEqual(clock.slept, [])

    def test_the_timeout_is_longer_to_connect_than_before(self):
        http, _, _ = run([row(1)])
        self.assertEqual(http.timeouts, [node.SEND_TIMEOUT])
        self.assertGreater(node.SEND_TIMEOUT[0], 10)

    def test_a_timeout_is_tried_again_and_sent(self):
        http, clock, (sent, dup, unsent, refused, failure) = run([row(1)], [requests.exceptions.ConnectTimeout("t")])
        self.assertEqual((sent, unsent, failure), (1, [], None))
        self.assertEqual(http.calls, 2)
        self.assertEqual(clock.slept, [node.SEND_WAITS[0]])

    def test_a_broken_connection_and_a_5xx_and_a_429_are_tried_again(self):
        script = [requests.exceptions.ConnectionError("reset"), Reply(503, None)]
        http, clock, (sent, _, unsent, _, failure) = run([row(1)], script)
        self.assertEqual((sent, unsent, failure), (1, [], None))
        self.assertEqual(clock.slept, list(node.SEND_WAITS))
        http, clock, (sent, _, unsent, _, failure) = run([row(1)], [Reply(429, None)])
        self.assertEqual((sent, unsent, failure), (1, [], None))

    def test_the_attempts_are_bounded_and_the_row_and_those_behind_it_stay_in_order(self):
        script = [requests.exceptions.ReadTimeout("t")] * node.SEND_ATTEMPTS
        http, clock, (sent, dup, unsent, refused, failure) = run([row(1), row(2), row(3)], script)
        self.assertEqual(sent, 0)
        self.assertEqual([r["value"] for r in unsent], [1.0, 2.0, 3.0])
        self.assertEqual(http.calls, node.SEND_ATTEMPTS)               # the rows behind were not tried this run
        self.assertIn("ReadTimeout", failure)

    def test_a_row_whose_answer_was_lost_is_not_stored_twice(self):
        http, _, (sent, dup, unsent, refused, failure) = run([row(1), row(2)], ["lost"])
        self.assertEqual(len(http.table), 2)                           # two rows in Neon, not three
        self.assertEqual((sent, dup, unsent, failure), (1, 1, [], None))   # the lost one reads as already there

    def test_a_row_sent_a_whole_run_ago_and_sent_again_from_the_spool_is_not_stored_twice(self):
        http, _, _ = run([row(1)])
        again = node.deliver([row(1), row(2)], URL, http, lambda s: None, Clock())
        self.assertEqual(len(http.table), 2)
        self.assertEqual(again[:2], (1, 1))

    def test_a_refused_row_is_set_aside_and_the_next_rows_go(self):
        script = [Reply(400, "22P02", "invalid input syntax")]
        http, _, (sent, dup, unsent, refused, failure) = run([row(1), row(2)], script)
        self.assertEqual((sent, unsent, failure), (1, [], None))
        self.assertEqual(len(refused), 1)
        self.assertEqual(refused[0]["value"], 1.0)
        self.assertIn("22P02", refused[0]["refused"])
        self.assertEqual(http.calls, 2)                                # no retry of a refusal

    def test_another_unique_constraint_is_still_a_refusal(self):
        script = [Reply(409, "23505", 'duplicate key value violates unique constraint "other_key"')]
        _, _, (sent, dup, unsent, refused, failure) = run([row(1)], script)
        self.assertEqual((sent, dup, len(refused)), (0, 0, 1))

    def test_an_unexpected_answer_is_not_retried_and_ends_the_run(self):
        http, _, (sent, _, unsent, _, failure) = run([row(1), row(2)], [Reply(401, None)])
        self.assertEqual(http.calls, 1)
        self.assertEqual(len(unsent), 2)
        self.assertIn("401", failure)

    def test_the_budget_ends_the_run_and_keeps_the_rest(self):
        clock = Clock()
        rows = [row(n) for n in range(1, 6)]

        class Slow(Http):
            def post(self, *a, **k):
                clock.t += node.SEND_BUDGET / 2 + 1                    # each row takes over half the budget
                return super().post(*a, **k)
        http = Slow()
        sent, dup, unsent, refused, failure = node.deliver(rows, URL, http, clock.sleep, clock)
        self.assertEqual(sent, 2)
        self.assertEqual([r["value"] for r in unsent], [3.0, 4.0, 5.0])
        self.assertIn("budget", failure)

    def test_a_retry_does_not_wait_past_the_budget(self):
        clock = Clock()
        clock.t = node.SEND_BUDGET - 1
        http = Http([requests.exceptions.ReadTimeout("t")] * 3)
        # the clock starts inside deliver at t, so the deadline is a whole budget on: use send_again directly
        with self.assertRaises(requests.exceptions.ReadTimeout):
            node.send_again(row(1), URL, http, clock.sleep, clock, deadline=clock.t + 1)
        self.assertEqual(clock.slept, [])

    def test_the_longest_run_ends_well_before_the_next(self):
        """Every attempt of every row at its full timeout, budget spent: the run is bounded by the budget plus one row."""
        one_row = node.SEND_ATTEMPTS * sum(node.SEND_TIMEOUT) + sum(node.SEND_WAITS)
        self.assertLess(node.SEND_BUDGET + one_row, 15 * 60 / 2)

    def test_a_run_with_nothing_to_send_is_quiet(self):
        _, _, result = run([])
        self.assertEqual(result, (0, 0, [], [], None))

    def test_the_source_has_one_session_and_no_per_row_post(self):
        with open(os.path.join(HERE, "..", "iran_node", "node.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("requests.Session()", src)
        self.assertEqual(src.count("(http or requests).post("), 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
