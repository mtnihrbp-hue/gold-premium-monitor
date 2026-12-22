"""One fixed night of the shadow's baseline, for tests/test_shadow_sources.py: six headlines, a fake HTTP layer answering each
judge the same way every time (Muse's free variant gone, 404, as since 2026-12-16), and what research/llm_shadow.judge
records for them. tests/fixtures/shadow_baseline.json was written from this scenario by the code before the extended record
existed (SP_D_HANDOFF.md 130.13): the baseline must come out the same, byte for byte."""

import hashlib
import json
import threading

HEADS = ["ترامپ: حمله به ایران روی میز است", "عراقچی: مذاکرات با آمریکا ادامه دارد", "قیمت طلا امروز افزایش یافت",
         "نفتکش‌ها در تنگه هرمز هدف قرار گرفتند", "آتش‌بس در لبنان تمدید شد", "سکه امامی ۳۰ میلیون تومان شد"]


class Answer:
    def __init__(self, status=200, content="", text=None):
        self.status_code, self.headers = status, {}
        self.body = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        self.text = text if text is not None else json.dumps(self.body)

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(f"{self.status_code}")


def _picks(model):
    strike = [{"id": 1, "en": "Trump says a strike on Iran is on the table"}]
    deal = [{"id": 2, "en": "Araghchi says talks with America go on"}]
    if model == "openai/gpt-oss-120b":
        deal.append({"id": 5, "en": "The ceasefire in Lebanon was extended"})
    gold = [{"id": 3, "en": "Gold rose today"}] if model.startswith("qwen") else []
    return {"strike": strike, "deal": deal, "gold": gold, "read": ""}


class Http:
    """Answers every call the same way; keeps (model, sha256 of the system prompt, the user content) of each."""

    def __init__(self):
        self.requests, self.lock = [], threading.Lock()

    def __call__(self, url, **kwargs):
        body = kwargs["json"]
        model, system, user = body["model"], body["messages"][0]["content"], body["messages"][1]["content"]
        with self.lock:
            self.requests.append([model, hashlib.sha256(system.encode("utf-8")).hexdigest(), user, url,
                                  body.get("max_tokens") or body.get("max_completion_tokens"), kwargs.get("timeout") is not None])
        if model.startswith("meta/muse"):
            return Answer(404, text='{"error": {"message": "unavailable for free"}}')
        if system.startswith("You read a few English news lines"):
            return Answer(200, json.dumps({"read": "The lines point toward talks and toward a strike together."}))
        return Answer(200, json.dumps(_picks(model), ensure_ascii=False))


def snapshot(shadow, heads=None, **kwargs):
    """What judge() records for the night, without the seconds, and the requests it made, in a stable order."""
    http = Http()
    judges, pairs = shadow.judge(heads or HEADS, "g-key", "o-key", post=http, sleep=lambda s: None, **kwargs)
    for judge in judges.values():
        judge["seconds"] = None
    for pair in pairs.values():
        if pair and pair.get("sum_up"):
            pair["sum_up"]["seconds"] = None
    return json.loads(json.dumps({"judges": judges, "pairs": pairs, "requests": sorted(http.requests)}, ensure_ascii=False,
                                 sort_keys=True))
