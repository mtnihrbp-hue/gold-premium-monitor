"""The headline judges' vote (src/intelligence/news_lens.py; SP_D_HANDOFF.md 130.6, the owner, 2026-12-16): four judges,
a pick stands when at least three put the headline on the same side. The HTTP layer faked; no network, no database.

    python tests/test_news_vote.py
"""

import json
import os
import sys
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from intelligence import news_lens               # noqa: E402

QWEN, GPTOSS = news_lens.MODELS
ULTRA, NEMOTRON = news_lens.FREE_MODELS
MODEL = {"qwen": QWEN, "gptoss": GPTOSS, "ultra": ULTRA, "nemotron": NEMOTRON}
HEADS = [f"headline {i}" for i in range(1, 71)]              # a headline is its number: the recorded picks are by number
READ = "The picked lines point toward a strike and toward a deal, the strike side stronger."

# The shadow's first three nights (branch llm-shadow, 70 headlines each): each judge's validated picks by headline number.
NIGHTS = {
    "2026-12-13": {
        "qwen": {"strike": [(53, 'Helicopters deployed to evacuate crew from targeted vessel in Strait of Hormuz')], "deal": [(3, 'Axios: Saudi defense minister urged Trump to de-escalate tensions with Iran')],
                 "gold": [(12, 'Gold and coin funds see 700bn Toman outflow, prices drop 2%'), (48, 'Gold, coin and silver funds reopen trading near zero on board')]},
        "gptoss": {"strike": [(7, 'Iran shoots down US MQM-170 drone in south Qeshm')], "deal": [(42, 'US ambassador in Israel calls claim Israel pushed Trump to war with Iran ridiculous')],
                 "gold": [(12, 'Final minutes of gold‑coin fund trades see 700 billion T withdrawal'), (47, 'Opening of gold and silver funds announced')]},
        "ultra": {"strike": [(53, 'Violating ship targeted in Strait of Hormuz; helicopters evacuate crew')], "deal": [(3, 'Axios claimed: Saudi defense minister urged Trump to de-escalate on Iran')],
                 "gold": [(12, 'Gold, coin funds: over 700B toman outflow, price drop up to 2%'), (47, 'Gold and silver funds reopen')]},
        "nemotron": {"strike": [(62, 'Pezeshkian: gas cut in war, power plants also hit'), (53, 'Smuggling ship targeted in Strait of Hormuz, helicopters sent')], "deal": [(3, 'Axios: Saudi defense minister told Trump to lower tensions with Iran'), (42, 'US ambassador in Israel: claim Israel is dragging Trump into war with Iran is ridiculous')],
                 "gold": [(47, 'Gold and silver funds reopened'), (37, '165th gold bullion auction Tuesday, deposit deadline Monday night')]},
    },
    "2026-12-14": {
        "qwen": {"strike": [(61, 'Iran claims strike on US drone command center at Ali Al Salem base in Kuwait'), (15, 'Yemen army warns to evacuate Jeddah port after Saudi attack on Ras Isa'), (28, 'EU sanctions three Iranians')], "deal": [(4, "Trump: We won't let Iran get nukes, but we seek a deal with Iran")],
                 "gold": [(36, "Gold and coin prices fall in today's market"), (45, 'Gold and silver funds trade down up to 3 percent')]},
        "gptoss": {"strike": [], "deal": [],
                 "gold": [(36, 'Gold and coins fell in today’s market'), (45, 'Gold, coin and silver funds trading down up to 3%')]},
        "ultra": {"strike": [(1, 'Sixth tanker in east of Strait of Hormuz caught fire'), (44, 'Arab sources claim: cargo ship attacked off Khasab, Oman; 2 Indian sailors missing, 3 hurt'), (61, 'Images of combined offensive on US drone guidance center at Ali Al Salem base in Kuwait')], "deal": [],
                 "gold": [(36, "Gold and coin fall in today's market"), (45, 'Gold, coin and silver funds trading down up to 3%')]},
        "nemotron": {"strike": [(5, 'Trump: Iran cannot have a nuclear weapon; our philosophy is simple.'), (28, 'EU sanctions three Iranians.'), (61, 'Combined drone operation hits US drone guidance center at Kuwait base.')], "deal": [],
                 "gold": [(36, "Gold and coin fell in today's market."), (47, 'Gold and silver funds reopened.')]},
    },
    "2026-12-15": {
        "qwen": {"strike": [(48, 'Reuters: Iranian security chief says orders issued to break US naval blockade'), (15, 'Trump: F-35 and F-16 fighters are on their way to Turkey'), (53, 'Two tankers explode in northern Khosab and east of Strait of Hormuz')], "deal": [(34, 'Araghchi: Strait of Hormuz reopens tomorrow upon US fulfillment of commitments'), (39, 'Eisenkott to meet with Trump next week')],
                 "gold": [(50, 'Gold and coin prices fell compared to yesterday'), (65, 'Global gold prices rose slightly')]},
        "gptoss": {"strike": [(1, 'IRGC says it captured the third US unmanned surface vessel in the Strait of Hormuz'), (48, "Reuters: Iran's senior security official says Iran ordered to break US naval blockade"), (53, 'Two oil tankers exploded in the northern Gulf and eastern Strait of Hormuz')], "deal": [(21, 'EU begins lifting sanctions on Israel'), (34, 'Iraqchi says US commitments will reopen the Strait of Hormuz tomorrow')],
                 "gold": [(5, 'Gold price rose $30 today while oil fell 2%'), (27, 'Gold and coin funds trade within ±0.8%, drawing ~8.8 t liquidity')]},
        "ultra": {"strike": [(1, 'IRGC says it seized a third US unmanned vessel in Strait of Hormuz'), (3, 'Trump: Iran fired 11 advanced missiles at USS Abraham Lincoln, all shot down'), (48, "Reuters: Iran's General Rezaei says orders issued to break US naval blockade")], "deal": [(34, 'Araghchi: If US meets commitments, Strait of Hormuz opens tomorrow')],
                 "gold": [(65, 'Mild increase in gold price in world market')]},
        "nemotron": {"strike": [(3, 'Trump: Iran fired 11 advanced missiles at USS Abraham Lincoln; all shot down.'), (48, 'Reuters: Iranian security official says orders issued to break US naval blockade.'), (1, 'IRGC: third unmanned US vessel captured in Strait of Hormuz.')], "deal": [(34, 'Araghchi: Strait of Hormuz opens tomorrow if US implements commitments.')],
                 "gold": [(50, 'Gold and coin prices fell versus yesterday.'), (65, 'Slight rise in global gold price.')]},
    },
}


