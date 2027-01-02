"""KPI -- the nightly LENS (SP_D_HANDOFF.md sections 84-86).

The owner, 2026-10-30: "the system lens HAVE to see all these, and provide a valid analysis"; on the preview of
2026-10-31, the AI model's part "1-approved. 2-go ahead".

Load-bearing properties:
- the ceasefire's odds are Polymarket's ladder, soonest first; a failed read is an empty list, never a raise;
- the headline filter is the research labelling's, character for character (that script is frozen for E-9);
- the model only picks and translates: a pick outside the headlines, on both sides, beyond three a side, or a
  translation carrying a number its headline does not carry is dropped; an unreadable reply, no key or a spent
  daily quota leaves the news out;
- the translation keeps who says it and a condition as a condition (9 Aban's three rounds, SP-D 87);
- the channels are paged back from their oldest message, text or not: a page of photos alone is not the end;
- the case summary is computed from the seed, never written by hand;
- every number the message prints is computed in analysis/lens.py; the message formats;
- the read's flags come from the numbers, never from the model;
- the message keeps Persian dates, its four blocks and the last line, and fits Telegram at its longest;
- it goes once per Tehran day from 21:00, behind config.lens.send, needs no database, and never raises.

No test here reaches the network: every fetcher and the transport are substituted (kpi_coherence.test_27).
"""

import json
import os
import re
import sys
import unittest
from datetime import date, datetime

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "research"))

import collector.polymarket as polymarket  # noqa: E402
from alerts import telegram_lens  # noqa: E402
from analysis import cases, lens  # noqa: E402
from intelligence import news_lens  # noqa: E402

LADDER = [{"question": "US x Iran ceasefire continues through November 8?", "endDate": "2026-11-09T00:00:00Z",
           "outcomePrices": "[\"0.71\", \"0.29\"]", "volume": "900000"},
          {"question": "US x Iran ceasefire continues through November 2?", "endDate": "2026-11-03T00:00:00Z",
           "outcomePrices": "[\"0.916\", \"0.084\"]", "volume": "200000"},
          {"question": "US x Iran ceasefire continues through October 28?", "endDate": "2026-10-29T00:00:00Z",
           "outcomePrices": "[\"0.99\", \"0.01\"]", "volume": "1"},
          {"question": "US x Iran ceasefire continues through the midterms?", "endDate": "2026-11-04T00:00:00Z",
           "outcomePrices": "[\"0.89\", \"0.11\"]", "volume": "1"},
          {"question": "Will the Iranian regime fall before 2027?", "endDate": "2027-01-01T00:00:00Z",
           "outcomePrices": "[\"0.05\", \"0.95\"]", "volume": "1"},
          {"question": "US x Iran ceasefire continues through November 20?", "endDate": "2026-11-21T00:00:00Z",
           "outcomePrices": "not json", "volume": "1"}]
HEADS = ["فعالیت بی سابقه آمریکا در نزدیکی مرز و ۸۰ فروند تانکر سوخت‌رسان در اسرائیل",
         "مذاکره‌کنندگان قطری ۱۲ ساعت است که در تهران هستند و مذاکرات ادامه دارد",
         "ترامپ: مذاکراتی در جریان است؛ آن‌ها می‌خواهند مذاکره کنند",
         "قیمت نفت برنت از ۱۱۸ دلار عبور کرد"]


def candles():
    return {"geram18": [{"date": "2026-10-31", "close": 256_000_000.0}, {"date": "2026-10-29", "close": 262_235_000.0},
                        {"date": "2026-10-28", "close": 264_084_000.0}],
            "ons": [{"date": "2026-10-30", "close": 3879.28}, {"date": "2026-10-29", "close": 4025.06}],
            "price_dollar_rl": [{"date": "2026-10-29", "close": 2_710_600.0}],
            "crypto-tether-irr": [{"date": "2026-10-30", "close": 2_732_450.0}, {"date": "2026-10-29", "close": 2_712_620.0}],
            "tether_history": [{"date": "2026-10-22", "close": 2_717_610.0}, {"date": "2026-10-29", "close": 2_712_620.0},
                               {"date": "2026-10-30", "close": 2_732_450.0}]}


