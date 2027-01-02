"""The lens's headlines (intelligence/news_lens.py; SP_D_HANDOFF.md 130.21): only a US or Israeli strike on Iran, or a deal
between the US or Israel and Iran, for all four judges; one story prints once; "In short" says only what the printed lines say
and calls no line a strong move. The real cases: 12-30 (Syria-Israel talks under "Toward a deal"), 12-27 (a strike in Lebanon
under strike, the same Ulianov statement twice). No network.

    python tests/test_news_scope.py
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "research"))
from intelligence import news_lens  # noqa: E402

# 12-27's two reports of one statement (the shadow ledger's headlines): Ulianov on the nuclear talks' deadlock
ULIANOV_1 = "اولیانوف: مذاکرات ایران و آمریکا درباره برنامه هسته‌ای به بن‌بست رسیده است"
ULIANOV_2 = "مقام روس:‌ مذاکرات هسته ای ایران و آمریکا به بن‌بست رسیده است"
# 12-26's three reports of one warning by a militia about the US embassy in Baghdad
KATAIB_1 = "کتائب حزب‌الله عراق: ساکنان اطراف سفارت آمریکا در بغداد باید از ساعت ۱۸، دست‌کم ۲۵۰ متر از سفارت فاصله بگیرند!"
KATAIB_2 = "کتائب حزب‌الله عراق: ساکنان مناطق اطراف سفارت آمریکا در بغداد باید از ساعت ۱۸، دست‌کم ۲۵۰ متر از سفارت فاصله بگیرند تمام"
# different events of the same days, which must stay two
TRUMP_VETO = "ترامپ تهدید کرد هر بودجه دفاعی که جنگ با ایران را محدود کند وتو می‌کند"
TRUMP_CHINA = "ترامپ: رئیس‌جمهور چین خواهان پایان جنگ با ایران است"
QATAR_OMAN = "قطر و عمان مذاکرات تازه‌ای برای کاهش تنش‌های منطقه‌ای آغاز کرده‌اند"
ISRAEL_ALERT = "ارتش اسرائیل درباره حمله احتمالی به ایران به دستور ترامپ در حالت آماده‌باش است"


class TheScope(unittest.TestCase):
    def test_all_four_judges_get_the_same_scope(self):
        for text in (news_lens.SYSTEM, *news_lens.DECIDER_CRITERIA.values()):
            self.assertNotIn("@", text, "no placeholder left in a prompt")
        for scope in (news_lens.SCOPE_STRIKE, news_lens.SCOPE_DEAL):
            self.assertIn(scope, news_lens.SYSTEM)
        self.assertIn(news_lens.SCOPE_STRIKE, news_lens.DECIDER_CRITERIA["strike"])
        self.assertIn(news_lens.SCOPE_DEAL, news_lens.DECIDER_CRITERIA["deal"])
        self.assertIn(news_lens.SCOPE_NEITHER, news_lens.SYSTEM)
        self.assertIn(news_lens.SCOPE_NEITHER, news_lens.DECIDER_CRITERIA["neither"])
        self.assertIn("Syria", news_lens.SCOPE_NEITHER)
        self.assertIn("Lebanon", news_lens.SCOPE_NEITHER)

    def test_the_sum_up_is_asked_for_only_what_the_lines_say(self):
        for prompt in (news_lens.SYSTEM, news_lens.SUM_UP):
            flat = " ".join(prompt.split())
            self.assertIn("no line called a strong" if prompt is news_lens.SUM_UP else "no headline called a strong", flat)
        self.assertNotIn("how strongly", news_lens.SUM_UP)
        self.assertNotIn("how strongly", news_lens.SYSTEM)

    def test_the_decider_body_carries_the_scope(self):
        body = news_lens.decider_body(["a", "b"])
        self.assertIn(news_lens.SCOPE_NEITHER, json.dumps(body))

    def test_the_prompt_version_is_three_and_the_old_lines_have_none(self):
        self.assertEqual(news_lens.PROMPT_VERSION, 3)
        self.assertEqual({}.get("prompt_version", 1), 1, "a recorded line without the key is version 1")


class TheSameStory(unittest.TestCase):
    def test_the_same_statement_in_two_channels_is_one_story(self):
        self.assertTrue(news_lens.same_story(ULIANOV_1, ULIANOV_2))
        self.assertTrue(news_lens.same_story(KATAIB_1, KATAIB_2))

    def test_two_different_events_stay_two(self):
        for a, b in ((TRUMP_VETO, TRUMP_CHINA), (TRUMP_CHINA, ISRAEL_ALERT), (QATAR_OMAN, ISRAEL_ALERT), (ULIANOV_1, QATAR_OMAN),
                     (TRUMP_VETO, ISRAEL_ALERT), (KATAIB_1, ULIANOV_1)):
            self.assertFalse(news_lens.same_story(a, b), (a, b))

    def test_a_headline_is_its_own_story_and_two_empty_ones_are_not_one(self):
        self.assertTrue(news_lens.same_story(ULIANOV_1, ULIANOV_1))
        self.assertFalse(news_lens.same_story("", ""))


def judged_for(heads, picks):
    """{model: {"strike": [(headline, line)], "deal": [...], "gold": []}} from picks {model: {side: [index]}} (1-based)."""
    out = {}
    for model, sides in picks.items():
        out[model] = {side: [(heads[i - 1], f"line {i}") for i in ids] for side, ids in sides.items()}
        out[model].setdefault("gold", [])
        out[model].setdefault("strike", [])
        out[model].setdefault("deal", [])
    return out


class TheOnceRule(unittest.TestCase):
    HEADS = [ULIANOV_1, TRUMP_VETO, ULIANOV_2, QATAR_OMAN, ISRAEL_ALERT, TRUMP_CHINA]
    MODELS = (news_lens.MODELS[0], news_lens.MODELS[1], news_lens.FREE_MODELS[0], news_lens.DECIDER)

    def test_the_twin_is_left_out_the_better_voted_prints_and_the_next_fills_the_slot(self):
        q, g, n, d = self.MODELS
        judged = judged_for(self.HEADS, {q: {"strike": [1, 3, 2, 5]}, g: {"strike": [3, 1, 2, 5]}, n: {"strike": [3, 2, 5]},
                                         d: {"strike": [1, 2]}})
        merged = []
        out, votes = news_lens.vote(self.HEADS, judged, merged)
        printed = [h for h, _ in out["strike"]]
        self.assertEqual(printed, [TRUMP_VETO, ULIANOV_1, ISRAEL_ALERT], "four votes, then the three-vote story once, then the next")
        self.assertEqual(merged, [[ULIANOV_1, ULIANOV_2]])
        self.assertEqual(len(votes[("strike", ULIANOV_2)]), 3, "the record keeps every vote, merged or not")

    def test_the_higher_voted_twin_is_the_one_printed(self):
        q, g, n, d = self.MODELS
        judged = judged_for(self.HEADS, {q: {"strike": [3]}, g: {"strike": [3]}, n: {"strike": [3, 1]}, d: {"strike": [3, 1]}})
        out, _ = news_lens.vote(self.HEADS, judged, [])
        self.assertEqual([h for h, _ in out["strike"]], [ULIANOV_2], "four votes against two")

    def test_a_pair_on_two_sides_is_one_story_too(self):
        q, g, n, d = self.MODELS
        judged = judged_for(self.HEADS, {q: {"strike": [1], "deal": [3]}, g: {"strike": [1], "deal": [3]}, n: {"strike": [1]},
                                         d: {"strike": [1], "deal": [3]}})
        out, _ = news_lens.vote(self.HEADS, judged, [])
        self.assertEqual((len(out["strike"]), len(out["deal"])), (1, 0), "the three-vote strike stands; its twin on the deal side has two")

    def test_the_vote_threshold_is_unchanged(self):
        q, g, n, d = self.MODELS
        judged = judged_for(self.HEADS, {q: {"strike": [2]}, g: {"strike": [2]}})
        self.assertEqual(news_lens.vote(self.HEADS, judged, [])[0], {"strike": [], "deal": []}, "two of two is not three")
        self.assertEqual(news_lens.VOTE_MIN, 3)

    def test_the_two_judge_rule_prints_a_story_once_too(self):
        heads = self.HEADS
        a = {"strike": [(heads[0], "line 1"), (heads[2], "line 3"), (heads[1], "line 2")], "deal": [], "gold": []}
        out = news_lens.agree(a, a)
        self.assertEqual([h for h, _ in out["strike"]], [heads[0], heads[1]])

    def test_a_settled_night_says_how_it_was_judged_and_what_it_merged(self):
        q, g, n, d = self.MODELS
        judged = judged_for(self.HEADS, {q: {"strike": [1, 3]}, g: {"strike": [1, 3]}, n: {"strike": [1, 3]}, d: {"strike": [1]}})
        out = news_lens.settle(self.HEADS, judged, None, lambda *a, **k: None)
        self.assertEqual(out["prompt_version"], 3)
        self.assertEqual(out["merged"], [[ULIANOV_1, ULIANOV_2]])
        self.assertEqual(out["rule"], "vote")


class TheSumUp(unittest.TestCase):
    LINES = ["Russia says Iran-US nuclear talks at deadlock", "Trump threatens to veto the defense budget"]

    def read(self, text):
        return news_lens._read(text, ["x"], self.LINES)

    def test_what_the_lines_say_passes(self):
        self.assertIsNotNone(self.read("Both lines point toward a strike: talks at a deadlock and a veto threat from Trump."))

    def test_a_line_called_a_strong_move_is_dropped(self):
        for text in ("One line is a strong sign toward a strike, and the other adds to it.",
                     "A significant move toward a strike, with a veto threat from Trump.",
                     "Mixed, with a major step toward a deal in one of the lines."):
            self.assertIsNone(self.read(text), text)

    def test_a_name_the_printed_lines_do_not_carry_is_dropped(self):
        self.assertIsNone(self.read("Both lines point toward a strike: Lavrov sees a deadlock and Trump threatens a veto."))
        self.assertIsNone(self.read("Toward a strike, with Syria and Israel in talks and a veto threat."))

    def test_iran_and_the_scope_words_need_no_line(self):
        self.assertIsNotNone(self.read("Toward a strike on Iran: the US side sees a deadlock and threatens a veto."))

    def test_a_sentence_first_word_is_not_a_name(self):
        self.assertIsNotNone(self.read("Mixed tonight. Talks at a deadlock beside a veto threat from Trump."))

    def test_the_read_of_a_single_judge_is_held_to_its_own_lines(self):
        reply = {"strike": [{"id": 1, "en": "Russia says Iran-US nuclear talks at deadlock"}, {"id": 2, "en": "Russia says the talks stand still"}],
                 "read": "Two lines toward a strike: Lavrov says talks are at a deadlock."}
        self.assertIsNone(news_lens.validate(reply, [ULIANOV_1, ULIANOV_2])["read"])
        reply["read"] = "Two lines toward a strike: Russia says talks are at a deadlock."
        self.assertIsNotNone(news_lens.validate(reply, [ULIANOV_1, ULIANOV_2])["read"])

    def test_a_lone_line_has_no_read_and_no_model_call(self):
        """The master, 2027-01-02: one headline alone is not summed up (the sum-up repeated it); it stands alone, with no "In short"."""
        self.assertFalse(hasattr(news_lens, "LONE"), "the fixed sentence was taken out: both reviewers would print the line alone")
        self.assertTrue(news_lens._lone({"strike": [("h", "x")], "deal": []}))
        self.assertTrue(news_lens._lone({"strike": [], "deal": [("h", "x")]}))
        self.assertFalse(news_lens._lone({"strike": [("h", "x")], "deal": [("g", "y")]}), "one each is two lines")
        self.assertFalse(news_lens._lone({"strike": [], "deal": []}))
        # the judge's own read, when one judge alone answers, is dropped the same way
        reply = {"strike": [{"id": 1, "en": "Russia says Iran-US nuclear talks at deadlock"}], "read": "Russia says the talks are at a deadlock."}
        self.assertIsNone(news_lens.validate(reply, [ULIANOV_1])["read"])

    def test_the_sum_up_is_given_is_urged_to_where_a_printed_line_says_should(self):
        lines = ["Joe Kent: Trump should back away from war with Iran", "Aides say he shouldn't go", "Trump: they should not strike",
                 "Should Iran talk? Trump asks", "Officials: he Should stay"]
        before = list(lines)
        given = news_lens._sum_input(lines)
        self.assertEqual(lines, before, "the printed lines are never changed")
        self.assertNotIn("should", given.lower().replace("\n- should iran talk", ""), "no 'should' after a word reaches the model")
        self.assertIn("- Joe Kent: Trump is urged to back away from war with Iran", given)
        self.assertIn("- Aides say he is urged not to go", given)
        self.assertIn("- Trump: they is urged not to strike", given)
        self.assertIn("- Should Iran talk? Trump asks", given, "a line that starts with 'Should' stays as it is")
        self.assertIn("- Officials: he is urged to stay", given)
        # a sum-up that still says "should" is dropped, and the checks read the printed lines
        self.assertIsNone(news_lens._read("Joe Kent says Trump should back away from war with Iran.", ["h"], lines[:1]))
        self.assertEqual(news_lens._drop_rule("Joe Kent says Trump should back away from war with Iran.", ["h"], lines[:1]), "advice")
        self.assertIsNotNone(news_lens._read("Joe Kent urges Trump to back away from war with Iran.", ["h"], lines[:1]))

    def test_a_dropped_sum_up_logs_the_rules_name_and_never_the_text(self):
        import io
        from contextlib import redirect_stdout
        lines = ["US cargo planes move to the Middle East"]
        for text, rule in (("Buy gold now because cargo planes move.", "advice"), ("Tiny.", "length"), ("", "empty"),
                           ("A major move: US cargo planes go to the Middle East.", "strong"), ("US cargo planes move to the Middle East, says Zed.", "name"),
                           ("Zed says US cargo planes move to the Middle East.", "first_word"),
                           ("US cargo planes move to the Middle East and 9 ships follow.", "number")):
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                self.assertIsNone(news_lens._read(text, ["US cargo planes"], lines, log=True))
            self.assertEqual(buffer.getvalue().strip(), f"LENS NEWS: the sum-up was dropped ({rule})", rule)
            self.assertNotIn("cargo", buffer.getvalue(), "never any text")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            self.assertIsNotNone(news_lens._read("US cargo planes move to the Middle East.", ["US cargo planes"], lines, log=True))
        self.assertEqual(buffer.getvalue(), "", "a sum-up that stands logs nothing")

    def test_the_sum_up_never_says_should(self):
        for text in (news_lens.SYSTEM, news_lens.SUM_UP):
            flat = " ".join(text.split())
            self.assertIn('Never use the word "should"', flat)
            self.assertIn('"urges", "calls for" or "wants"', flat)


class TheShadowKeepsBothKinds(unittest.TestCase):
    def test_a_recorded_night_of_either_version_is_read_and_tells_its_version(self):
        import llm_shadow
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "llm_shadow.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"date": "2026-12-30", "judges": {}}) + "\n")               # version 1: no key
                f.write(json.dumps({"date": "2026-12-31", "prompt_version": 2, "judges": {}}) + "\n")
            self.assertTrue(llm_shadow._recorded(path, "2026-12-30"))
            self.assertTrue(llm_shadow._recorded(path, "2026-12-31"))
            with open(path, encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
            self.assertEqual([r.get("prompt_version", 1) for r in rows], [1, 2])
        with open(llm_shadow.__file__, encoding="utf-8") as f:
            self.assertIn('"prompt_version": news_lens.PROMPT_VERSION', f.read())


class TheReview(unittest.TestCase):
    """The master's review of 2027-01-01."""
    LINES = ["US says Iran talks at deadlock", "Israelis and Americans weigh a strike, Reuters says"]

    def read(self, text):
        return news_lens._read(text, ["x"], self.LINES)

    def test_abbreviations_and_peoples_are_not_unknown_names(self):
        self.assertIsNotNone(self.read("The U.S. sees a deadlock; Americans and Israelis weigh a strike, says Reuters."))
        self.assertIsNotNone(self.read("Mixed: the U.S. and Iranians are at a deadlock and Israelis weigh a strike."))
        self.assertEqual(news_lens._names("The U.S. and the U.N. met", skip_first=True), {"us", "un"})

    def test_a_real_unknown_name_is_still_dropped(self):
        self.assertIsNone(self.read("The U.S. sees a deadlock; Lavrov weighs a strike, says Reuters."))

    def test_of_two_headlines_of_one_story_on_two_sides_the_better_voted_is_printed(self):
        heads = [ULIANOV_1, TRUMP_VETO, ULIANOV_2, QATAR_OMAN]
        q, g, n, d = TheOnceRule.MODELS
        # the strike twin (#1) has three votes, its deal twin (#3) has four: the deal one prints, the strike one is left out
        judged = judged_for(heads, {q: {"strike": [1], "deal": [3]}, g: {"strike": [1], "deal": [3]}, n: {"strike": [1], "deal": [3]},
                                    d: {"deal": [3]}})
        merged = []
        out, _ = news_lens.vote(heads, judged, merged)
        self.assertEqual(([h for h, _ in out["strike"]], [h for h, _ in out["deal"]]), ([], [ULIANOV_2]))
        self.assertEqual(merged, [[ULIANOV_2, ULIANOV_1]])

    def test_the_tie_on_two_sides_goes_to_the_earlier_headline_then_strike(self):
        heads = [ULIANOV_1, TRUMP_VETO, ULIANOV_2]
        q, g, n, d = TheOnceRule.MODELS
        judged = judged_for(heads, {q: {"strike": [1], "deal": [3]}, g: {"strike": [1], "deal": [3]}, n: {"strike": [1], "deal": [3]}})
        out, _ = news_lens.vote(heads, judged, [])
        self.assertEqual(([h for h, _ in out["strike"]], [h for h, _ in out["deal"]]), ([ULIANOV_1], []))

    def test_the_per_side_cap_and_the_order_inside_a_side_are_as_before(self):
        heads = [f"{w} {w}a {w}b {w}c" for w in ("alpha", "bravo", "charlie", "delta", "echo")]
        q, g, n, d = TheOnceRule.MODELS
        judged = judged_for(heads, {q: {"strike": [1, 2, 3, 4]}, g: {"strike": [2, 3, 4, 1]}, n: {"strike": [4, 3, 2, 5]}, d: {"strike": [4, 5]}})
        out, _ = news_lens.vote(heads, judged, [])
        self.assertEqual([h for h, _ in out["strike"]], [heads[3], heads[1], heads[2]], "4 votes, then 3 and 3 by the listing, 3 a side")


