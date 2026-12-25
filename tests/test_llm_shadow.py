"""The shadow comparison of the headline judges (research/llm_shadow.py; SP_D_HANDOFF.md 130.5): the HTTP layer and the
channels faked. No network, no database.

    python tests/test_llm_shadow.py
"""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "research"))
import llm_shadow as shadow                       # noqa: E402
from intelligence import news_lens               # noqa: E402

# no network: Axios's feed is an empty one here (the extended record's own tests are in test_shadow_sources.py)
shadow.shadow_sources._get_feed = lambda: "<rss><channel></channel></rss>"

NOW = datetime(2026, 12, 13, 17, 40)             # 21:10 Tehran
QWEN, GPTOSS = news_lens.MODELS
NEMOTRON, DECIDER = shadow.NEMOTRON, shadow.DECIDER
POSTS = ["ترامپ: حمله به ایران روی میز است", "عراقچی: مذاکرات با آمریکا ادامه دارد", "قیمت طلا امروز افزایش یافت"]


def fetch(channel, since, max_pages=15):
    if channel != news_lens.CHANNELS[0]:
        return []
    return [{"at": datetime(2026, 12, 13, 15, 3 - i), "text": text} for i, text in enumerate(POSTS)]


def picks(who):
    return {"strike": [{"id": 1, "en": f"Trump says a strike is on the table, {who}"}],
            "deal": [{"id": 2, "en": f"Araghchi says talks go on, {who}"}],
            "gold": [{"id": 3, "en": f"Gold rose today, {who}"}]}


READ = {"read": "The picked lines point both ways, toward a strike and toward talks."}


def labels():
    """The decider's answer: the first headline a strike, the second a deal, the third neither."""
    p = lambda label: {"strike": 0.1, "deal": 0.1, "neither": 0.1, label: 0.8}
    return {"answers": {"h1": {"type": "choice", "choice": "strike", "probabilities": p("strike")},
                        "h2": {"type": "choice", "choice": "deal", "probabilities": p("deal")},
                        "h3": {"type": "choice", "choice": "neither", "probabilities": p("neither")}}}


class Answer:
    def __init__(self, status=200, content="", finish="stop", text=None, body=None):
        self.status_code, self.headers = status, {}
        self.body = body if body is not None else {"choices": [{"message": {"content": content}, "finish_reason": finish}]}
        self.text = text if text is not None else json.dumps(self.body)

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(f"{self.status_code}")


class Http:
    """Every model answers its picks; `script` gives a model other answers, used in turn (the last one stays)."""

    def __init__(self, **script):
        self.script, self.calls, self.slept = script, [], []

    def __call__(self, url, headers=None, json=None, timeout=None):
        import json as j
        self.calls.append((url, headers, json))
        name = shadow.NAMES[json["model"]]
        if "messages" not in json:                                    # the decider's Decisions endpoint
            answers = self.script.get(name)
            return (answers.pop(0) if len(answers) > 1 else answers[0]) if answers else Answer(body=labels())
        model, system = json["model"], json["messages"][0]["content"]
        if system == news_lens.SUM_UP:
            return Answer(content=j.dumps(READ))
        if name in self.script:
            answers = self.script[name]
            return answers.pop(0) if len(answers) > 1 else answers[0]
        content = j.dumps(picks(name))
        return Answer(content=content if url == news_lens.URL else f"Here it is:\n```json\n{content}\n```")