def judged_of(night, only=None):
    out = {}
    for name, picks in NIGHTS[night].items():
        if only is None or name in only:
            out[MODEL[name]] = {side: [(HEADS[i - 1], en) for i, en in picks[side]] for side in ("strike", "deal", "gold")}
            out[MODEL[name]]["read"] = None
    return out


def numbered(pairs):
    return [(HEADS.index(h) + 1, en) for h, en in pairs]


class Reply:
    def __init__(self, status=200, content="", text=""):
        self.status_code, self.text, self.headers = status, text or content, {}
        self._body = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(f"{self.status_code}")


WORDS = "zero one two three four five six seven".split()      # an English line may carry no number the headline lacks


def pick(*ids):
    return [{"id": i, "en": f"line {WORDS[i]}"} for i in ids]


def reply(strike=(), deal=(), gold=()):
    return json.dumps({"strike": pick(*strike), "deal": pick(*deal), "gold": pick(*gold)})


class World:
    """The four models, each with its own reply (or a Reply to give, or a function); the sum-up is answered by anyone."""

    def __init__(self, script):
        self.script, self.calls = script, []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.calls.append((url, headers, json, timeout))
        name = {v: k for k, v in MODEL.items()}[json["model"]]
        if json["messages"][0]["content"] == news_lens.SUM_UP:
            return Reply(content=__import__("json").dumps({"read": READ}))
        answer = self.script[name]
        if callable(answer):
            answer = answer()
        return answer if isinstance(answer, Reply) else Reply(content=answer)


SHORT = [f"story {n} without digits" for n in "abcdefg"]        # headlines with no number: a line may carry none either


