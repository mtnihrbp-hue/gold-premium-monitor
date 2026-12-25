"""One fixed night of the shadow's baseline, for tests/test_shadow_sources.py: six headlines, a fake HTTP layer answering each
judge the same way every time, and what research/llm_shadow.judge records for them. tests/fixtures/shadow_baseline.json is
the shadow's baseline, which must come out the same, byte for byte, with or without the extended record (written from the
code before the extended record existed, SP_D_HANDOFF.md 130.13; written again on 2026-12-22 for the swap of Muse's free
variant for Nemotron 3 Ultra and for the fifth judge, GLM, and on 2026-12-25 for the decider in Ultra's seat).

The picks are made so that GLM would change the vote were it counted: the fourth headline is a strike for Qwen and gpt-oss
alone (two of the four: not kept) and the fifth a deal for gpt-oss and the decider alone; GLM puts both on the same side too."""

import hashlib
import json
import threading

HEADS = ["ترامپ: حمله به ایران روی میز است", "عراقچی: مذاکرات با آمریکا ادامه دارد", "قیمت طلا امروز افزایش یافت",
         "نفتکش‌ها در تنگه هرمز هدف قرار گرفتند", "آتش‌بس در لبنان تمدید شد", "سکه امامی ۳۰ میلیون تومان شد"]


class Answer:
    def __init__(self, status=200, content="", text=None, body=None):
        self.status_code, self.headers = status, {}
        self.body = body if body is not None else {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        self.text = text if text is not None else json.dumps(self.body)

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(f"{self.status_code}")


def _picks(model):
    strike = [{"id": 1, "en": "Trump says a strike on Iran is on the table"}]
    deal = [{"id": 2, "en": "Araghchi says talks with America go on"}]
    if model in ("qwen/qwen3.8-27b", "openai/gpt-oss-120b", "z-ai/glm-5.3:free"):
        strike.append({"id": 4, "en": "Tankers were hit in the Strait of Hormuz"})
    if model in ("openai/gpt-oss-120b", "perplexity/pplx-decider-v1.3:free", "z-ai/glm-5.3:free"):
        deal.append({"id": 5, "en": "The ceasefire in Lebanon was extended"})
    gold = [{"id": 3, "en": "Gold rose today"}] if model.startswith("qwen") else []
    return {"strike": strike, "deal": deal, "gold": gold, "read": ""}


class Http:
    """Answers every call the same way; keeps (model, sha256 of the system prompt, the user content) of each."""

    def __init__(self):
        self.requests, self.lock = [], threading.Lock()

    def __call__(self, url, **kwargs):
        body = kwargs["json"]
        if "messages" not in body:                           # the decider: the Decisions endpoint
            return self.decide(url, body, kwargs)
        model, system, user = body["model"], body["messages"][0]["content"], body["messages"][1]["content"]
        with self.lock:
            self.requests.append([model, hashlib.sha256(system.encode("utf-8")).hexdigest(), user, url,
                                  body.get("max_tokens") or body.get("max_completion_tokens"), kwargs.get("timeout") is not None])
        if system.startswith("You read a few English news lines"):
            return Answer(200, json.dumps({"read": "The lines point toward talks and toward a strike together."}))
        return Answer(200, json.dumps(_picks(model), ensure_ascii=False))

    def decide(self, url, body, kwargs):
        about = body["state"]["about"]
        user = "\n".join(f"{k[1:]}. {h}" for k, h in body["state"]["headlines"].items())
        with self.lock:
            self.requests.append([body["model"], hashlib.sha256(about.encode("utf-8")).hexdigest(), user, url, None,
                                  kwargs.get("timeout") is not None])
        return Answer(200, body=_decisions(body))


def _decisions(request):
    """The decider's answers to a request: its picks labelled, probability falling with the pick's place; the rest neither."""
    picks = _picks("perplexity/pplx-decider-v1.3:free")
    answers = {k: {"type": "choice", "choice": "neither", "probabilities": {"strike": 0.05, "deal": 0.05, "neither": 0.9}}
               for k in request["questions"]}
    for side in ("strike", "deal"):
        for rank, p in enumerate(picks[side]):
            answers[f"h{p['id']}"] = {"type": "choice", "choice": side,
                                      "probabilities": {"strike": 0.05, "deal": 0.05, "neither": 0.05, side: 0.9 - 0.1 * rank}}
    return {"answers": answers}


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