class TheShadow(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = {k: os.environ.get(k) for k in ("GROQ_API_KEY", "OPENROUTER_API_KEY")}
        os.environ["GROQ_API_KEY"], os.environ["OPENROUTER_API_KEY"] = "groq-test", "router-test"
        self.sleep = news_lens.time.sleep
        news_lens.time.sleep = lambda seconds: None

    def tearDown(self):
        news_lens.time.sleep = self.sleep
        for name, value in self.saved.items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
        self.dir.cleanup()

    def run_it(self, http, trigger="workflow_run", now=NOW):
        return shadow.run(self.dir.name, trigger, now=now, post=http, fetch=fetch, sleep=http.slept.append)

    def lines(self, name=shadow.NIGHTLY):
        path = os.path.join(self.dir.name, name)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def test_all_four_answer_one_line_with_both_pairs(self):
        http = Http()
        self.assertEqual(self.run_it(http), 0)
        line, = self.lines()
        self.assertEqual((line["date"], line["recorded_at"], line["trigger"]),
                         ("2026-12-13", "2026-12-13T17:40:00Z", "workflow_run"))
        self.assertEqual(line["headlines"], POSTS)
        self.assertEqual(list(line["judges"]), ["qwen", "gptoss", "nemotron", "decider"])
        for name, judge in line["judges"].items():
            if name == "decider":
                self.assertEqual((judge["answered"], judge["error"], judge["finish_reason"]), (True, None, None))
                self.assertEqual(json.loads(judge["raw"])["h1"], ["strike", {"strike": 0.8, "deal": 0.1, "neither": 0.1}])
                self.assertEqual((judge["picks"]["strike"], judge["picks"]["deal"]), ([[POSTS[0], ""]], [[POSTS[1], ""]]))
                continue
            self.assertEqual((judge["answered"], judge["error"], judge["finish_reason"]), (True, None, "stop"), name)
            self.assertIn(f"on the table, {name}", judge["raw"])
            self.assertEqual(judge["picks"]["deal"], [[POSTS[1], f"Araghchi says talks go on, {name}"]])
        groq, free = line["pairs"]["groq"], line["pairs"]["free"]
        self.assertEqual(groq["strike"], [[POSTS[0], "Trump says a strike is on the table, gptoss"]])
        self.assertEqual(groq["gold"], [[POSTS[2], "Gold rose today, qwen"]])
        self.assertEqual(free["strike"], [[POSTS[0], "Trump says a strike is on the table, nemotron"]])
        self.assertEqual(free["gold"], [[POSTS[2], "Gold rose today, nemotron"]])
        self.assertEqual((free["models"], free["sum_up"]), ([NEMOTRON], None), "production's one free chat model stands alone")
        self.assertEqual(groq["read"], READ["read"])
        vote = line["pairs"]["vote"]                      # production's rule since 2026-12-16: all four agree on each
        self.assertEqual((vote["rule"], vote["models"]), ("vote", [QWEN, GPTOSS, NEMOTRON, DECIDER]),
                         "production's four")
        self.assertEqual(vote["strike"], [[POSTS[0], "Trump says a strike is on the table, gptoss"]], "gpt-oss's line first")
        self.assertEqual((vote["deal"], vote["gold"], vote["read"]),
                         ([[POSTS[1], "Araghchi says talks go on, gptoss"]], groq["gold"], READ["read"]))
        self.assertEqual(vote["votes"], [["deal", POSTS[1], [GPTOSS, QWEN, NEMOTRON, DECIDER]],
                                         ["strike", POSTS[0], [GPTOSS, QWEN, NEMOTRON, DECIDER]]])
        # the free ones run in threads beside Groq's two: the order is not fixed, the calls are
        self.assertEqual(Counter(c[2]["model"] for c in http.calls),
                         Counter({QWEN: 1, GPTOSS: 3, NEMOTRON: 1, DECIDER: 1}), "the sum-ups: Groq's pair and the vote")

    def test_the_groq_side_sends_exactly_what_production_sends(self):
        ours, theirs = Http(), Http()
        self.run_it(ours)
        news_lens.read(news_lens.day_headlines(NOW, fetch=fetch), key="groq-test", post=theirs)
        asked = lambda http: [c for c in http.calls if c[0] == news_lens.URL and c[2]["messages"][0]["content"] == news_lens.SYSTEM]
        groq = asked(ours)
        self.assertEqual((len(groq), groq), (2, asked(theirs)), "the two judges' requests, byte for byte")
        listing = groq[0][2]["messages"][1]["content"]
        for url, headers, body in ours.calls:
            if url == shadow.OPENROUTER:
                self.assertEqual((headers["Authorization"], body["max_tokens"], body.get("reasoning")),
                                 ("Bearer router-test", 24000, {"max_tokens": 10000}))   # thinking capped (130.6)
                if body["messages"][0]["content"] == news_lens.SYSTEM:
                    self.assertEqual(body["messages"][1]["content"], listing, "one listing for all five")

    def test_a_429_from_openrouter_is_asked_twice_more_20_seconds_apart(self):
        busy = Answer(429, text='{"error": {"message": "rate limited", "user_id": "user_2abc"}}')
        http = Http(nemotron=[busy])
        self.assertEqual(self.run_it(http), 0)
        self.assertEqual(http.slept, [20, 20])
        self.assertEqual(sum(c[2]["model"] == NEMOTRON for c in http.calls), 3)
        line, = self.lines()
        nemotron = line["judges"]["nemotron"]
        self.assertFalse(nemotron["answered"])
        self.assertTrue(nemotron["error"].startswith("HTTP 429:"))
        self.assertNotIn("user_2abc", nemotron["error"])
        self.assertIsNone(line["pairs"]["free"], "production's one free chat model did not answer")
        self.assertTrue(line["judges"]["decider"]["answered"])
        self.assertEqual((line["pairs"]["vote"]["rule"], line["pairs"]["vote"]["models"]), ("vote", [QWEN, GPTOSS, DECIDER]),
                         "three answered: the vote stands")

    def test_the_decider_that_is_tired_is_asked_four_times_30_seconds_apart_and_is_recorded_as_not_answering(self):
        tired = Answer(429, text='{"error": {"message": "token limit"}}')
        http = Http(decider=[tired])
        self.run_it(http)
        self.assertEqual(http.slept, [30, 30, 30])
        self.assertEqual(sum(c[2]["model"] == DECIDER for c in http.calls), 4, "news_lens.DECIDER_TRIES, inside the deadline")
        line, = self.lines()
        decider = line["judges"]["decider"]
        self.assertEqual((decider["answered"], decider["picks"]), (False, None))
        self.assertTrue(decider["error"].startswith("HTTP 429:"))
        self.assertEqual(line["pairs"]["vote"]["models"], [QWEN, GPTOSS, NEMOTRON], "three answered: the vote stands")

    def test_a_503_that_clears_is_answered(self):
        http = Http(nemotron=[Answer(503, text="busy"), Answer(content=json.dumps(picks("nemotron")))])
        self.run_it(http)
        self.assertEqual(http.slept, [20])
        self.assertTrue(self.lines()[0]["judges"]["nemotron"]["answered"])

    def test_empty_content_says_why_and_costs_the_others_nothing(self):
        http = Http(nemotron=[Answer(content="", finish="length")])
        self.assertEqual(self.run_it(http), 0)
        line, = self.lines()
        judge = line["judges"]["nemotron"]
        self.assertEqual((judge["answered"], judge["finish_reason"], judge["picks"], judge["raw"]),
                         (False, "length", None, ""))
        self.assertEqual(judge["error"], "no text (finish_reason length)")
        self.assertIsNone(line["pairs"]["free"])
        self.assertEqual(http.slept, [])

    def test_nothing_raises_when_every_model_is_down(self):
        def down(url, **kwargs):
            raise ConnectionError("no line")

        self.assertEqual(shadow.run(self.dir.name, "workflow_run", now=NOW, post=down, fetch=fetch), 0)
        line, = self.lines()
        self.assertEqual({j["error"] for j in line["judges"].values()}, {"ConnectionError: no line"})
        self.assertEqual(line["pairs"], {"groq": None, "free": None, "vote": None})

    def test_without_a_key_that_side_is_not_asked(self):
        del os.environ["OPENROUTER_API_KEY"]
        http = Http()
        self.run_it(http)
        self.assertFalse([c for c in http.calls if c[0] in (shadow.OPENROUTER, news_lens.DECISIONS)])
        for name in ("nemotron", "decider"):
            self.assertEqual(self.lines()[0]["judges"][name]["error"], "not asked: no key", name)

    def test_a_free_model_not_back_in_time_is_recorded_as_not_answering_and_the_run_does_not_wait(self):
        release, deadline = threading.Event(), news_lens.FREE_DEADLINE
        news_lens.FREE_DEADLINE = 0.5
        plain = Http()

        def slow(url, **kwargs):
            if kwargs["json"]["model"] == NEMOTRON:
                release.wait(10)
            return plain(url, **kwargs)

        try:
            started = time.monotonic()
            self.assertEqual(shadow.run(self.dir.name, "workflow_run", now=NOW, post=slow, fetch=fetch), 0)
            self.assertLess(time.monotonic() - started, 5, "the run did not wait for it")
        finally:
            news_lens.FREE_DEADLINE = deadline
            release.set()
        line, = self.lines()
        late = line["judges"]["nemotron"]
        self.assertEqual((late["answered"], late["error"], late["picks"]), (False, "not back in 0.5 s", None))
        self.assertEqual([k for k, j in line["judges"].items() if j["answered"]], ["qwen", "gptoss", "decider"])
        self.assertEqual((line["pairs"]["vote"]["rule"], len(line["pairs"]["vote"]["models"])), ("vote", 3))

    def test_glm_is_out_and_old_lines_with_its_key_still_read(self):
        http = Http()
        self.run_it(http)
        line, = self.lines()
        self.assertNotIn("glm", line["judges"])
        self.assertFalse([c for c in http.calls if c[2]["model"] == "z-ai/glm-5.3:free"])
        self.assertNotIn("glm", shadow.NAMES.values())
        # a night recorded while GLM and Nemotron 3 Ultra were judges, and one with Muse: the file is still read
        old = {"date": "2026-12-24", "judges": {"qwen": {}, "gptoss": {}, "nemotron_ultra": {}, "nemotron": {}, "glm": {"answered": False}},
               "pairs": {}, "extended": {"judges": {"glm": {"answered": True}}}}
        older = {"date": "2026-12-14", "judges": {"muse": {}}, "pairs": {}}
        with open(os.path.join(self.dir.name, shadow.NIGHTLY), "w", encoding="utf-8") as f:
            f.write(json.dumps(older) + "\n" + json.dumps(old) + "\n")
        again = Http()
        self.assertEqual(shadow.run(self.dir.name, "workflow_run", now=datetime(2026, 12, 24, 17, 40), post=again, fetch=fetch), 0)
        self.assertEqual(again.calls, [], "the night is recorded: read through the old keys, nobody is asked")
        self.assertEqual([x["date"] for x in self.lines()], ["2026-12-14", "2026-12-24"])

    def test_one_line_a_night_and_a_manual_start_keeps_its_own_file(self):
        self.run_it(Http(), "workflow_dispatch")
        self.run_it(Http(), "workflow_dispatch")
        self.assertEqual((len(self.lines(shadow.MANUAL)), self.lines()), (2, []), "a test never takes the night's slot")
        self.run_it(Http())
        again = Http()
        self.assertEqual(self.run_it(again), 0)
        self.assertEqual((len(self.lines()), again.calls), (1, []), "the date is there: no model is asked")
        self.run_it(Http(), now=datetime(2026, 12, 14, 17, 40))
        self.assertEqual([x["date"] for x in self.lines()], ["2026-12-13", "2026-12-14"])

    def test_no_headlines_records_nothing(self):
        http = Http()
        got = shadow.run(self.dir.name, "workflow_run", now=NOW, post=http, fetch=lambda *a, **k: [])
        self.assertEqual((got, http.calls, self.lines()), (1, [], []))


if __name__ == "__main__":
    unittest.main()