class TheTone(unittest.TestCase):
    """The sum-up told as a friend would (the owner, 2027-01-02) and up to five headlines a side; the rules are the old ones."""

    def test_both_prompts_ask_for_the_same_tone_and_name_the_phrases_to_avoid(self):
        for prompt in (news_lens.SYSTEM, news_lens.SUM_UP):
            flat = " ".join(prompt.split())
            self.assertIn("well-informed friend", flat)
            self.assertIn("at most 280 characters", flat)
            for phrase in ("mixed signals", "indicating", "diplomatic outreach", "suggests", "hints"):
                self.assertIn(phrase, flat)
        self.assertIn("up to 5 a side", " ".join(news_lens.SYSTEM.split()))
        self.assertNotIn("at most 3 a side", news_lens.SYSTEM)
        self.assertEqual((news_lens.PER_SIDE, news_lens.DECIDER_TOP, news_lens.VOTE_MIN), (5, 5, 3))

    def test_five_a_side_is_a_ceiling_the_prompt_does_not_ask_to_undercut_and_the_lean_is_a_sentence(self):
        self.assertIn("up to 5 a side, and only those that clearly qualify", news_lens.SYSTEM)
        self.assertNotIn("fewer is better", news_lens.SYSTEM, "measured 2027-01-02: it kept 13 lines on six nights against prompt 2's 14")
        self.assertNotIn("never a target", news_lens.SYSTEM)
        for text in (news_lens.SYSTEM, news_lens.SUM_UP):
            flat = " ".join(text.split())
            self.assertIn("one full sentence with a subject and a verb", flat)
            self.assertIn("never as a fragment tacked on at the end", flat)

    def test_the_example_is_invented_and_its_facts_cannot_reach_a_night(self):
        self.assertIn("invented", news_lens.SUM_UP)
        self.assertNotIn("invented example", news_lens.SYSTEM, "the example is the sum-up call's alone")
        printed = ["US army says it struck a base in Iran", "Iran's foreign minister says talks go on"]
        copied = "Freedonia says its navy will escort tankers through the strait. One step toward a strike, one toward a deal."
        self.assertIsNone(news_lens._read(copied, ["h1", "h2"], printed), "the example's names are not in the printed lines")
        self.assertIsNone(news_lens._read("Ruritania's envoy says the talks restart next week.", ["h1"], printed))

    def test_a_friendly_sum_up_passes_and_the_old_rules_still_drop(self):
        printed = ["US army says it struck a base in Iran", "Iran's foreign minister says talks go on"]
        ok = ("The US army says it struck a base in Iran. Iran's foreign minister says talks go on. So one step toward a strike, "
              "and one toward a deal.")
        self.assertEqual(news_lens._read(ok, ["h1", "h2"], printed), ok)
        self.assertEqual(news_lens.READ_CHARS, 280)
        filler = ", and talks go on"
        self.assertIsNotNone(news_lens._read("The US says it struck a base in Iran" + filler * 14 + ".", ["h"], printed), "under the bound")
        self.assertIsNone(news_lens._read("The US says it struck a base in Iran" + filler * 20 + ".", ["h"], printed), "over it")
        self.assertIsNone(news_lens._read("The US struck a base in Iran, a major step toward a strike on Iran.", ["h"], printed))
        self.assertIsNone(news_lens._read("Trump says the US struck a base in Iran.", ["h"], printed), "a first word that is a name of no line")
        self.assertIsNotNone(news_lens._read("Iran's foreign minister says talks go on.", ["h"], printed), "a first word the lines carry")
        self.assertIsNotNone(news_lens._read("The US says it struck a base in Iran. He adds that talks go on.", ["h"], printed),
                             "a pronoun opens a sentence: it names no one (measured: 'He adds ...' was dropped, 2027-01-02)")
        self.assertIsNone(news_lens._read("The US struck a base in Iran and 5 ships are out, so buy now.", ["h"], printed))