def view(**over):
    seed = cases.load()
    market = lens.market_now(256_500_000.0, 3876.0, 2_740_000.0, candles(), "2026-10-31")
    odds, _ = lens.odds_view(polymarket.parse(LADDER, date(2026, 10, 31)), {"2026-11-08": 0.745}, date(2026, 10, 31))
    v = {"at": datetime(2026, 10, 31, 21, 5), "market": market, "odds": odds, "odds_state": {},
         "news": {"strike": [(HEADS[0], "Unprecedented US activity near the border; 80 US tankers in Israel")],
                  "deal": [(HEADS[1], "Qatari negotiators have been in Tehran for 12 hours; talks go on")]},
         "headlines": 4, "strikes": cases.summary(seed, "strike"), "deals": cases.summary(seed, "deal"),
         "base": seed["base"], "first_case": min(c["date"] for c in seed["cases"])}
    v["flags"] = lens.read_flags(market, odds, v["strikes"])
    v.update(over)
    return v


class LensKPI(unittest.TestCase):

    def test_01_the_odds_are_the_ceasefire_ladder_soonest_first(self):
        got = polymarket.parse(LADDER, date(2026, 10, 31))
        self.assertEqual([g[0] for g in got], [date(2026, 11, 2), date(2026, 11, 8)])
        self.assertAlmostEqual(got[0][1], 0.916)
        self.assertEqual(polymarket.parse(None, date(2026, 10, 31)), [])

    def test_02_a_failed_read_of_the_odds_is_empty_never_a_raise(self):
        real = polymarket.requests.get
        try:
            def boom(*a, **k):
                raise ConnectionError("down")
            polymarket.requests.get = boom
            self.assertEqual(polymarket.ceasefire_odds(datetime(2026, 10, 31, 17)), [])
        finally:
            polymarket.requests.get = real

    def test_03_the_headline_filter_is_the_labellings_character_for_character(self):
        import label_news_days
        self.assertEqual(news_lens.RELEVANT.pattern, label_news_days.RELEVANT.pattern)
        with open(os.path.join(ROOT, "research", "label_news_days.py"), encoding="utf-8") as f:
            self.assertIn(news_lens.MARKS.pattern, f.read())
        self.assertEqual(news_lens.MAX_HEADLINES, label_news_days.MAX_HEADLINES)
        self.assertEqual(news_lens.CHANNELS, label_news_days.CHANNELS)
        self.assertEqual(news_lens.MODEL, label_news_days.MODEL)
        self.assertIsNone(news_lens.headline("سلام"))
        self.assertEqual(news_lens.headline("🔺 قیمت نفت برنت از ۱۱۸ دلار عبور کرد\nمتن"), HEADS[3])

    def test_04_the_model_only_picks_and_translates(self):
        reply = {"strike": [{"id": 1, "en": "80 US tankers in Israel"}, {"id": 9, "en": "a headline it was not given"},
                            {"id": 4, "en": "Brent passed $120 a barrel"}],
                 "deal": [{"id": 1, "en": "the same headline on both sides"}, {"id": 2, "en": "Qatari talks <12 hours>"},
                          {"id": 3, "en": "Trump: talks are going on"}, {"id": 4, "en": "Brent above $118"},
                          {"en": "no id"}]}
        got = news_lens.validate(reply, HEADS)
        self.assertEqual([en for _, en in got["strike"]], ["80 US tankers in Israel"])   # 9 absent, 120 invented
        self.assertEqual([en for _, en in got["deal"]], ["Qatari talks &lt;12 hours&gt;", "Trump: talks are going on",
                                                         "Brent above $118"])
        self.assertIsNone(news_lens.validate("text", HEADS))
        many = {"deal": [{"id": i, "en": f"line number {i}"} for i in range(1, 8)]}
        self.assertEqual(len(news_lens.validate(many, [f"سرخط {i}" for i in range(1, 8)])["deal"]), news_lens.PER_SIDE)
        self.assertEqual(news_lens.PER_SIDE, 5)
        # the prompt as tested (SP-D 87): the first dropped "Axios" in 3 of 3 rounds and a threat's "if" in 2 of 3
        for rule in ("who says it stays", "a condition stays a condition", "never replaced by another",
                     "the meaning, not word for word"):
            self.assertIn(rule, news_lens.SYSTEM)
        # each side defined exactly, as tested on 13 Aban (SP_D_HANDOFF.md section 98)
        for rule in ("Each side, exactly:", "public opposition, an election that",
                     "Neither: commentary with no step either way", "When unsure, leave it out."):
            self.assertIn(rule, news_lens.SYSTEM)
        # gold itself, at most two, none on another side (SP_D_HANDOFF.md section 100)
        self.assertIn("at most 2 headlines about gold itself", news_lens.SYSTEM)
        gold = news_lens.validate({"strike": [{"id": 1, "en": "80 US tankers in Israel"}],
                                   "gold": [{"id": 1, "en": "the strike pick again"}, {"id": 4, "en": "Brent above $118"},
                                            {"id": 2, "en": "Qatari talks go on in Tehran"}, {"id": 3, "en": "Trump: talks"}]}, HEADS)
        self.assertEqual([en for _, en in gold["gold"]], ["Brent above $118", "Qatari talks go on in Tehran"],
                         "a headline on another side is not taken again; two at most")
        self.assertIn("<b>On gold itself:</b>\n· Brent above $118", telegram_lens.build_lens_message(view(news=gold)))
        # the sum-up of the picks (SP_D_HANDOFF.md section 97): from the picks only, no advice, no price
        for rule in ("Only what the headlines say", "no advice, nothing about prices or markets", "Empty when nothing was picked"):
            self.assertIn(rule, news_lens.SYSTEM)
        picks = {"strike": [{"id": 1, "en": "80 US tankers in Israel"}], "deal": [{"id": 3, "en": "Trump: talks are going on"}]}
        read = lambda text: news_lens.validate(dict(picks, read=text), HEADS)["read"]
        self.assertEqual(read("Mixed tonight: 80 tankers in Israel against talks that go on."),
                         "Mixed tonight: 80 tankers in Israel against talks that go on.")
        self.assertIsNone(read("Mixed tonight: 120 aircraft against talks."), "a number the picks do not carry")
        self.assertIsNone(read("Mixed tonight; investors should wait before they buy."), "advice")
        self.assertIsNone(read("Mixed tonight, and gold prices may move."), "a price")
        self.assertIsNone(read("x" * 300), "too long")
        self.assertIsNone(news_lens.validate({"strike": [], "deal": [], "read": "Nothing points either way tonight."},
                                             HEADS)["read"], "nothing picked, nothing summed up")

    def test_05_no_key_a_spent_quota_or_an_unreadable_reply_leaves_the_news_out(self):
        class R:
            def __init__(self, status, payload=None, text=""):
                self.status_code, self._p, self.text, self.headers = status, payload, text, {}

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(self.status_code)

            def json(self):
                return self._p
        calls = []

        def post(status, payload=None, text=""):
            def f(*a, **k):
                calls.append(k.get("json"))
                return R(status, payload, text)
            return f
        self.assertIsNone(news_lens.read(HEADS, key=""))
        self.assertIsNone(news_lens.read([], key="k", post=post(200)))
        self.assertIsNone(news_lens.read(HEADS, key="k", post=post(429, text="Rate limit: tokens per day (TPD)")))
        # Groq's quotas are per model: a model whose day is spent is not asked again; the next model is asked once
        self.assertEqual([c["model"] for c in calls], list(news_lens.MODELS), "each model once, in order")
        calls.clear()
        answers = iter([R(503, text="over capacity"), R(200, {"choices": [{"message": {"content": json.dumps(
            {"strike": [], "deal": [{"id": 3, "en": "Trump: talks go on"}]})}}]})])
        got = news_lens.read(HEADS, key="k", post=lambda *a, **k: (calls.append(k.get("json")), next(answers))[1])
        self.assertEqual((got["models"], got["deal"][0][1]), ([news_lens.MODELS[1]], "Trump: talks go on"),
                         "Qwen over capacity: gpt-oss-120b judges alone (SP_D_HANDOFF.md sections 99, 101)")
        self.assertEqual(calls[0]["reasoning_format"], "hidden")
        self.assertEqual(calls[1]["reasoning_effort"], "low")
        bad = {"choices": [{"message": {"content": "not json"}}]}
        self.assertIsNone(news_lens.read(HEADS, key="k", post=post(200, bad)))
        good = {"choices": [{"message": {"content": json.dumps({"strike": [], "deal": [{"id": 3, "en": "Trump: talks go on"}]})}}]}
        calls.clear()
        both = news_lens.read(HEADS, key="k", post=post(200, good))
        self.assertEqual((both["deal"][0][1], both["models"]), ("Trump: talks go on", list(news_lens.MODELS)))
        self.assertEqual([c["messages"][0]["content"] for c in calls], [news_lens.SYSTEM, news_lens.SYSTEM],
                         "two judges; one line stands alone, so no sum-up is asked for (2027-01-02)")
        self.assertEqual(both["read"], news_lens.LONE["deal"], "the fixed sentence of a lone line")
        for c in calls[:2]:
            self.assertEqual(c["messages"][1]["content"], "\n".join(f"{i}. {h}" for i, h in enumerate(HEADS, start=1)),
                             "the judges are given the headlines and nothing else: never a price")
        two = {"choices": [{"message": {"content": json.dumps({"strike": [], "deal": [{"id": 3, "en": "Trump: talks go on"},
                                                                                      {"id": 1, "en": "Talks resume in Oman"}]})}}]}
        calls.clear()
        news_lens.read(HEADS, key="k", post=post(200, two))
        self.assertEqual([c["messages"][0]["content"] for c in calls], [news_lens.SYSTEM, news_lens.SYSTEM, news_lens.SUM_UP],
                         "two judges, then the sum-up of what stands")
        self.assertEqual(calls[2]["messages"][1]["content"], "- Trump: talks go on\n- Talks resume in Oman", "the sum-up sees what stands only")

    def test_05b_two_judges_a_pick_stands_where_both_agree(self):
        """The owner, 2026-11-04: "1-OK" to two judges (SP_D_HANDOFF.md section 101)."""
        h = HEADS
        qwen = {"strike": [(h[0], "Q0")], "deal": [(h[1], "Q1")], "gold": [(h[2], "Q2"), (h[3], "Q3")]}
        gpt = {"strike": [(h[0], "G0"), (h[1], "G1")], "deal": [], "gold": [(h[3], "G3")]}
        out = news_lens.agree(qwen, gpt)
        self.assertEqual(out["strike"], [(h[0], "G0")], "both said strike: it stands, in gpt-oss's line")
        self.assertEqual(out["deal"], [], "Qwen said deal, gpt-oss strike: left out")
        self.assertEqual(out["gold"], [(h[3], "Q3"), (h[2], "Q2")], "gold both took first, in Qwen's line, then Qwen's")

    def test_06_the_case_summary_is_computed_from_the_seed(self):
        seed = cases.load()
        s, d = cases.summary(seed, "strike"), cases.summary(seed, "deal")
        self.assertEqual((s["n"], s["higher"], d["n"], d["higher"]), (8, 6, 4, 3))
        self.assertTrue(s["lower_with_dollar_down"] and s["usual_direction"] and s["bigger"])
        self.assertEqual(sorted(c["shut_days"] for c in s["shut"]), [14, 15])
        made_up = {"base": {"higher_40_share": 0.5, "typical_abs_move_40": 20.0},
                   "cases": [{"kind": "strike", "date": "2020-01-03", "gold18_40": -30.0, "dollar_40": 5.0,
                              "gold18_5": -2.0, "shut_days": 0}]}
        m = cases.summary(made_up, "strike")
        self.assertEqual((m["higher"], m["bigger"], m["lower_with_dollar_down"]), (0, True, False))
        self.assertIsNone(cases.summary(made_up, "deal"))

    def test_07_now_is_read_against_tgjus_last_close_before_today(self):
        m = lens.market_now(256_500_000.0, 3876.0, 2_740_000.0, candles(), "2026-10-31", tether_live=2_740_000.0)
        self.assertEqual(m["ref_date"], "2026-10-29")
        self.assertAlmostEqual(m["price_pct"], (256.5 / 262.235 - 1) * 100, places=6)
        self.assertAlmostEqual(m["world_pct"], (3876.0 / 4025.06 - 1) * 100, places=6)
        self.assertTrue(m["tether_record"], "the live tick is above every close before today")
        self.assertAlmostEqual(m["tether_pct"], (2_740_000.0 / 2_712_620.0 - 1) * 100, places=6, msg="against the 10-29 close")
        self.assertIsNone(lens.market_now(256_500_000.0, 3876.0, 2_740_000.0, candles(), "2026-10-31")["tether"],
                          "no live tick: no Tether, never the last close as tonight's (2026-12-16)")
        self.assertLess(m["gap_then"], 0)
        self.assertIsNone(lens.market_now(1.0, 1.0, 1.0, {"geram18": []}, "2026-10-31"))

    def test_08_the_odds_shown_and_the_odds_kept(self):
        odds = polymarket.parse(LADDER, date(2026, 10, 31))
        shown, kept = lens.odds_view(odds, {"2026-11-08": 0.745}, date(2026, 10, 31))
        self.assertEqual([(e, w) for e, _, w in shown], [(date(2026, 11, 2), None), (date(2026, 11, 8), 0.745)])
        self.assertEqual(set(kept), {"2026-11-02", "2026-11-08"})
        self.assertEqual(lens.odds_view([], {}, date(2026, 10, 31))[0], [])

    def test_09_the_reads_flags_come_from_the_numbers(self):
        s = cases.summary(cases.load(), "strike")
        m = {"world_pct": -3.7, "usd_pct": 1.1}
        self.assertEqual(lens.read_flags(m, [(date(2026, 11, 8), 0.71, None)], s)["driver"], "world")
        self.assertEqual(lens.read_flags({"world_pct": 0.2, "usd_pct": 2.0}, [], s)["driver"], "dollar")
        self.assertNotIn("driver", lens.read_flags({"world_pct": 1.0, "usd_pct": 0.8}, [], s))
        self.assertTrue(lens.read_flags(m, [(date(2026, 11, 8), 0.71, None)], s)["shut_caution"])
        self.assertFalse(lens.read_flags(m, [(date(2026, 11, 8), 0.95, None)], s)["shut_caution"])
        import inspect
        self.assertNotIn("news", inspect.signature(lens.read_flags).parameters)

    def test_10_the_message_four_blocks_persian_dates_the_last_line_and_its_length(self):
        text = telegram_lens.build_lens_message(view())
        for block in ("<b>NOW</b>", "<b>THE EVENT</b>"):
            self.assertIn(block, text)
        for block in ("<b>WHAT FOLLOWED BEFORE</b>", "<b>READ</b>"):     # the owner, 2026-11-04: out (section 97)
            self.assertNotIn(block, text)
        summed = dict(view()["news"], read="Mixed tonight: tankers in Israel against talks in Tehran.")
        text2 = telegram_lens.build_lens_message(view(news=summed))
        self.assertIn("<b>In short:</b> Mixed tonight: tankers in Israel against talks in Tehran.", text2)
        self.assertIn("<i>The AI model's reading of these headlines only</i>", text2)
        self.assertNotIn("In short", text, "no sum-up, no line")
        self.assertTrue(text.startswith("<b>GOLDPremium: LENS</b> · 9 Aban, 21:05"))
        self.assertTrue(text.endswith(telegram_lens.FOOTER))
        self.assertIn("No US air or missile strike on Iranian soil by 11 Aban: 92 in 100; by 17 Aban: 71 in 100 (was 75)", text)
        self.assertIsNone(re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November"
                                    r"|December|20\d\d-\d\d-\d\d)\b", text))
        long = "x" * 120
        longest = view(news={"strike": [(h, long) for h in HEADS[:3]], "deal": [(h, long) for h in HEADS[:3]]})
        self.assertLess(len(re.sub(r"</?[bi]>", "", telegram_lens.build_lens_message(longest))), 4096)

    def test_11_what_was_not_read_is_said_and_the_rest_still_goes(self):
        text = telegram_lens.build_lens_message(view(market=None, odds=[], news=None, flags={}))
        self.assertIn("tgju's closes could not be read tonight.", text)
        self.assertIn("US strike odds for Iran could not be loaded tonight.", text)     # no state given: unread, not "none"
        self.assertIn("The headlines were not read tonight.", text)
        self.assertIn("No headline of 4 pointed either way.",
                      telegram_lens.build_lens_message(view(news={"strike": [], "deal": []})))
        # a close that was not read is said in words, never "n/a" (SP_D_HANDOFF.md section 96)
        m = dict(view()["market"], world_pct=None, usd_pct=None)
        text = telegram_lens.build_lens_message(view(market=m))
        self.assertIn("World gold $3,876 (the last close not read)", text)
        self.assertNotIn("n/a", text)
        # two cases read "both", three or more "each"
        two = dict(view()["strikes"], lower=view()["strikes"]["lower"][:1] * 2, lower_with_dollar_down=True)
        self.assertIn("Lower in 2, both when the dollar dropped", "\n".join(telegram_lens._cases(dict(view(), strikes=two))))
        three = dict(two, lower=two["lower"][:1] * 3)
        self.assertIn("Lower in 3, each when the dollar dropped", "\n".join(telegram_lens._cases(dict(view(), strikes=three))))

    def test_11b_a_tgju_read_that_times_out_is_asked_once_more(self):
        import requests
        import collector.tgju as tgju
        calls, real = [], tgju.fetch_daily_candles

        def slow_once(instrument, rows=5, **k):
            calls.append(instrument)
            if instrument == "ons" and calls.count("ons") == 1:
                raise requests.exceptions.ReadTimeout("tgju slow")
            return candles().get(instrument, candles()["geram18"])
        try:
            tgju.fetch_daily_candles = slow_once
            v = lens.build_view({}, 3876.0, 2_740_000.0, datetime(2026, 10, 31, 17, 40), fetch_odds=lambda now: [],
                                news=lambda: (None, 0))
        finally:
            tgju.fetch_daily_candles = real
        self.assertEqual(calls.count("ons"), 2, "asked again after the timeout")
        self.assertIsNotNone(v["market"])

    def test_12_once_a_day_from_21_behind_its_switch_never_raising(self):
        import main
        import analysis.lens as al
        import alerts.telegram_lens as tl
        sent, real_view, real_send = [], al.build_view, tl.send_lens
        got = {}

        def fake_view(markets, world, usd, now, previous_odds=None, **more):
            got["usd"] = usd
            return {**view(), "odds_state": {"2026-11-08": 0.71}}
        try:
            al.build_view, tl.send_lens = fake_view, sent.append
            state, on = {}, {"lens": {"send": True}}
            main._lens_run({}, 3876.0, 274_000, datetime(2026, 10, 31, 15, 0), state, on)    # 18:30 Tehran
            self.assertEqual(sent, [])
            main._lens_run({}, 3876.0, 274_000, datetime(2026, 10, 31, 17, 40), state, on)   # 21:10
            self.assertEqual((len(sent), got["usd"]), (1, 2_740_000), "bonbast's Tomans reach the lens as Rials")
            self.assertEqual(state["lens"], {"date": "2026-10-31", "odds": {"2026-11-08": 0.71}})
            main._lens_run({}, 3876.0, 274_000, datetime(2026, 10, 31, 18, 40), state, on)
            self.assertEqual(len(sent), 1, "once per Tehran day")
            main._lens_run({}, 3876.0, 274_000, datetime(2026, 11, 1, 17, 40), {}, {"lens": {"send": False}})
            self.assertEqual(len(sent), 1, "config.lens.send false stops it")

            def boom(*a, **k):
                raise RuntimeError("tgju down")
            al.build_view = boom
            main._lens_run({}, 3876.0, 274_000, datetime(2026, 11, 1, 17, 40), {}, on)        # prints, never raises
        finally:
            al.build_view, tl.send_lens = real_view, real_send

    def test_13_the_lens_needs_no_database_and_production_passes_the_models_key(self):
        import inspect
        for module in (lens, telegram_lens, news_lens, cases, polymarket):
            self.assertNotIn("database", inspect.getsource(module))
        with open(os.path.join(ROOT, ".github", "workflows", "gold-monitor.yml"), encoding="utf-8") as f:
            wf = f.read()
        execute = wf.split("- name: Execute", 1)[1].split("- name:", 1)[0]
        self.assertIn("GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}", execute)
        with open(os.path.join(ROOT, "config", "config.json"), encoding="utf-8") as f:
            self.assertIn("send", json.load(f)["lens"])

    def test_15_the_model_reads_the_whole_first_line_the_selection_stays_the_labellings(self):
        """Persian ends a sentence on its verb and its negation, so the labelling's 140-character cut can turn
        "no sign of progress is seen" into "a sign of progr..." (SP_D_HANDOFF.md section 99)."""
        long = "یلدا حکیم، خبرنگار اسکای نیوز: در حالی که نگرانی‌ها درباره ازسرگیری جنگ میان آمریکا، اسرائیل و ایران رو به افزایش است، نشانه‌ای از پیشرفت دیپلماتیک دیده نمی‌شود"
        self.assertGreater(len(long), 140)
        self.assertEqual(news_lens.headline(long), long[:140], "the selection: the labelling's, unchanged")
        posts = [{"channel": "c", "id": 1, "at": datetime(2026, 11, 4, 9), "text": long + "\nmore"}]
        heads = news_lens.day_headlines(datetime(2026, 11, 4, 10), fetch=lambda channel, since, max_pages: posts)
        self.assertEqual(heads, [long], "the model reads the whole first line, its verb included")
        self.assertTrue(heads[0].endswith("دیده نمی‌شود"))

    def test_14_a_page_of_photos_alone_is_not_the_channels_end(self):
        import collector.news.telegram_channels as channels

        def post(i, hour, text=True):
            body = f'<div class="tgme_widget_message_text">headline {i}<br>more</div>' if text else ""
            return (f'<div class="tgme_widget_message" data-post="chan/{i}">{body}<a class="tgme_widget_message_date">'
                    f'<time datetime="2026-10-31T{hour:02d}:00:00+00:00"></time></a></div>')

        pages = {None: [post(30, 20), post(31, 21)],                         # the newest page
                 30: [post(20, 15, False), post(21, 16, False)],             # photos alone (khabarfouri, 1401)
                 20: [post(10, 9), post(11, 10)]}                            # older posts with text

        class R:
            def __init__(self, html):
                self.text = html

            def raise_for_status(self):
                pass

        real = channels.requests.get
        channels.requests.get = lambda url, params=None, **kw: R("".join(pages[(params or {}).get("before")]))
        try:
            got = channels.fetch_since("chan", datetime(2026, 10, 31, 8), max_pages=10)
        finally:
            channels.requests.get = real
        self.assertEqual([p["id"] for p in got], [10, 11, 30, 31])          # past the photos, none of them kept
        self.assertEqual(got[0]["text"], "headline 10\nmore")
        everything = channels.page_messages("".join(pages[30]), "chan")
        self.assertEqual([(p["id"], p["text"]) for p in everything], [(20, ""), (21, "")])
        self.assertEqual(channels.parse_page("".join(pages[30]), "chan"), [])


if __name__ == "__main__":
    suite = unittest.TestLoader().loadTestsFromTestCase(LensKPI)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    total = result.testsRun
    passed = total - len(result.failures) - len(result.errors)
    print()
    print("=" * 55)
    print(f"LENS KPI RESULT: {passed}/{total} PASS")
    print("=" * 55)
    sys.exit(0 if result.wasSuccessful() else 1)