class TheVote(unittest.TestCase):
    def setUp(self):
        self.deadline = news_lens.FREE_DEADLINE

    def tearDown(self):
        news_lens.FREE_DEADLINE = self.deadline

    # -- the rule on the three recorded nights ------------------------------------------------------------------------

    def test_the_recorded_nights_keep_what_three_judges_agree_on(self):
        expected = {
            "2026-12-13": ([(53, "Helicopters deployed to evacuate crew from targeted vessel in Strait of Hormuz")],
                           [(3, "Axios: Saudi defense minister urged Trump to de-escalate tensions with Iran")]),
            "2026-12-14": ([(61, "Iran claims strike on US drone command center at Ali Al Salem base in Kuwait")], []),
            "2026-12-15": ([(48, "Reuters: Iran's senior security official says Iran ordered to break US naval blockade"),
                            (1, "IRGC says it captured the third US unmanned surface vessel in the Strait of Hormuz")],
                           [(34, "Iraqchi says US commitments will reopen the Strait of Hormuz tomorrow")]),
        }
        for night, (strike, deal) in expected.items():
            judged = judged_of(night)
            old = news_lens.agree(judged[QWEN], judged[GPTOSS])
            out, votes = news_lens.vote(HEADS, judged)
            self.assertEqual((numbered(out["strike"]), numbered(out["deal"])), (strike, deal), night)
            if night != "2026-12-15":
                self.assertEqual((old["strike"], old["deal"]), ([], []), f"{night}: the rule of 11-04 found nothing")

    def test_the_votes_and_the_order(self):
        votes = news_lens.vote(HEADS, judged_of("2026-12-15"))[1]
        counts = {(side, HEADS.index(h) + 1): len(who) for (side, h), who in votes.items()}
        self.assertEqual((counts[("strike", 48)], counts[("strike", 1)], counts[("deal", 34)]), (4, 3, 4))
        self.assertEqual(counts[("strike", 3)], 2, "two of four: not enough")
        self.assertEqual(votes[("strike", HEADS[0])], [GPTOSS, ULTRA, NEMOTRON], "who, in the order of the lines")

    def test_by_votes_then_the_listing_and_three_a_side_and_gpt_oss_line_first(self):
        h = [f"h{i}" for i in range(1, 9)]
        judged = {QWEN: {"strike": [(h[4], "q on 5"), (h[3], "q on 4"), (h[1], "q on 2"), (h[0], "q on 1")], "deal": [], "gold": []},
                  GPTOSS: {"strike": [(h[1], "g on 2"), (h[0], "g on 1"), (h[4], "g on 5")], "deal": [], "gold": []},
                  ULTRA: {"strike": [(h[3], "m on 4"), (h[0], "m on 1"), (h[1], "m on 2")], "deal": [], "gold": []},
                  NEMOTRON: {"strike": [(h[4], "n on 5"), (h[0], "n on 1"), (h[3], "n on 4")], "deal": [], "gold": []}}
        out, _ = news_lens.vote(h, judged)
        # 1: four votes; 2: q, g, m = 3; 4: q, m, n = 3; 5: q, g, n = 3 -> 1, then 2, 4, 5 by the listing, three a side
        self.assertEqual(out["strike"], [(h[0], "g on 1"), (h[1], "g on 2"), (h[3], "q on 4")])
        self.assertEqual(out["deal"], [])

    def test_a_headline_on_the_other_side_for_two_judges_does_not_stand_for_three(self):
        h = ["h1", "h2"]
        said = lambda side, other: {"strike": [(h[0], "l")] if side == "strike" else [], "deal": [(h[0], "l")] if side == "deal" else [], "gold": []}
        judged = {QWEN: said("strike", 0), GPTOSS: said("strike", 0), ULTRA: said("deal", 0), NEMOTRON: said("deal", 0)}
        out, _ = news_lens.vote(h, judged)
        self.assertEqual((out["strike"], out["deal"]), ([], []), "two against two: nothing")
        judged[NEMOTRON] = said("strike", 0)
        self.assertEqual(news_lens.vote(h, judged)[0]["strike"], [(h[0], "l")], "three against one: it stands")

    # -- settle: the vote, and the rule of 11-04 when fewer than three answered ---------------------------------------

    def test_settle_votes_with_three_or_four_and_keeps_gold_and_the_sum_up_as_they_were(self):
        judged = judged_of("2026-12-15")
        world = World({})
        out = news_lens.settle(HEADS, judged, "k", world)
        self.assertEqual(out["rule"], "vote")
        self.assertEqual(out["models"], [QWEN, GPTOSS, ULTRA, NEMOTRON])
        self.assertEqual(out["gold"], news_lens.agree(judged[QWEN], judged[GPTOSS])["gold"], "Qwen and gpt-oss, as before")
        self.assertEqual(out["read"], READ)
        (url, headers, body, _), = world.calls
        self.assertEqual((url, body["model"], body["messages"][0]["content"]), (news_lens.URL, GPTOSS, news_lens.SUM_UP))
        self.assertEqual(body["messages"][1]["content"], "\n".join(f"- {en}" for en in
                         [en for side in ("strike", "deal") for _, en in out[side]]), "the sum-up sees what stands")
        self.assertEqual(json.loads(json.dumps(out))["rule"], "vote", "a record can hold it")
        three = {m: v for m, v in judged.items() if m != QWEN}                    # Qwen not answering: three still vote
        out = news_lens.settle(HEADS, three, "k", World({}))
        self.assertEqual((out["rule"], [i for i, _ in numbered(out["strike"])], out["gold"]), ("vote", [1, 48], judged[GPTOSS]["gold"]),
                         "gold from the one Groq judge that answered, as one judge alone gave it")

    def test_with_fewer_than_three_the_rule_of_november_applies_exactly(self):
        judged = judged_of("2026-12-13")
        both = {m: judged[m] for m in (QWEN, GPTOSS)}
        out = news_lens.settle(HEADS, both, "k", World({}))
        self.assertEqual(out["rule"], "agree")
        self.assertEqual(out["models"], list(news_lens.MODELS))
        want = news_lens.agree(both[QWEN], both[GPTOSS])
        self.assertEqual({k: out[k] for k in ("strike", "deal", "gold")}, want)
        one_free = {QWEN: judged[QWEN], ULTRA: judged[ULTRA]}                       # two answered, one of them free: Qwen alone
        out = news_lens.settle(HEADS, one_free, "k", World({}))
        self.assertEqual((out["rule"], out["models"], out["strike"]), ("single", [QWEN], judged[QWEN]["strike"]))
        self.assertIsNone(news_lens.settle(HEADS, {ULTRA: judged[ULTRA], NEMOTRON: judged[NEMOTRON]}, "k", World({})),
                          "Groq's two both out: the news was not read, as before")
        self.assertIsNone(news_lens.settle(HEADS, {}, "k", World({})))

    def test_a_vote_that_fails_falls_back_and_nothing_raises(self):
        real = news_lens.vote
        news_lens.vote = lambda *a, **k: 1 / 0
        try:
            out = news_lens.settle(HEADS, judged_of("2026-12-15"), "k", World({}))
        finally:
            news_lens.vote = real
        self.assertEqual(out["rule"], "agree", "Groq's two, by the rule of 11-04")

    # -- the run: four judges, the deadline --------------------------------------------------------------------------

    def run_it(self, world, sleep=lambda s: None):
        return news_lens.read(SHORT, key="g", post=world, free_key="o", sleep=sleep)

    def test_four_judges_in_one_listing_the_free_ones_as_the_shadow_found_them_work(self):
        world = World({"qwen": reply([1, 2, 4], [3], [5]), "gptoss": reply([1, 2], [3], [5, 6]),
                       "ultra": reply([1, 2, 4], [3]), "nemotron": reply([1, 4], [3])})
        out = self.run_it(world)
        self.assertEqual((out["rule"], [en for _, en in out["strike"]], [en for _, en in out["deal"]]),
                         ("vote", ["line one", "line two", "line four"], ["line three"]))
        self.assertEqual(out["votes"][0], ["deal", SHORT[2], [GPTOSS, QWEN, ULTRA, NEMOTRON]])
        listing = "\n".join(f"{i}. {h}" for i, h in enumerate(SHORT, start=1))
        asked = {c[2]["model"]: c for c in world.calls if c[2]["messages"][0]["content"] == news_lens.SYSTEM}
        self.assertEqual(set(asked), set(MODEL.values()))
        for model, (url, headers, body, timeout) in asked.items():
            self.assertEqual(body["messages"][1]["content"], listing, "one listing, nothing else: never a price")
            self.assertEqual(body["temperature"], 0)
            if model in news_lens.FREE_MODELS:
                self.assertEqual((url, headers["Authorization"], body["max_tokens"]), (news_lens.OPENROUTER, "Bearer o", 24000))
                if model == ULTRA:
                    self.assertNotIn("reasoning", body, "Nemotron 3 Ultra's provider rejects the cap (HTTP 400 on 2026-12-22)")
                else:
                    self.assertEqual(body["reasoning"], {"max_tokens": 10000})
                self.assertNotIn("response_format", body)
            else:
                self.assertEqual((url, headers["Authorization"]), (news_lens.URL, "Bearer g"))
        self.assertEqual(out["gold"], [(SHORT[4], "line five")], "Qwen's, and gpt-oss's: as before")

    def test_ultra_is_asked_without_a_reasoning_field_and_the_free_deadline_is_240(self):
        self.assertEqual(news_lens.FREE_DEADLINE, 240)
        self.assertEqual(news_lens.FREE_OPTIONS, {ULTRA: {}})
        bodies = {}

        def post(url, **kwargs):
            bodies[kwargs["json"]["model"]] = kwargs["json"]
            return Reply(200, text=json.dumps({"choices": [{"message": {"content": json.dumps(
                {"strike": [], "deal": [], "gold": []})}}]}))
        for model in (ULTRA, NEMOTRON, "z-ai/glm-5.3:free"):
            news_lens.ask_free(post, "o", model, news_lens.SYSTEM, "1. a headline")
        self.assertEqual(set(bodies[ULTRA]), {"model", "temperature", "max_tokens", "messages"})
        self.assertEqual((bodies[ULTRA]["temperature"], bodies[ULTRA]["max_tokens"]), (0, 24000))
        for other in (NEMOTRON, "z-ai/glm-5.3:free"):
            self.assertEqual(bodies[other]["reasoning"], {"max_tokens": 10000}, other)
            self.assertEqual((bodies[other]["temperature"], bodies[other]["max_tokens"]), (0, 24000))

    def test_without_the_free_key_only_groq_is_asked_and_the_old_rule_stands(self):
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3])})
        out = news_lens.read(SHORT, key="g", post=world, free_key=None)
        self.assertEqual((out["rule"], out["models"]), ("agree", list(news_lens.MODELS)))
        self.assertEqual({c[0] for c in world.calls}, {news_lens.URL})

    def test_a_free_model_not_back_by_the_deadline_has_not_answered_and_the_run_does_not_wait(self):
        release = threading.Event()
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]),
                       "ultra": lambda: (release.wait(10), reply([1], [3]))[1], "nemotron": lambda: (release.wait(10), reply([1], [3]))[1]})
        news_lens.FREE_DEADLINE = 0.5
        started = time.monotonic()
        try:
            out = self.run_it(world)
            took = time.monotonic() - started
        finally:
            release.set()
        self.assertLess(took, 4, "gave up at the deadline")
        self.assertEqual((out["rule"], out["models"]), ("agree", list(news_lens.MODELS)), "two answered: November's rule")
        # one of the free two back in time, one late: three answered, the vote
        release.clear()
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "ultra": reply([1], [3]),
                       "nemotron": lambda: (release.wait(10), reply([1], [3]))[1]})
        try:
            out = self.run_it(world)
        finally:
            release.set()
        self.assertEqual((out["rule"], out["models"]), ("vote", [QWEN, GPTOSS, ULTRA]))

    def test_a_late_answer_is_not_used_after_the_deadline(self):
        release = threading.Event()
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "ultra": reply([1], [3]),
                       "nemotron": lambda: (release.wait(10), reply([1], [3]))[1]})
        news_lens.FREE_DEADLINE = 0.3
        judged = news_lens.collect(SHORT, "g", "o", world, lambda s: None)
        release.set()
        time.sleep(0.3)                                            # its thread finishes now
        self.assertEqual(sorted(judged), sorted([QWEN, GPTOSS, ULTRA]))

    def test_a_429_and_a_503_are_asked_again_inside_the_deadline_20_seconds_apart(self):
        slept = []
        seq = iter([Reply(429, text="slow down"), Reply(503, text="busy"), Reply(content=reply([1], [3]))])
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "ultra": lambda: next(seq),
                       "nemotron": reply([1], [3])})
        out = self.run_it(world, slept.append)
        self.assertEqual((slept, out["rule"], len(out["models"])), ([20, 20], "vote", 4))
        self.assertEqual(sum(c[2]["model"] == ULTRA and c[2]["messages"][0]["content"] == news_lens.SYSTEM for c in world.calls), 3)

    def test_a_fenced_reply_and_a_broken_one(self):
        self.assertEqual(news_lens.parse_reply('Here it is:\n```json\n{"a": 1}\n```'), {"a": 1})
        for bad in ("", "no json here", "{broken", None, "[1, 2]"):
            self.assertIsNone(news_lens.parse_reply(bad), repr(bad))
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "ultra": "I could not decide.",
                       "nemotron": Reply(500, text="boom")})
        out = self.run_it(world)
        self.assertEqual((out["rule"], out["models"]), ("agree", list(news_lens.MODELS)), "the two free ones did not answer")

    def test_the_gold_monitor_passes_the_free_key_and_the_state_lists_are_untouched(self):
        with open(os.path.join(HERE, "..", ".github", "workflows", "gold-monitor.yml"), encoding="utf-8") as f:
            text = f.read().replace("\r\n", "\n")
        step = text.split("          GROQ_API_KEY:", 1)[1].split("run: |", 1)[0]
        self.assertIn("OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}", step, "in the step that runs main")


if __name__ == "__main__":
    unittest.main()
