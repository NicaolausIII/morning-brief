"""摘要生成：可替換的模型供應商 + 快取。

- provider = none：不呼叫模型，前端顯示原文標題與 RSS 摘要。
- provider = anthropic / openai：用環境變數裡的金鑰呼叫 API（只在伺服器端/GitHub Actions 讀取）。
同一事件的文章內容沒變時，cache_key 相同，直接用快取，不會重複呼叫模型。
"""
import hashlib
import json
import logging
import os
import re
import urllib.request
from datetime import datetime, timezone

log = logging.getLogger("summarize")
PROMPT_VERSION = "v1"

SYSTEM = """你是一份個人財經晨報的編輯，讀者是在美國讀大學、剛開始學投資的中文使用者。
請只根據提供的報導內容寫作，不要補充報導裡沒有的事實或數字；報導沒提到的，寫「尚未公布」或「報導未提及」。
全部使用繁體中文（台灣用語）。第一次出現的專業詞，用一句通俗中文解釋。
推斷一律寫成有條件的判斷（例如「若停產超過兩週，可能…」），並區分「已觀察到」和「可能發生」。
不要寫投資建議，不要寫「利好」「建議關注」這類空話。
只輸出一個 JSON 物件，不要有其他文字。"""

SCHEMA_HINT = """輸出 JSON 欄位：
{
  "title_zh": "中文標題（20字內，寫出主體與動作）",
  "summary_zh": "兩三句中文摘要",
  "what": "發生了什麼：主體、地點、日期、關鍵數字與單位",
  "why": "為什麼重要：影響了誰、透過什麼途徑",
  "market": [{"type": "已觀察" 或 "可能", "text": "相關行業或公司，以及條件"}],
  "watch": ["可以核實的後續訊號，例如會議日期、復產公告、財報、庫存數據"],
  "known_before": "之前已經知道什麼（沒有則留空字串）",
  "new_today": "今天新增了什麼（沒有則留空字串）",
  "disagreement": "不同來源說法有分歧時說明；沒有則留空字串",
  "terms": [{"term": "專業詞", "explain": "一句通俗解釋"}]
}"""


def _post_json(url, headers, body, timeout=90):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("模型輸出不是 JSON")
    return json.loads(m.group(0))


class Provider:
    name = "none"
    model = ""

    def complete(self, system, user):  # pragma: no cover - 由子類實作
        raise NotImplementedError


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, model):
        self.key = os.environ["ANTHROPIC_API_KEY"]
        self.model = model

    def complete(self, system, user):
        resp = _post_json("https://api.anthropic.com/v1/messages",
                          {"x-api-key": self.key, "anthropic-version": "2023-06-01"},
                          {"model": self.model, "max_tokens": 1500, "system": system,
                           "messages": [{"role": "user", "content": user}]})
        return "".join(b.get("text", "") for b in resp.get("content", []))


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(self, model):
        self.key = os.environ["OPENAI_API_KEY"]
        self.model = model

    def complete(self, system, user):
        resp = _post_json("https://api.openai.com/v1/chat/completions",
                          {"Authorization": f"Bearer {self.key}"},
                          {"model": self.model, "response_format": {"type": "json_object"},
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        return resp["choices"][0]["message"]["content"]


def get_provider(settings):
    name = (os.environ.get("LLM_PROVIDER") or settings.get("llm_provider") or "none").lower()
    model = os.environ.get("LLM_MODEL") or settings.get("llm_model") or ""
    if name == "none":
        return None
    if not model:
        log.warning("已設定 LLM_PROVIDER=%s 但沒有 LLM_MODEL，略過摘要", name)
        return None
    try:
        if name == "anthropic":
            return AnthropicProvider(model)
        if name == "openai":
            return OpenAIProvider(model)
    except KeyError as e:
        log.warning("缺少環境變數 %s，略過摘要（仍會顯示原文標題與連結）", e)
        return None
    log.warning("不認識的 LLM_PROVIDER=%s", name)
    return None


def _event_prompt(prior, new):
    def fmt(a):
        return (f"- 來源：{a['org']}（{a['kind_label']}）｜發布：{a['published_at'] or '未標示'}｜語言：{a['lang']}\n"
                f"  標題：{a['title']}\n  RSS 摘要：{a['summary'] or '（只有標題）'}\n  連結：{a['url']}")
    parts = []
    if prior:
        parts.append("【之前已有的報導】\n" + "\n".join(fmt(a) for a in prior))
    parts.append("【今天新增的報導】\n" + "\n".join(fmt(a) for a in new))
    parts.append("注意：你只看得到標題和 RSS 摘要，不是全文。資訊不足的欄位就寫報導未提及。\n" + SCHEMA_HINT)
    return "\n\n".join(parts)


def cache_key(provider, articles):
    h = hashlib.sha256()
    h.update(f"{provider.name}|{provider.model}|{PROMPT_VERSION}|".encode())
    for a in sorted(articles, key=lambda x: x["id"]):
        h.update(f"{a['id']}:{a['content_hash']}|".encode())
    return h.hexdigest()


def summarize_event(conn, provider, event_id, prior, new):
    key = cache_key(provider, prior + new)
    row = conn.execute("SELECT content FROM summaries WHERE cache_key=?", (key,)).fetchone()
    if row:
        return json.loads(row["content"]), True
    text = provider.complete(SYSTEM, _event_prompt(prior, new))
    data = _extract_json(text)
    conn.execute("INSERT OR IGNORE INTO summaries(cache_key, event_id, provider, model, content, created_at) VALUES (?,?,?,?,?,?)",
                 (key, event_id, provider.name, provider.model, json.dumps(data, ensure_ascii=False),
                  datetime.now(timezone.utc).isoformat(timespec="seconds")))
    conn.commit()
    return data, False


def summarize_overview(conn, provider, brief_date, items):
    lines = "\n".join(f"- {i['title']}（{i['region']}／{i['industry']}）：{i.get('summary') or ''}" for i in items)
    key = hashlib.sha256(f"overview|{provider.name}|{provider.model}|{PROMPT_VERSION}|{brief_date}|{lines}".encode()).hexdigest()
    row = conn.execute("SELECT content FROM summaries WHERE cache_key=?", (key,)).fetchone()
    if row:
        return json.loads(row["content"])["overview"]
    user = f"以下是 {brief_date} 晨報收錄的事件。請用一句話（60字內）概括今天世界經濟最重要的變化，輸出 {{\"overview\": \"...\"}}。\n{lines}"
    data = _extract_json(provider.complete(SYSTEM, user))
    conn.execute("INSERT OR IGNORE INTO summaries(cache_key, event_id, provider, model, content, created_at) VALUES (?,?,?,?,?,?)",
                 (key, 0, provider.name, provider.model, json.dumps(data, ensure_ascii=False),
                  datetime.now(timezone.utc).isoformat(timespec="seconds")))
    conn.commit()
    return data["overview"]
