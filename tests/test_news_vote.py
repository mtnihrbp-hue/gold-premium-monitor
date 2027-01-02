"""The headline judges' vote (src/intelligence/news_lens.py; SP_D_HANDOFF.md 130.6, the owner, 2026-12-16): four judges,
a pick stands when at least three put the headline on the same side. The HTTP layer faked; no network, no database.

    python tests/test_news_vote.py
"""

import contextlib
import io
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
NEMOTRON, = news_lens.FREE_MODELS
DECIDER = news_lens.DECIDER
MODEL = {"qwen": QWEN, "gptoss": GPTOSS, "decider": DECIDER, "nemotron": NEMOTRON}
HEADS = [f"headline {i}" for i in range(1, 71)]              # a headline is its number: the recorded picks are by number
READ = "The picked lines point toward a strike and toward a deal, the strike side first."

# The shadow's first three nights (branch llm-shadow, 70 headlines each): each judge's validated picks by headline number.
NIGHTS = {
    "2026-12-13": {
        "qwen": {"strike": [(53, 'Helicopters deployed to evacuate crew from targeted vessel in Strait of Hormuz')], "deal": [(3, 'Axios: Saudi defense minister urged Trump to de-escalate tensions with Iran')],
                 "gold": [(12, 'Gold and coin funds see 700bn Toman outflow, prices drop 2%'), (48, 'Gold, coin and silver funds reopen trading near zero on board')]},
        "gptoss": {"strike": [(7, 'Iran shoots down US MQM-170 drone in south Qeshm')], "deal": [(42, 'US ambassador in Israel calls claim Israel pushed Trump to war with Iran ridiculous')],
                 "gold": [(12, 'Final minutes of gold‑coin fund trades see 700 billion T withdrawal'), (47, 'Opening of gold and silver funds announced')]},
        "decider": {"strike": [(53, 'Violating ship targeted in Strait of Hormuz; helicopters evacuate crew')], "deal": [(3, 'Axios claimed: Saudi defense minister urged Trump to de-escalate on Iran')],
                 "gold": [(12, 'Gold, coin funds: over 700B toman outflow, price drop up to 2%'), (47, 'Gold and silver funds reopen')]},
        "nemotron": {"strike": [(62, 'Pezeshkian: gas cut in war, power plants also hit'), (53, 'Smuggling ship targeted in Strait of Hormuz, helicopters sent')], "deal": [(3, 'Axios: Saudi defense minister told Trump to lower tensions with Iran'), (42, 'US ambassador in Israel: claim Israel is dragging Trump into war with Iran is ridiculous')],
                 "gold": [(47, 'Gold and silver funds reopened'), (37, '165th gold bullion auction Tuesday, deposit deadline Monday night')]},
    },
    "2026-12-14": {
        "qwen": {"strike": [(61, 'Iran claims strike on US drone command center at Ali Al Salem base in Kuwait'), (15, 'Yemen army warns to evacuate Jeddah port after Saudi attack on Ras Isa'), (28, 'EU sanctions three Iranians')], "deal": [(4, "Trump: We won't let Iran get nukes, but we seek a deal with Iran")],
                 "gold": [(36, "Gold and coin prices fall in today's market"), (45, 'Gold and silver funds trade down up to 3 percent')]},
        "gptoss": {"strike": [], "deal": [],
                 "gold": [(36, 'Gold and coins fell in today’s market'), (45, 'Gold, coin and silver funds trading down up to 3%')]},
        "decider": {"strike": [(1, 'Sixth tanker in east of Strait of Hormuz caught fire'), (44, 'Arab sources claim: cargo ship attacked off Khasab, Oman; 2 Indian sailors missing, 3 hurt'), (61, 'Images of combined offensive on US drone guidance center at Ali Al Salem base in Kuwait')], "deal": [],
                 "gold": [(36, "Gold and coin fall in today's market"), (45, 'Gold, coin and silver funds trading down up to 3%')]},
        "nemotron": {"strike": [(5, 'Trump: Iran cannot have a nuclear weapon; our philosophy is simple.'), (28, 'EU sanctions three Iranians.'), (61, 'Combined drone operation hits US drone guidance center at Kuwait base.')], "deal": [],
                 "gold": [(36, "Gold and coin fell in today's market."), (47, 'Gold and silver funds reopened.')]},
    },
    "2026-12-15": {
        "qwen": {"strike": [(48, 'Reuters: Iranian security chief says orders issued to break US naval blockade'), (15, 'Trump: F-35 and F-16 fighters are on their way to Turkey'), (53, 'Two tankers explode in northern Khosab and east of Strait of Hormuz')], "deal": [(34, 'Araghchi: Strait of Hormuz reopens tomorrow upon US fulfillment of commitments'), (39, 'Eisenkott to meet with Trump next week')],
                 "gold": [(50, 'Gold and coin prices fell compared to yesterday'), (65, 'Global gold prices rose slightly')]},
        "gptoss": {"strike": [(1, 'IRGC says it captured the third US unmanned surface vessel in the Strait of Hormuz'), (48, "Reuters: Iran's senior security official says Iran ordered to break US naval blockade"), (53, 'Two oil tankers exploded in the northern Gulf and eastern Strait of Hormuz')], "deal": [(21, 'EU begins lifting sanctions on Israel'), (34, 'Iraqchi says US commitments will reopen the Strait of Hormuz tomorrow')],
                 "gold": [(5, 'Gold price rose $30 today while oil fell 2%'), (27, 'Gold and coin funds trade within ±0.8%, drawing ~8.8 t liquidity')]},
        "decider": {"strike": [(1, 'IRGC says it seized a third US unmanned vessel in Strait of Hormuz'), (3, 'Trump: Iran fired 11 advanced missiles at USS Abraham Lincoln, all shot down'), (48, "Reuters: Iran's General Rezaei says orders issued to break US naval blockade")], "deal": [(34, 'Araghchi: If US meets commitments, Strait of Hormuz opens tomorrow')],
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
    def __init__(self, status=200, content="", text="", body=None):
        self.status_code, self.text, self.headers = status, text or content, {}
        self._body = body if body is not None else {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}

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
        if "messages" not in json:                          # the decider, on the Decisions endpoint
            answer = self.script["decider"]
            answer = answer() if callable(answer) else answer
            return answer if isinstance(answer, Reply) else decisions(answer, json)
        name = {v: k for k, v in MODEL.items()}[json["model"]]
        if json["messages"][0]["content"] == news_lens.SUM_UP:
            return Reply(content=__import__("json").dumps({"read": READ}))
        answer = self.script[name]
        if callable(answer):
            answer = answer()
        return answer if isinstance(answer, Reply) else Reply(content=answer)


def decisions(content, request):
    """The decider's answer to a request, from a chat-shaped script: the ids under "strike" and "deal" are labelled so, most
    probable first, every other headline "neither". A script that is not JSON gives an answer with no answers."""
    try:
        said = json.loads(content)
    except ValueError:
        return Reply(body={})
    answers = {}
    for k in request["questions"]:
        answers[k] = {"type": "choice", "choice": "neither", "probabilities": {"strike": 0.05, "deal": 0.05, "neither": 0.9}}
    for side in ("strike", "deal"):
        for rank, p in enumerate(said.get(side, [])):
            answers[f"h{p['id']}"] = {"type": "choice", "choice": side,
                                      "probabilities": {"strike": 0.1, "deal": 0.1, "neither": 0.1, side: 0.9 - 0.05 * rank}}
    return Reply(body={"answers": answers, "model": news_lens.DECIDER})


SHORT = ["north border tension builds", "southern port talks resume", "eastern radar site struck", "western envoy visits capital",
         "central bank statement ignored", "island base exercise begins", "river crossing closed again"]   # no number: a line may carry none either; no two of one story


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
        self.assertEqual(votes[("strike", HEADS[0])], [GPTOSS, NEMOTRON, DECIDER], "who, in the order of the lines, the decider last")

    def test_by_votes_then_the_listing_and_gpt_oss_line_first(self):
        h = [f"h{i}" for i in range(1, 9)]
        judged = {QWEN: {"strike": [(h[4], "q on 5"), (h[3], "q on 4"), (h[1], "q on 2"), (h[0], "q on 1")], "deal": [], "gold": []},
                  GPTOSS: {"strike": [(h[1], "g on 2"), (h[0], "g on 1"), (h[4], "g on 5")], "deal": [], "gold": []},
                  DECIDER: {"strike": [(h[3], "m on 4"), (h[0], "m on 1"), (h[1], "m on 2")], "deal": [], "gold": []},
                  NEMOTRON: {"strike": [(h[4], "n on 5"), (h[0], "n on 1"), (h[3], "n on 4")], "deal": [], "gold": []}}
        out, _ = news_lens.vote(h, judged)
        # 1: four votes; 2: q, g, m = 3; 4: q, m, n = 3; 5: q, g, n = 3 -> 1, then 2, 4, 5 by the listing
        self.assertEqual(out["strike"], [(h[0], "g on 1"), (h[1], "g on 2"), (h[3], "q on 4"), (h[4], "g on 5")])
        self.assertEqual(out["deal"], [])

    def test_five_a_side_is_a_ceiling_and_three_votes_of_four_still_decide(self):
        """The owner, 2027-01-02: up to five a side. Seven headlines with all four votes: five stand, by the listing. A sixth with
        two votes never does, and a side with two lines that qualify prints two."""
        h = [f"h{i}" for i in range(1, 9)]
        every = lambda ids, w="x": {"strike": [(h[i], f"{w} on {i + 1}") for i in ids], "deal": [], "gold": []}
        judged = {m: every(range(7), w) for m, w in ((QWEN, "q"), (GPTOSS, "g"), (DECIDER, "m"), (NEMOTRON, "n"))}
        out, _ = news_lens.vote(h, judged)
        self.assertEqual(news_lens.PER_SIDE, 5)
        self.assertEqual([x for x, _ in out["strike"]], h[:5])
        judged[QWEN], judged[GPTOSS] = every([0, 1]), every([0, 1])
        judged[DECIDER], judged[NEMOTRON] = every([0, 1, 7]), every([0, 1, 7])
        out, _ = news_lens.vote(h, judged)
        self.assertEqual([x for x, _ in out["strike"]], h[:2], "h8 has two votes: not a line, and the room is not filled")

    def test_a_headline_on_the_other_side_for_two_judges_does_not_stand_for_three(self):
        h = ["h1", "h2"]
        said = lambda side, other: {"strike": [(h[0], "l")] if side == "strike" else [], "deal": [(h[0], "l")] if side == "deal" else [], "gold": []}
        judged = {QWEN: said("strike", 0), GPTOSS: said("strike", 0), DECIDER: said("deal", 0), NEMOTRON: said("deal", 0)}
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
        self.assertEqual(out["models"], [QWEN, GPTOSS, NEMOTRON, DECIDER])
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
        one_free = {QWEN: judged[QWEN], DECIDER: judged[DECIDER]}                       # two answered, one of them free: Qwen alone
        out = news_lens.settle(HEADS, one_free, "k", World({}))
        self.assertEqual((out["rule"], out["models"], out["strike"]), ("single", [QWEN], judged[QWEN]["strike"]))
        self.assertIsNone(news_lens.settle(HEADS, {DECIDER: judged[DECIDER], NEMOTRON: judged[NEMOTRON]}, "k", World({})),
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
                       "decider": reply([1, 2, 4], [3]), "nemotron": reply([1, 4], [3])})
        out = self.run_it(world)
        self.assertEqual((out["rule"], [en for _, en in out["strike"]], [en for _, en in out["deal"]]),
                         ("vote", ["line one", "line two", "line four"], ["line three"]))
        self.assertEqual(out["votes"][0], ["deal", SHORT[2], [GPTOSS, QWEN, NEMOTRON, DECIDER]])
        listing = "\n".join(f"{i}. {h}" for i, h in enumerate(SHORT, start=1))
        asked = {c[2]["model"]: c for c in world.calls if "messages" in c[2] and c[2]["messages"][0]["content"] == news_lens.SYSTEM}
        self.assertEqual(set(asked), set(MODEL.values()) - {DECIDER}, "the decider has its own endpoint")
        for model, (url, headers, body, timeout) in asked.items():
            self.assertEqual(body["messages"][1]["content"], listing, "one listing, nothing else: never a price")
            self.assertEqual(body["temperature"], 0)
            if model in news_lens.FREE_MODELS:
                self.assertEqual((url, headers["Authorization"], body["max_tokens"]), (news_lens.OPENROUTER, "Bearer o", 24000))
                self.assertEqual(body["reasoning"], {"max_tokens": 10000})
                self.assertNotIn("response_format", body)
            else:
                self.assertEqual((url, headers["Authorization"]), (news_lens.URL, "Bearer g"))
        self.assertEqual(out["gold"], [(SHORT[4], "line five")], "Qwen's, and gpt-oss's: as before")
        (url, headers, body, _), = [c for c in world.calls if "messages" not in c[2]]
        self.assertEqual((url, headers["Authorization"], body["model"]), (news_lens.DECISIONS, "Bearer o", news_lens.DECIDER))
        self.assertEqual(list(body["state"]["headlines"].values()), SHORT, "the same headlines, in the same order")
        self.assertEqual(set(body), {"model", "state", "questions"})
        self.assertEqual(set(body["questions"]), {f"h{i}" for i in range(1, len(SHORT) + 1)})
        self.assertEqual({q["type"] for q in body["questions"].values()}, {"choice"})
        self.assertEqual(set(next(iter(body["questions"].values()))["criteria"]), {"strike", "deal", "neither"})

    def test_a_model_the_options_table_names_is_asked_by_it_and_the_free_deadline_is_240(self):
        self.assertEqual(news_lens.FREE_DEADLINE, 240)
        self.assertEqual(news_lens.FREE_OPTIONS, {}, "no model needs another body now that Ultra has left")
        saved = news_lens.FREE_OPTIONS
        news_lens.FREE_OPTIONS = {"vendor/needs-no-cap:free": {}}
        self.addCleanup(setattr, news_lens, "FREE_OPTIONS", saved)
        bodies = {}

        def post(url, **kwargs):
            bodies[kwargs["json"]["model"]] = kwargs["json"]
            return Reply(200, text=json.dumps({"choices": [{"message": {"content": json.dumps(
                {"strike": [], "deal": [], "gold": []})}}]}))
        for model in ("vendor/needs-no-cap:free", NEMOTRON, "vendor/other:free"):
            news_lens.ask_free(post, "o", model, news_lens.SYSTEM, "1. a headline")
        self.assertEqual(set(bodies["vendor/needs-no-cap:free"]), {"model", "temperature", "max_tokens", "messages"})
        self.assertEqual((bodies["vendor/needs-no-cap:free"]["temperature"], bodies["vendor/needs-no-cap:free"]["max_tokens"]), (0, 24000))
        for other in (NEMOTRON, "vendor/other:free"):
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
                       "decider": lambda: (release.wait(10), reply([1], [3]))[1], "nemotron": lambda: (release.wait(10), reply([1], [3]))[1]})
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
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "decider": reply([1], [3]),
                       "nemotron": lambda: (release.wait(10), reply([1], [3]))[1]})
        try:
            out = self.run_it(world)
        finally:
            release.set()
        self.assertEqual((out["rule"], out["models"]), ("vote", [QWEN, GPTOSS, DECIDER]))

    def test_a_late_answer_is_not_used_after_the_deadline(self):
        release = threading.Event()
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "decider": reply([1], [3]),
                       "nemotron": lambda: (release.wait(10), reply([1], [3]))[1]})
        news_lens.FREE_DEADLINE = 0.3
        judged = news_lens.collect(SHORT, "g", "o", world, lambda s: None)
        release.set()
        time.sleep(0.3)                                            # its thread finishes now
        self.assertEqual(sorted(judged), sorted([QWEN, GPTOSS, DECIDER]))

    def test_a_429_and_a_503_are_asked_again_inside_the_deadline_20_seconds_apart(self):
        slept = []
        seq = iter([Reply(429, text="slow down"), Reply(503, text="busy"), Reply(content=reply([1], [3]))])
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "decider": reply([1], [3]),
                       "nemotron": lambda: next(seq)})
        out = self.run_it(world, slept.append)
        self.assertEqual((slept, out["rule"], len(out["models"])), ([20, 20], "vote", 4))
        self.assertEqual(sum(c[2]["model"] == NEMOTRON and c[2]["messages"][0]["content"] == news_lens.SYSTEM for c in world.calls), 3)

    # -- the decider: a voter that writes no text ---------------------------------------------------------------------

    def answers(self, labels, n=8):
        """A Decisions answer: {number: (label, probability of it)}; every other headline "neither"."""
        out = {f"h{i}": {"type": "choice", "choice": "neither", "probabilities": {"strike": 0.1, "deal": 0.1, "neither": 0.8}}
               for i in range(1, n + 1)}
        for i, (label, p) in labels.items():
            out[f"h{i}"] = {"type": "choice", "choice": label, "probabilities": {"strike": 0.1, "deal": 0.1, "neither": 0.1, label: p}}
        return out

    def test_its_votes_are_the_top_five_a_side_by_probability_or_every_headline_it_labels(self):
        heads = [f"h{i}" for i in range(1, 9)]
        a = self.answers({1: ("strike", 0.5), 2: ("strike", 0.9), 3: ("strike", 0.7), 4: ("strike", 0.6), 5: ("deal", 0.4),
                          6: ("deal", 0.8), 8: ("strike", 0.9)})
        got = news_lens.decider_picks(a, heads)
        self.assertEqual(news_lens.DECIDER_TOP, news_lens.PER_SIDE, "the cap the other judges have")
        self.assertEqual(got, {"strike": [("h2", ""), ("h8", ""), ("h3", ""), ("h4", ""), ("h1", "")], "deal": [("h6", ""), ("h5", "")],
                               "gold": []}, "most probable first, a tie in the listing's order, no English line")
        six = self.answers({i: ("strike", 1 - i / 100) for i in range(1, 8)})
        self.assertEqual([h for h, _ in news_lens.decider_picks(six, [f"h{i}" for i in range(1, 9)])["strike"]],
                         ["h1", "h2", "h3", "h4", "h5"], "five a side, the most probable")
        every = news_lens.decider_picks(a, heads, top=len(heads))
        self.assertEqual([h for h, _ in every["strike"]], ["h2", "h8", "h3", "h4", "h1"])
        self.assertEqual([h for h, _ in every["deal"]], ["h6", "h5"])
        for bad in (None, [], "x", 3):
            self.assertIsNone(news_lens.decider_picks(bad, heads))
        self.assertEqual(news_lens.decider_picks({"h1": {"choice": "maybe"}, "h2": 5, "h3": {"choice": "deal"}}, heads),
                         {"strike": [], "deal": [("h3", "")], "gold": []}, "an unknown label or a broken answer is a vote for nothing")

    def test_it_is_asked_once_for_all_the_headlines_on_its_own_endpoint(self):
        seen = []

        def post(url, headers=None, json=None, timeout=None):
            seen.append((url, headers, json, timeout))
            return Reply(body={"answers": self.answers({1: ("strike", 0.9)}, 3)})
        got = news_lens.ask_decider(post, "key-o", ["a", "b", "c"], until=time.monotonic() + 100)
        self.assertEqual(got["strike"], [("a", "")])
        (url, headers, body, timeout), = seen
        self.assertEqual((url, headers, body["model"]), (news_lens.DECISIONS, {"Authorization": "Bearer key-o"}, news_lens.DECIDER))
        self.assertEqual(body["state"], {"about": news_lens.DECIDER_ABOUT, "headlines": {"h1": "a", "h2": "b", "h3": "c"}})
        self.assertEqual(timeout[0], 10)
        self.assertTrue(90 < timeout[1] <= 100, "what is left of the deadline")

    # -- the decider's retry: a 429 or 503 is asked again inside the deadline (SP_D_HANDOFF.md 130.18) -----------------------
    class Clock:
        """A clock the injected sleep moves, so a test runs a whole night's waits at once."""
        def __init__(self):
            self.t, self.slept = 1000.0, []

        def __call__(self):
            return self.t

        def sleep(self, s):
            self.slept.append(s)
            self.t += s

    def refused_then(self, replies, clock):
        """A post that answers from `replies` in turn (the last one for ever) and counts its calls."""
        seen, queue = [], list(replies)

        def post(url, **kwargs):
            seen.append(kwargs["timeout"])
            clock.t += 1.0                                   # a refusal takes a second
            return queue.pop(0) if len(queue) > 1 else queue[0]
        post.seen = seen
        return post

    def test_refused_several_times_it_is_asked_30_seconds_apart_and_then_answered(self):
        clock = self.Clock()
        good = Reply(body={"answers": self.answers({1: ("deal", 0.7)}, 1)})
        post = self.refused_then([Reply(429, text="token limit"), Reply(503, text="busy"), Reply(429, text="again"), good], clock)
        with io.StringIO() as out, contextlib.redirect_stdout(out):
            got = news_lens.ask_decider(post, "k", ["a"], until=clock.t + 240, sleep=clock.sleep, clock=clock)
            log = out.getvalue()
        self.assertEqual(got["deal"], [("a", "")])
        self.assertEqual((len(post.seen), clock.slept), (4, [30, 30, 30]))
        self.assertIn("HTTP 429, try 1 of 4: 'token limit'", log)
        self.assertIn("HTTP 503, try 2 of 4: 'busy'", log)
        self.assertTrue(all(timeout[1] > 0 for timeout in post.seen))

    def test_the_tries_are_capped_at_four_requests_a_night_a_call(self):
        clock = self.Clock()
        post = self.refused_then([Reply(429, text="token limit")], clock)
        self.assertIsNone(news_lens.ask_decider(post, "k", ["a"], until=clock.t + 240, sleep=clock.sleep, clock=clock))
        self.assertEqual((len(post.seen), clock.slept), (news_lens.DECIDER_TRIES, [30, 30, 30]), "no wait after the last try")
        self.assertEqual(news_lens.DECIDER_TRIES, 4)

    def test_refused_until_the_deadline_no_wait_is_begun_that_would_end_after_it(self):
        clock = self.Clock()
        post = self.refused_then([Reply(429, text="token limit")], clock)
        start = clock.t
        got = news_lens.ask_decider(post, "k", ["a"], until=start + 50, sleep=clock.sleep, clock=clock)
        self.assertIsNone(got)
        self.assertEqual(clock.slept, [30], "the second wait would end past the deadline less 10 s")
        self.assertLessEqual(clock.t, start + 50, "and the whole of it ended inside the time given")
        self.assertEqual(len(post.seen), 2)

    def test_a_retry_after_that_fits_is_honoured_and_one_longer_than_the_time_left_ends_it(self):
        clock = self.Clock()
        slow = Reply(429, text="rate limit")
        slow.headers = {"Retry-After": "75"}
        good = Reply(body={"answers": self.answers({1: ("deal", 0.7)}, 1)})
        post = self.refused_then([slow, good], clock)
        got = news_lens.ask_decider(post, "k", ["a"], until=clock.t + 240, sleep=clock.sleep, clock=clock)
        self.assertEqual((got["deal"], clock.slept), ([("a", "")], [75]), "longer than the 30 s: the server's word")
        short = Reply(429, text="rate limit")
        short.headers = {"Retry-After": "5"}
        clock = self.Clock()
        post = self.refused_then([short, good], clock)
        news_lens.ask_decider(post, "k", ["a"], until=clock.t + 240, sleep=clock.sleep, clock=clock)
        self.assertEqual(clock.slept, [30], "a shorter one does not shorten the spacing")
        long_ = Reply(429, text="rate limit")
        long_.headers = {"Retry-After": "600"}
        clock = self.Clock()
        post = self.refused_then([long_, good], clock)
        self.assertIsNone(news_lens.ask_decider(post, "k", ["a"], until=clock.t + 240, sleep=clock.sleep, clock=clock))
        self.assertEqual((clock.slept, len(post.seen)), ([], 1), "600 s does not fit in 240: not asked again, nothing waited")
        odd = Reply(429, text="rate limit")
        odd.headers = {"Retry-After": "Thu, 25 Dec 2026 21:05:00 GMT"}
        clock = self.Clock()
        post = self.refused_then([odd, good], clock)
        self.assertIsNotNone(news_lens.ask_decider(post, "k", ["a"], until=clock.t + 240, sleep=clock.sleep, clock=clock))
        self.assertEqual(clock.slept, [30], "an HTTP date is not read: the usual spacing")

    def test_a_day_quota_spent_ends_it_at_once(self):
        for text in ("Rate limit exceeded: free-models-per-day. Add 10 credits to unlock 1000 free model requests per day",
                     "You have exhausted your daily quota"):
            clock = self.Clock()
            post = self.refused_then([Reply(429, text=text)], clock)
            with io.StringIO() as out, contextlib.redirect_stdout(out):
                self.assertIsNone(news_lens.ask_decider(post, "k", ["a"], until=clock.t + 240, sleep=clock.sleep, clock=clock))
                log = out.getvalue()
            self.assertEqual((len(post.seen), clock.slept), (1, []), "one request, no wait")
            self.assertIn("quota for the day is spent", log)

    def test_the_log_has_the_status_and_a_short_piece_of_the_body_and_never_the_key_or_a_header(self):
        clock = self.Clock()
        r = Reply(429, text="token limit " + "x" * 400 + " secret-key-123")
        r.headers = {"Authorization": "Bearer secret-key-123", "Set-Cookie": "sid=abc"}
        post = self.refused_then([r], clock)
        with io.StringIO() as out, contextlib.redirect_stdout(out):
            news_lens.ask_decider(post, "secret-key-123", ["a"], until=clock.t + 240, sleep=clock.sleep, clock=clock)
            log = out.getvalue()
        self.assertIn("HTTP 429, try 1 of 4: 'token limit xxx", log)
        self.assertNotIn("secret-key-123", log)
        self.assertNotIn("sid=abc", log)
        self.assertTrue(all(len(line) < 300 for line in log.splitlines()))
        key_inside = Reply(429, text="bad key secret-key-123 here")
        clock = self.Clock()
        with io.StringIO() as out, contextlib.redirect_stdout(out):
            news_lens.ask_decider(self.refused_then([key_inside], clock), "secret-key-123", ["a"], until=clock.t + 240,
                                  sleep=clock.sleep, clock=clock)
            self.assertNotIn("secret-key-123", out.getvalue())

    def test_any_other_error_still_ends_it_and_it_never_raises(self):
        slept = []
        self.assertIsNone(news_lens.ask_decider(lambda url, **kw: Reply(404, text="gone"), "k", ["a"], sleep=slept.append))
        self.assertEqual(slept, [], "a 404 is not asked again")
        self.assertIsNone(news_lens.ask_decider(lambda url, **kw: Reply(422, text="content safety"), "k", ["a"], sleep=slept.append))
        self.assertIsNone(news_lens.ask_decider(lambda url, **kw: 1 / 0, "k", ["a"]), "never raises")
        self.assertIsNone(news_lens.ask_decider(lambda url, **kw: Reply(body={"answers": {}}), "k", ["a"]), "no answers: no votes")
        self.assertEqual(slept, [])
        tired = lambda url, **kw: Reply(429, text="token limit")  # noqa: E731
        self.assertIsNone(news_lens.ask_decider(tired, "k", ["a"], until=time.monotonic() - 1), "no time left: not asked")

    def test_the_vote_waits_for_a_decider_that_is_answered_late_inside_the_deadline(self):
        """Through collect: refused, refused, answered: the decider votes (the 12-25 case, three judges and a late fourth)."""
        clock = self.Clock()
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "decider": reply([1], [3]),
                       "nemotron": reply([1], [3])})
        real = world
        refusals = [Reply(429, text="token limit"), Reply(429, text="token limit")]

        def post(url, **kwargs):
            if url == news_lens.DECISIONS and refusals:
                return refusals.pop(0)
            return real(url, **kwargs)
        out = news_lens.collect(SHORT, "groq", "or", post, clock.sleep)
        self.assertIn(DECIDER, out)
        self.assertEqual(clock.slept[:2], [30, 30])

    def test_it_votes_but_never_writes_a_line_a_gold_pick_or_the_sum_up(self):
        # three votes on headline 1 and 3, the decider on both: the lines are Groq's and Nemotron's
        world = World({"qwen": reply([1], [3], [5]), "gptoss": reply([2], [3], [6]), "decider": reply([1, 2], [3]),
                       "nemotron": reply([1, 2], [])})
        out = self.run_it(world)
        self.assertEqual(out["rule"], "vote")
        self.assertEqual([en for _, en in out["strike"]], ["line one", "line two"][:len(out["strike"])])
        for _, en in out["strike"] + out["deal"]:
            self.assertTrue(en.startswith("line "), "the decider has no text: its empty line is never the line")
        self.assertEqual(out["gold"], [(SHORT[4], "line five")], "Groq's pair, as before")
        sums = [c for c in world.calls if "messages" in c[2] and c[2]["messages"][0]["content"] == news_lens.SUM_UP]
        self.assertEqual([c[2]["model"] for c in sums], [GPTOSS])
        self.assertEqual(len([c for c in world.calls if "messages" not in c[2]]), 1, "one call, not a call per headline")

    def test_one_line_alone_gets_the_fixed_sentence_and_the_model_is_not_asked_to_sum_it_up(self):
        """The master, 2027-01-02: the sum-up of a lone headline repeated it word for word."""
        world = World({"qwen": reply([1], []), "gptoss": reply([1], []), "decider": reply([1], []), "nemotron": reply([1], [])})
        out = self.run_it(world)
        self.assertEqual(out["rule"], "vote")
        self.assertEqual(out["read"], news_lens.LONE["strike"])
        self.assertEqual([c for c in world.calls if "messages" in c[2] and c[2]["messages"][0]["content"] == news_lens.SUM_UP], [])
        world = World({"qwen": reply([], [3]), "gptoss": reply([], [3]), "decider": reply([], [3]), "nemotron": reply([], [3])})
        self.assertEqual(self.run_it(world)["read"], news_lens.LONE["deal"])
        # the rule of November (two judges agreeing) goes the same way
        world = World({"qwen": reply([1], []), "gptoss": reply([1], []), "decider": Reply(404, text="gone"),
                       "nemotron": Reply(500, text="down")})
        out = self.run_it(world)
        self.assertEqual((out["rule"], out["read"]), ("agree", news_lens.LONE["strike"]))
        self.assertEqual([c for c in world.calls if "messages" in c[2] and c[2]["messages"][0]["content"] == news_lens.SUM_UP], [])

    def test_the_decider_is_a_fourth_vote_three_are_enough_and_below_three_the_rule_of_november_stands(self):
        world = World({"qwen": reply([1], []), "gptoss": reply([1], []), "decider": Reply(404, text="gone"),
                       "nemotron": reply([1], [])})
        out = self.run_it(world)
        self.assertEqual((out["rule"], out["models"]), ("vote", [QWEN, GPTOSS, NEMOTRON]), "three of four answered")
        self.assertEqual([h for h, _ in out["strike"]], [SHORT[0]])
        world = World({"qwen": reply([1], []), "gptoss": reply([1], []), "decider": reply([1], []),
                       "nemotron": Reply(500, text="boom")})
        out = self.run_it(world)
        self.assertEqual((out["rule"], out["models"]), ("vote", [QWEN, GPTOSS, DECIDER]))
        self.assertEqual([h for h, _ in out["strike"]], [SHORT[0]], "the decider's vote is the third")
        world = World({"qwen": reply([1], []), "gptoss": reply([1], []), "decider": Reply(404, text="gone"),
                       "nemotron": Reply(500, text="boom")})
        out = self.run_it(world)
        self.assertEqual((out["rule"], out["models"]), ("agree", list(news_lens.MODELS)), "the rule of 11-04")

    def test_a_fenced_reply_and_a_broken_one(self):
        self.assertEqual(news_lens.parse_reply('Here it is:\n```json\n{"a": 1}\n```'), {"a": 1})
        for bad in ("", "no json here", "{broken", None, "[1, 2]"):
            self.assertIsNone(news_lens.parse_reply(bad), repr(bad))
        world = World({"qwen": reply([1], [3]), "gptoss": reply([1], [3]), "decider": "I could not decide.",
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