class TheLongestNight(unittest.TestCase):
    """Five a side (2027-01-02): the longest message NIGHT can now make still goes in one piece, inside Telegram's limit."""

    def test_five_a_side_of_90_characters_with_a_280_character_sum_up_fits(self):
        import re
        from datetime import date
        sys.path.insert(0, os.path.join(HERE, "..", "kpi"))
        import kpi_nightly
        from alerts import telegram_nightly as tn
        from analysis import nightly
        funds = nightly.funds_view(kpi_nightly.flows_for(date(2026, 11, 11)), date(2026, 11, 11))
        v = kpi_nightly.view(funds)
        line = lambda i: "X" * 88 + str(i % 10)
        v["news"] = {"strike": [("h", line(i)) for i in range(5)], "deal": [("h", line(i)) for i in range(5)],
                     "gold": [("h", line(i)) for i in range(2)], "read": "R" * news_lens.READ_LIMIT}
        v["headlines"] = 70
        v["odds"] = [(date(2027, 1, 3), 0.82, 0.88), (date(2027, 1, 15), 0.46, 0.5)]
        text = tn.build_nightly_message(v)
        self.assertLess(len(re.sub(r"</?[bi]>", "", text)), tn.MESSAGE_LIMIT - 600, "with room to spare")
        self.assertEqual(len(tn.parts(text)), 1)
        from alerts import telegram_lens
        lens = telegram_lens.build_lens_message(dict(v, strikes=None, deals=None, base=None, flags={}, first_case=None))
        self.assertLess(len(re.sub(r"</?[bi]>", "", lens)), 4096)


