"""The shadow's extended record (research/shadow_sources.py, research/llm_shadow.py; SP_D_HANDOFF.md 130.13, the owner,
2026-12-22): Al Jazeera's Arabic channel and Axios's feed added to a second, wider run of the same judges, production's
listing, prompt and vote unchanged. The HTTP layer and the sources faked; no network, no database.

    python tests/test_shadow_sources.py
"""

import hashlib
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "research"))
sys.path.insert(0, HERE)
import llm_shadow as shadow                       # noqa: E402
import shadow_baseline_scenario as scenario        # noqa: E402
import shadow_sources as sources                   # noqa: E402
from intelligence import news_lens               # noqa: E402

NOW = datetime(2026, 12, 22, 18, 50)
with open(os.path.join(HERE, "fixtures", "axios_feed.xml"), encoding="utf-8") as _f:
    FEED = _f.read()


def rss(*items):
    """A feed of (title, description, category, author, hours old)."""
    body = ""
    for title, description, category, author, age in items:
        when = (NOW - timedelta(hours=age)).strftime("%a, %d %b %Y %H:%M:%S +0000")
        body += (f"<item><title>{escape(title)}</title><description>{escape(description)}</description>"
                 f"<dc:creator>{escape(author)}</dc:creator><category>{category}</category><pubDate>{when}</pubDate></item>")
    return ('<?xml version="1.0" encoding="utf-8"?><rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<channel><title>Axios</title>{body}</channel></rss>")


class TheAxiosFilter(unittest.TestCase):
    def test_the_saved_feed_keeps_the_region_of_the_last_24_hours(self):
        items = sources.axios_items(FEED, NOW)
        self.assertEqual(len(items), 13, "the 40 saved items, the 24 hours before the fixture's time, the one dated three days back out")
        kept, info = sources.axios(NOW, set(), get=lambda: FEED)
        self.assertEqual(info, {"fetched": 13, "relevant": 3, "used": 3})
        self.assertEqual([s for _, s in kept], ["axios"] * 3)
        titles = [t for t, _ in kept]
        self.assertTrue(any(t.startswith("Netanyahu claims he ordered Iran strike") for t in titles))
        self.assertTrue(any(t.startswith("Trump to size up Eisenkot") for t in titles), "Barak Ravid's item")
        by_time = {i["title"]: i["at"] for i in items}
        self.assertEqual([by_time[t] for t in titles], sorted((by_time[t] for t in titles), reverse=True), "newest first")
        self.assertNotIn("Red Cross blindsided by Trump's plan to buy its headquarters", titles)

    def test_title_description_category_and_author_each_count(self):
        feed = rss(("Nothing here", "Plain words about markets", "top", "A Writer", 1),
                   ("A title about Hormuz traffic", "words", "top", "A Writer", 2),
                   ("Quiet title", "<p>The Houthi leadership met on Sunday</p>", "top", "A Writer", 3),
                   ("Another quiet title", "words", "Middle East", "A Writer", 4),
                   ("A quiet title by Ravid", "words", "top", "Barak Ravid", 5),
                   ("Old and about Iran", "words", "top", "A Writer", 30))
        kept, info = sources.axios(NOW, set(), get=lambda: feed)
        self.assertEqual([t for t, _ in kept], ["A title about Hormuz traffic", "Quiet title", "Another quiet title",
                                                 "A quiet title by Ravid"])
        self.assertEqual(info, {"fetched": 5, "relevant": 4, "used": 4})

    def test_every_word_of_the_owners_list_matches(self):
        for word in ("Iran", "Israel", "Hormuz", "Gulf", "Saudi", "Yemen", "Houthi", "Hezbollah", "Lebanon", "Syria", "Iraq",
                     "Middle East", "Iranian", "Israeli", "Saudis"):
            self.assertTrue(sources.TOPIC.search(f"news from {word} today"), word)
        self.assertFalse(sources.TOPIC.search("Ukraine, Russia and a markets rally"))

    def test_at_most_15_a_source_and_none_already_in_the_listing(self):
        feed = rss(*[(f"Iran item number {chr(65 + i)}{chr(97 + i)}", "words", "top", "A Writer", 1 + i * 0.5) for i in range(20)])
        seen = {sources._key("Iran item number AaXX")}
        kept, info = sources.axios(NOW, seen, get=lambda: feed)
        self.assertEqual(len(kept), 15)
        self.assertEqual(info, {"fetched": 20, "relevant": 20, "used": 15})
        kept, _ = sources.axios(NOW, {sources._key("Iran item number AaXX")}, get=lambda: rss(("Iran item number AaXX", "w", "top", "A", 1)))
        self.assertEqual(kept, [], "a headline production already lists is not added again")

    def test_a_feed_that_fails_is_missing_not_raised(self):
        def refused():
            raise RuntimeError("HTTPError")
        self.assertEqual(sources.axios(NOW, set(), get=refused), ([], {"missing": "RuntimeError"}))
        self.assertEqual(sources.axios(NOW, set(), get=lambda: "not xml")[1], {"missing": "ParseError"})


AJ_RELEVANT = "عاجل | بحرية الجيش الإيراني: اندلاع حريق في ناقلة نفط شرقي مضيق هرمز رقم {}"
AJ_OFF_TOPIC = "عاجل | نتيجة مباراة في الدوري الإسباني لكرة القدم مساء اليوم {}"


def aj_posts(relevant, off=0):
    posts = [{"at": datetime(2026, 12, 22, 12, 0) + timedelta(minutes=i), "text": AJ_RELEVANT.format(chr(97 + i) * 3)} for i in range(relevant)]
    posts += [{"at": datetime(2026, 12, 22, 14, 0) + timedelta(minutes=i), "text": AJ_OFF_TOPIC.format(i)} for i in range(off)]
    return posts


with open(os.path.join(HERE, "fixtures", "ajanews_posts.json"), encoding="utf-8") as _f:
    REAL_POSTS = [{"at": datetime.fromisoformat(p["at"]), "text": p["text"]} for p in json.load(_f)]
AJ_NOW = datetime(2026, 12, 22, 20, 0)


class TheAlJazeeraRead(unittest.TestCase):
    """The master's rule (2026-12-22): the first non-empty line, links, hashtag signs and emoji stripped, the next line when
    that is only "عاجل"; kept at 20-200 characters; the 15 newest of 24 hours; no relevance pattern. REAL_POSTS are posts
    of the channel as read on 2026-12-22 (tests/fixtures/ajanews_posts.json)."""

    def test_real_posts_keep_their_words_and_lose_the_hashtag_sign(self):
        tagged = [p for p in REAL_POSTS if "#" in p["text"]]
        self.assertTrue(tagged)
        for post in REAL_POSTS:
            head = sources.aj_headline(post["text"])
            self.assertEqual(head, " ".join(post["text"].replace("#", "").split()), "one line, nothing but the sign to strip")
            self.assertTrue(20 <= len(head) <= 200)
        self.assertEqual(sources.aj_headline("عاجل | ماكرون: ندعم استقلال وسيادة #لبنان الذي يعتبر أساسيا في استقرار المنطقة"),
                         "عاجل | ماكرون: ندعم استقلال وسيادة لبنان الذي يعتبر أساسيا في استقرار المنطقة")

    def test_the_first_line_only_and_the_next_when_it_is_a_bare_breaking(self):
        real = REAL_POSTS[0]["text"].replace("#", "")
        for first in ("عاجل", "#عاجل", "🔴 عاجل", "عاجل |", " ", "\u200f#عاجل :"):
            self.assertEqual(sources.aj_headline(f"{first}\n{REAL_POSTS[0]['text']}"), real, repr(first))
        self.assertEqual(sources.aj_headline(f"\n\n{REAL_POSTS[1]['text']}\nsecond line is not read"),
                         REAL_POSTS[1]["text"].replace("#", ""), "the first non-empty line")
        self.assertIsNone(sources.aj_headline("عاجل"), "a bare breaking and nothing after it")
        self.assertIsNone(sources.aj_headline("#عاجل\n#عاجل"))
        self.assertIsNone(sources.aj_headline(""))
        self.assertIsNone(sources.aj_headline(None))

    def test_links_and_emoji_are_stripped(self):
        head = sources.aj_headline("🔴 عاجل | الجزيرة: قوات الاحتلال تعتقل عددا من الفلسطينيين في نابلس 🚨 https://t.me/ajanews/1234 t.me/x")
        self.assertEqual(head, "عاجل | الجزيرة: قوات الاحتلال تعتقل عددا من الفلسطينيين في نابلس")
        self.assertIsNone(sources.aj_headline("https://www.aljazeera.net/news/2026/12/22/example"), "a link alone is nothing")

    def test_twenty_to_two_hundred_characters(self):
        self.assertIsNone(sources.aj_headline("عاجل | قصف في غزة"), "shorter than 20")
        twenty = "ماكرون يزور بيروت اليوم"  # 23 characters
        self.assertEqual(sources.aj_headline("x" * 19), None)
        self.assertEqual(sources.aj_headline("x" * 20), "x" * 20)
        self.assertEqual(sources.aj_headline("x" * 200), "x" * 200)
        self.assertIsNone(sources.aj_headline("x" * 201), "longer than 200 is dropped, not cut")
        self.assertEqual(sources.aj_headline(twenty), twenty)
        self.assertIsNone(sources.aj_headline("x" * 10 + "\n" + "y" * 40), "the first line decides, the second is not borrowed")

    def test_no_relevance_pattern_the_judges_decide(self):
        sport = "عاجل | نتيجة مباراة في الدوري الإسباني لكرة القدم مساء اليوم بين فريقين"
        self.assertIsNone(news_lens.headline(sport), "production's Persian rule would drop it")
        self.assertEqual(sources.aj_headline(sport), sport)

    def test_the_15_newest_of_the_last_24_hours(self):
        asked = []

        def fetch(channel, since, max_pages=15):
            asked.append((channel, since, max_pages))
            old = {"at": AJ_NOW - timedelta(hours=30), "text": "عاجل | منشور قديم عمره ثلاثون ساعة بالتمام"}
            return [p for p in REAL_POSTS + [old] if p["at"] >= since]
        self.assertGreater(len(REAL_POSTS), 12)
        extra = [{"at": AJ_NOW - timedelta(hours=2, minutes=i), "text": f"عاجل | منشور إضافي رقم {i} من أخبار اليوم في المنطقة"} for i in range(10)]
        posts = REAL_POSTS + extra
        kept, info = sources.al_jazeera(AJ_NOW, set(), fetch=lambda c, s, max_pages=15: [p for p in posts if p["at"] >= s])
        self.assertEqual(len(kept), 15)
        self.assertEqual(info, {"fetched": len(posts), "kept": len(posts), "used": 15})
        self.assertEqual([s for _, s in kept], ["ajanews"] * 15)
        newest = sorted(posts, key=lambda p: p["at"], reverse=True)[:15]
        self.assertEqual([t for t, _ in kept], [sources.aj_headline(p["text"]) for p in newest], "newest first")
        kept, info = sources.al_jazeera(AJ_NOW, set(), fetch=fetch)
        self.assertEqual(asked, [("ajanews", AJ_NOW - timedelta(hours=24), 15)])
        self.assertEqual(info["fetched"], len(REAL_POSTS), "the post 30 hours old is not asked for")

    def test_one_already_in_the_listing_is_not_added_again(self):
        seen = {sources._key(sources.aj_headline(REAL_POSTS[0]["text"]))}
        kept, info = sources.al_jazeera(AJ_NOW, seen, fetch=lambda c, s, max_pages=15: REAL_POSTS[:3])
        self.assertEqual([t for t, _ in kept], [sources.aj_headline(p["text"]) for p in REAL_POSTS[1:3]])
        self.assertEqual(info, {"fetched": 3, "kept": 3, "used": 2})

    def test_a_channel_that_fails_is_missing_not_raised(self):
        def refused(channel, since, max_pages=15):
            raise ConnectionError("down")
        self.assertEqual(sources.al_jazeera(NOW, set(), fetch=refused), ([], {"missing": "ConnectionError"}))

    def test_production_headline_is_untouched(self):
        self.assertIsNone(news_lens.headline(REAL_POSTS[0]["text"]), "an Arabic post still fails production's Persian rule")


class TheListing(unittest.TestCase):
    def test_baseline_first_in_its_order_then_each_source_tagged(self):
        heads = ["one", "two", "three"]
        listing, tags = sources.merge(heads, [("a1", "ajanews"), ("a2", "ajanews")], [("x1", "axios")])
        self.assertEqual(listing, ["one", "two", "three", "a1", "a2", "x1"])
        self.assertEqual(tags, ["baseline"] * 3 + ["ajanews"] * 2 + ["axios"])
        self.assertEqual(sources.merge(heads), (heads, ["baseline"] * 3))

    def test_the_most_a_night_lists_is_the_baseline_plus_30(self):
        heads = [f"headline {i}" for i in range(news_lens.MAX_HEADLINES)]
        aj, _ = sources.al_jazeera(NOW, set(), fetch=lambda *a, **k: aj_posts(40))
        ax, _ = sources.axios(NOW, set(), get=lambda: rss(*[(f"Iran story {chr(65 + i % 26)}{i}", "w", "top", "A", 1 + i * 0.1) for i in range(40)]))
        listing, tags = sources.merge(heads, aj, ax)
        self.assertEqual((len(listing), tags.count("ajanews"), tags.count("axios")), (100, 15, 15))


# -- a night through run(): the fake models read the listing and pick what is marked ------------------------------

BASE = ["ترامپ: حمله به ایران روی میز است STRIKE", "عراقچی: مذاکرات با آمریکا ادامه دارد DEAL", "قیمت طلا امروز افزایش یافت"]
AJ_STRIKE = "عاجل | الجيش الإيراني: حريق في ناقلة نفط شرقي مضيق هرمز STRIKE"
AXIOS_DEAL = "Iran and the US agree to resume talks DEAL"


class Fake:
    """Every model picks each listed headline marked STRIKE as a strike and DEAL as a deal, as `en` a line without digits. In
    the extended run (its prompt names "regional") nobody picks a deal: a baseline pick the wider run no longer keeps."""

    def __init__(self, extended_picks_deals=False, gone=()):
        self.calls, self.extended_picks_deals, self.gone = [], extended_picks_deals, gone

    def __call__(self, url, **kwargs):
        body = kwargs["json"]
        if "messages" not in body:                                   # the decider's Decisions endpoint
            about, heads = body["state"]["about"], list(body["state"]["headlines"].values())
            self.calls.append({"model": body["model"], "system": about, "user": "\n".join(f"{i}. {h}" for i, h in enumerate(heads, 1)),
                               "timeout": kwargs.get("timeout")})
            if body["model"] in self.gone:
                return scenario.Answer(404, text='{"error": "unavailable for free"}')
            wider = "regional" in about
            answers = {k: {"type": "choice", "choice": "neither", "probabilities": {"strike": 0.1, "deal": 0.1, "neither": 0.8}}
                       for k in body["questions"]}
            for i, h in enumerate(heads, 1):
                label = "strike" if h.endswith("STRIKE") else "deal" if h.endswith("DEAL") and (not wider or self.extended_picks_deals) else None
                if label:
                    answers[f"h{i}"] = {"type": "choice", "choice": label, "probabilities": {"strike": 0.1, "deal": 0.1, "neither": 0.1, label: 0.8}}
            return scenario.Answer(200, body={"answers": answers})
        model, system, user = body["model"], body["messages"][0]["content"], body["messages"][1]["content"]
        self.calls.append({"model": model, "system": system, "user": user, "timeout": kwargs.get("timeout")})
        if model in self.gone:
            return scenario.Answer(404, text='{"error": "unavailable for free"}')
        if system.startswith("You read a few English news lines"):
            return scenario.Answer(200, json.dumps({"read": "The lines point toward talks and toward a strike together."}))
        wider = "regional" in system
        listing = [line.split(". ", 1) for line in user.split("\n")]
        pick = lambda mark: [{"id": int(n), "en": f"A line about the news {'item' if mark == 'STRIKE' else 'story'}"}
                             for n, text in listing if text.endswith(mark)]
        deal = [] if wider and not self.extended_picks_deals else pick("DEAL")
        return scenario.Answer(200, json.dumps({"strike": pick("STRIKE"), "deal": deal, "gold": [], "read": ""}, ensure_ascii=False))


def fetch_for(aj=None):
    def fetch(channel, since, max_pages=15):
        if channel == news_lens.CHANNELS[0]:
            return [{"at": datetime(2026, 12, 22, 15, 3 - i), "text": text} for i, text in enumerate(BASE)]
        if channel == "ajanews":
            if isinstance(aj, Exception):
                raise aj
            return [{"at": datetime(2026, 12, 22, 16, 0), "text": AJ_STRIKE}] if aj is None else aj
        return []
    return fetch


AXIOS_FEED = rss((AXIOS_DEAL, "words", "top", "Barak Ravid", 2), ("Markets rally on earnings", "words", "top", "A Writer", 3))


class TheNight(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.collected = []
        self.real_collect = news_lens.collect

        def spy(*args, **kwargs):
            self.collected.append({"heads": list(args[0]), "deadline": args[5] if len(args) > 5 else kwargs.get("deadline"),
                                   "system": args[6] if len(args) > 6 else kwargs.get("system")})
            return self.real_collect(*args, **kwargs)
        news_lens.collect = spy
        os.environ["GROQ_API_KEY"], os.environ["OPENROUTER_API_KEY"] = "g", "o"

    def tearDown(self):
        news_lens.collect = self.real_collect
        self.dir.cleanup()

    def night(self, fake=None, aj=None, axios=AXIOS_FEED):
        fake = fake or Fake()
        code = shadow.run(self.dir.name, "workflow_dispatch", now=NOW, post=fake, fetch=fetch_for(aj),
                          sleep=lambda s: None, axios_get=(lambda: axios) if not isinstance(axios, Exception) else (_raise(axios)))
        self.assertEqual(code, 0)
        with open(os.path.join(self.dir.name, shadow.MANUAL), encoding="utf-8") as f:
            return json.loads([l for l in f.read().splitlines() if l.strip()][-1]), fake

    def test_the_variant_prompt_reaches_only_the_extended_run(self):
        line, fake = self.night()
        base, wider = news_lens.SYSTEM, shadow.EXTENDED_SYSTEM
        self.assertEqual(wider, base.replace("Iranian news channels (Persian)", "Iranian and regional news channels (Persian, Arabic or English)"))
        self.assertEqual(wider.replace(shadow.EXTENDED_PHRASE, shadow.CHANNELS_PHRASE), base,
                         "one phrase differs, the translation rules are production's own")
        self.assertEqual([c["system"] for c in self.collected], [base, wider], "collect: production's prompt, then the variant")
        judging = [c for c in fake.calls if not c["system"].startswith("You read a few English news lines") and c["model"] != shadow.DECIDER]
        baseline_calls = [c for c in judging if c["system"] == base]
        wider_calls = [c for c in judging if c["system"] == wider]
        self.assertEqual(len(baseline_calls) + len(wider_calls), len(judging), "no other prompt was sent")
        self.assertTrue(all(len(c["user"].splitlines()) == 3 for c in baseline_calls), "the baseline listing is production's")
        self.assertTrue(all(len(c["user"].splitlines()) == 5 for c in wider_calls), "the extended listing has the new sources")
        self.assertEqual(sorted({c["model"] for c in wider_calls}), sorted({c["model"] for c in baseline_calls}))

    def test_the_free_models_wait_240_seconds_in_the_baseline_and_300_in_the_extended_run(self):
        self.night()
        self.assertEqual([c["deadline"] for c in self.collected], [240, 300])
        self.assertEqual(news_lens.FREE_DEADLINE, 240)
        self.assertEqual(shadow.EXTENDED_DEADLINE, 300)

    def test_the_judges_see_a_plain_numbered_listing_and_the_record_tags_the_sources(self):
        line, fake = self.night()
        ext = line["extended"]
        wider = [c for c in fake.calls if c["system"] == shadow.EXTENDED_SYSTEM][0]
        self.assertEqual(wider["user"], "\n".join(f"{i}. {h['text']}" for i, h in enumerate(ext["headlines"], start=1)))
        self.assertNotIn("ajanews", wider["user"])
        self.assertEqual([h["source"] for h in ext["headlines"]], ["baseline"] * 3 + ["ajanews", "axios"])
        self.assertEqual(ext["headlines"][3]["text"], AJ_STRIKE)
        self.assertEqual(ext["sources"], {"baseline": 3, "ajanews": {"fetched": 1, "kept": 1, "used": 1},
                                          "axios": {"fetched": 2, "relevant": 1, "used": 1}})
        self.assertEqual(ext["missing"], [])
        self.assertEqual(line["headlines"], BASE, "the baseline record keeps production's listing alone")

    def test_which_kept_picks_came_from_the_new_sources_and_which_baseline_picks_were_dropped(self):
        line, _ = self.night()
        ext = line["extended"]
        for name in ("groq", "free", "vote"):
            new = ext["new_source_picks"].get(name)
            if name != "free":
                self.assertEqual(new, [{"side": "strike", "source": "ajanews", "headline": AJ_STRIKE}], name)
            self.assertEqual(ext["baseline_dropped"][name], [{"side": "deal", "headline": BASE[1]}], name)
        self.assertEqual([p[0] for p in line["pairs"]["vote"]["strike"]], [BASE[0]], "the baseline's own pick is as it was")
        self.assertEqual([p[0] for p in line["pairs"]["vote"]["deal"]], [BASE[1]])
        self.assertEqual([p[0] for p in ext["pairs"]["vote"]["strike"]], [BASE[0], AJ_STRIKE])

    def test_a_deal_from_a_new_source_is_a_new_source_pick(self):
        line, _ = self.night(Fake(extended_picks_deals=True))
        new = line["extended"]["new_source_picks"]["vote"]
        self.assertIn({"side": "deal", "source": "axios", "headline": AXIOS_DEAL}, new)
        self.assertEqual(line["extended"]["baseline_dropped"]["vote"], [])

    def test_a_source_that_fails_is_skipped_and_named(self):
        line, _ = self.night(aj=ConnectionError("down"))
        ext = line["extended"]
        self.assertEqual(ext["missing"], ["ajanews"])
        self.assertEqual(ext["sources"]["ajanews"], {"missing": "ConnectionError"})
        self.assertEqual([h["source"] for h in ext["headlines"]], ["baseline"] * 3 + ["axios"])
        line, _ = self.night(axios=RuntimeError("refused"))
        self.assertEqual(line["extended"]["missing"], ["axios"])

    def test_with_both_sources_missing_there_is_no_second_run(self):
        line, fake = self.night(aj=ConnectionError("down"), axios=RuntimeError("refused"))
        ext = line["extended"]
        self.assertEqual(ext["missing"], ["ajanews", "axios"])
        self.assertEqual(ext["skipped"], "no headline from the new sources")
        self.assertNotIn("judges", ext)
        self.assertEqual(len(self.collected), 1)

    def test_a_judge_that_is_gone_costs_only_its_absence(self):
        """Muse's free variant went (404) on 2026-12-16; the same holds for any of the five."""
        for gone, name in ((shadow.DECIDER, "decider"), (shadow.NEMOTRON, "nemotron")):
            self.dir.cleanup()
            self.dir = tempfile.TemporaryDirectory()
            line, _ = self.night(Fake(gone=(gone,)))
            for judges in (line["judges"], line["extended"]["judges"]):
                self.assertFalse(judges[name]["answered"], name)
                self.assertIn("HTTP 404", judges[name]["error"])
                others = [n for n in ("qwen", "gptoss", "nemotron", "decider") if n != name]
                self.assertTrue(all(judges[n]["answered"] for n in others), name)
            vote = line["extended"]["pairs"]["vote"]
            self.assertNotIn(gone, vote["models"])
            self.assertEqual(vote["rule"], "vote", "three of the four are enough")

    def test_the_decider_is_asked_in_both_runs_with_the_wording_of_each_prompt(self):
        line, fake = self.night()
        calls = [c for c in fake.calls if c["model"] == shadow.DECIDER]
        self.assertEqual([c["system"] for c in calls], [news_lens.DECIDER_ABOUT, shadow.EXTENDED_ABOUT])
        self.assertEqual(shadow.EXTENDED_ABOUT, news_lens.DECIDER_ABOUT.replace(shadow.CHANNELS_PHRASE, shadow.EXTENDED_PHRASE))
        self.assertEqual([len(c["user"].splitlines()) for c in calls], [3, 5], "the same listing as the others' in each run")
        for judges in (line["judges"], line["extended"]["judges"]):
            self.assertTrue(judges["decider"]["answered"])
            self.assertIsNone(judges["decider"]["finish_reason"])
        self.assertEqual(line["extended"]["judges"]["decider"]["picks"]["strike"][-1], [AJ_STRIKE, ""],
                         "it labels the new sources' headlines too, and writes no line")

    def test_the_extended_run_has_the_same_four_judges_and_the_deadline_of_300(self):
        line, fake = self.night()
        for judges in (line["judges"], line["extended"]["judges"]):
            self.assertEqual(list(judges), ["qwen", "gptoss", "nemotron", "decider"])
        self.assertEqual([c["deadline"] for c in self.collected], [240, 300])
        self.assertFalse([c for c in fake.calls if "glm" in c["model"] or "ultra" in c["model"]])


def _raise(error):
    def get():
        raise error
    return get


class TheBaselineIsUnchanged(unittest.TestCase):
    """tests/fixtures/shadow_baseline.json was written by the shadow before the extended record: the same night, the same
    fake answers, must come out the same, request for request and byte for byte."""

    def test_the_baseline_record_and_its_requests_equal_the_fixture_in_both_modes(self):
        """Peace: shadow_baseline.json, unchanged by the war switch (2027-01-02). War: shadow_baseline_war.json, which differs by the
        prompts' sha256 (the SYSTEM and SUM_UP of wartime), the sum-up request's order that follows from them, and `"war": true`
        beside the prompt version of the night's record and of the vote's. The module is reloaded under each mode and then as it was."""
        import importlib
        from unittest import mock
        import war
        try:
            for on, name in ((False, "shadow_baseline.json"), (True, "shadow_baseline_war.json")):
                with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
                    expected = f.read()
                with mock.patch.object(war, "on", lambda on=on: on):
                    importlib.reload(news_lens)
                    got = json.dumps(scenario.snapshot(shadow), ensure_ascii=False, sort_keys=True, indent=1)
                self.assertEqual(got, expected.rstrip("\n"), name)
                self.assertEqual('"war": true' in got, on, "only a night made with the switch on says so")
        finally:
            importlib.reload(news_lens)

    def test_production_reads_its_own_prompt_and_its_own_listing(self):
        import war
        with open(os.path.join(HERE, "fixtures", "shadow_baseline_war.json" if war.on() else "shadow_baseline.json"), encoding="utf-8") as f:
            expected = json.load(f)
        system_sha = hashlib.sha256(news_lens.SYSTEM.encode("utf-8")).hexdigest()
        judging = [r for r in expected["requests"] if not r[2].startswith("- ") and r[0] != news_lens.DECIDER]
        self.assertTrue(judging)
        self.assertEqual({r[1] for r in judging}, {system_sha}, "every baseline judge got production's SYSTEM")
        about_sha = hashlib.sha256(news_lens.DECIDER_ABOUT.encode("utf-8")).hexdigest()
        self.assertEqual([r[1] for r in expected["requests"] if r[0] == news_lens.DECIDER], [about_sha],
                         "the decider got production's wording once, on its own endpoint")
        self.assertEqual({r[2] for r in judging}, {"\n".join(f"{i}. {h}" for i, h in enumerate(scenario.HEADS, start=1))})
        self.assertEqual(news_lens.CHANNELS, ("khabarfouri", "betasahm1", "bourse24ir", "bidarbourse"), "production's channels")
        self.assertEqual(news_lens.MAX_HEADLINES, 70)

    def test_production_read_without_a_system_is_unchanged(self):
        """news_lens.collect's new `system` is None by default: production's own call sends SYSTEM."""
        seen = []

        def post(url, **kwargs):
            seen.append(kwargs["json"]["messages"][0]["content"])
            return scenario.Answer(200, json.dumps({"strike": [], "deal": [], "gold": [], "read": ""}))
        news_lens.collect(scenario.HEADS, "g", "o", post, lambda s: None)
        self.assertEqual(set(seen), {news_lens.SYSTEM})
        self.assertEqual(re.findall(r"Iranian news channels \(Persian\)", news_lens.SYSTEM), ["Iranian news channels (Persian)"])


if __name__ == "__main__":
    unittest.main()
