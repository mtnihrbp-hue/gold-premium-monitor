import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from alerts import telegram
from alerts.telegram import send_alert as send_telegram_alert


class TestAlertRouting(unittest.TestCase):
    def setUp(self):
        self.signal = {
            "signal": "BUY",
            "reason": "legacy threshold",
        }
        self.state_wait = SimpleNamespace(
            final_decision="WAIT",
            reason="Candidate conditions are not confirmed.",
            valuation="CHEAP",
            momentum="WEAKENING",
            premium_direction="DISCOUNT_NARROWING",
            structure="DISCOUNT_DOMINANT",
            conflict="CAUTION",
            candidate_decision="WAIT",
        )
        self.state_buy = SimpleNamespace(
            final_decision="BUY",
            reason="Final decision confirmed.",
            valuation="CHEAP",
            momentum="IMPROVING",
            premium_direction="DISCOUNT_WIDENING",
            structure="DISCOUNT_DOMINANT",
            conflict="SUPPORTIVE",
            candidate_decision="BUY",
        )
        self.markets = {}

    @patch("alerts.telegram._send")
    def test_telegram_does_not_send_when_final_is_wait(self, mock_send):
        send_telegram_alert(
            self.signal,
            2400,
            50000,
            1900000,
            1880000,
            -1.05,
            self.markets,
            signal_state=self.state_wait,
        )
        mock_send.assert_not_called()

    @patch("alerts.telegram._send")
    def test_telegram_uses_final_decision(self, mock_send):
        send_telegram_alert(
            {"signal": "SELL", "reason": "legacy mismatch"},
            2400,
            50000,
            1900000,
            1880000,
            -1.05,
            self.markets,
            signal_state=self.state_buy,
        )
        mock_send.assert_called_once()
        message = mock_send.call_args.args[0]
        self.assertIn("BUY SIGNAL", message)
        self.assertNotIn("SELL SIGNAL", message)


class TestTelegramRetry(unittest.TestCase):
    """_send tries again on 429, 5xx and a failed connection, and says True only on 2xx (SP_D_HANDOFF.md 111, F7)."""

    def send(self, answers):
        calls, waits = [], []

        def post(url, **kwargs):
            answer = answers[len(calls)]
            calls.append(url)
            if isinstance(answer, Exception):
                raise answer
            code, body = answer
            return SimpleNamespace(status_code=code, text=str(body), json=lambda: body)

        with patch.object(telegram, "TELEGRAM_BOT_TOKEN", "t"), patch.object(telegram, "TELEGRAM_CHAT_ID", "c"), \
                patch.object(telegram.requests, "post", post), patch.object(telegram.time, "sleep", waits.append):
            return telegram._send("x"), len(calls), waits

    def test_accepted_at_once(self):
        self.assertEqual(self.send([(200, {})]), (True, 1, []))

    def test_429_waits_what_telegram_asks(self):
        self.assertEqual(self.send([(429, {"parameters": {"retry_after": 7}}), (200, {})]), (True, 2, [7]))

    def test_5xx_and_a_failed_connection_are_tried_twice_more(self):
        down = telegram.requests.exceptions.ConnectionError("refused")
        self.assertEqual(self.send([(502, {}), down, (200, {})]), (True, 3, [2, 5]))
        self.assertEqual(self.send([(500, {}), (500, {}), (500, {})]), (False, 3, [2, 5]))

    def test_the_accepted_messages_id(self):
        self.assertEqual(self.send([(200, {"ok": True, "result": {"message_id": 812}})]), (812, 1, []))

    def test_what_is_not_tried_again(self):
        slow = telegram.requests.exceptions.ReadTimeout("no answer")        # may have arrived
        self.assertEqual(self.send([(400, {})]), (False, 1, []))
        self.assertEqual(self.send([slow]), (False, 1, []))
        self.assertEqual(self.send([(429, {"parameters": {"retry_after": 600}})]), (False, 1, []))


if __name__ == "__main__":
    unittest.main()