class TheOddsWords(unittest.TestCase):
    def test_only_none_says_no_market_priced_it(self):
        from alerts import telegram_lens
        lines = {state: telegram_lens._event({"odds": [], "odds_read": state, "news": None, "headlines": 0})[1]
                 for state in ("none", "unread", "unparsed", "near", None)}
        priced = [s for s, line in lines.items() if "No market priced" in line]
        self.assertEqual(priced, ["none"], "a state the read did not give says unread, never that no market priced it")
        self.assertEqual(lines[None], lines["unread"])
        self.assertEqual(len({lines["unread"], lines["unparsed"], lines["near"], lines["none"]}), 4)
        self.assertEqual(lines["none"], "<i>No market priced a US strike on Iran tonight.</i>")
        self.assertEqual(lines["unread"], "<i>US strike odds for Iran could not be loaded tonight.</i>")
        self.assertEqual(lines["unparsed"], "<i>US strike market wording not recognised tonight.</i>")
        self.assertEqual(lines["near"], "<i>No US strike market on Iran ends two or more days ahead.</i>")

    def test_odds_shown_say_nothing_of_the_read(self):
        from datetime import date
        from alerts import telegram_lens
        text = "\n".join(telegram_lens._event({"odds": [(date(2027, 1, 3), 0.82, None)], "odds_read": "ok", "news": None, "headlines": 0}))
        self.assertIn("No US air or missile strike on Iranian soil by ", text)
        self.assertNotIn("Ceasefire holds", text)
        self.assertNotIn("No market", text)
        two = "\n".join(telegram_lens._event({"odds": [(date(2027, 1, 3), 0.82, 0.88), (date(2027, 1, 15), 0.46, None)],
                                              "odds_read": "ok", "news": None, "headlines": 0}))
        self.assertRegex(two, r"soil by \d+ Dey: 82 in 100 \(was 88\); by \d+ Dey: 46 in 100\n<i>Real-money odds, Polymarket</i>")


if __name__ == "__main__":
    unittest.main(verbosity=1)
