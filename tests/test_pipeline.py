"""離線測試：不連網，用假資料驗證去重、事件合併、冪等、摘要快取。執行：python3 -m unittest discover tests"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brief import db  # noqa: E402
from brief import summarize as S  # noqa: E402
from brief.build import brief_payload, export_site, generate_brief  # noqa: E402
from brief.cluster import assign_events  # noqa: E402
from brief.collect import collect  # noqa: E402
from brief.fetch import parse_feed  # noqa: E402

NOW = datetime.now(timezone.utc)
SOURCES = [
    {"id": "a", "name": "A", "org": "Org A", "url": "x", "region": "美洲", "kind": "media", "lang": "en", "weight": 1},
    {"id": "b", "name": "B", "org": "Org B", "url": "y", "region": "歐洲", "kind": "media", "lang": "en", "weight": 1},
    {"id": "c", "name": "C", "org": "Org C", "url": "z", "region": "美洲", "kind": "official", "lang": "en", "weight": 1},
]
SETTINGS = {"lookback_hours": 28, "max_events": 12, "top_n": 3, "min_score": 1.0, "max_per_region": 4, "timezone": "America/Los_Angeles", "publish_time": "07:00"}


def item(title, url, summary="", hours_ago=2):
    return {"title": title, "url": url, "summary": summary, "published": NOW - timedelta(hours=hours_ago)}


FEEDS = {
    "a": [item("Chile copper mine Escondida halts output after power outage", "https://a.example/1?utm_source=rss",
               "BHP said the copper mine stopped production on Monday."),
          item("Bank of Japan holds interest rates steady", "https://a.example/2", "The BOJ kept its policy rate.")],
    "b": [item("Power outage halts output at Chile's Escondida copper mine", "https://b.example/9",
               "Escondida, the world's largest copper mine, halted output.")],
    "c": [item("Federal Reserve announces discount rate minutes", "https://c.example/fed", "Minutes released.")],
}


def fake_fetcher(src, timeout):
    return src, FEEDS[src["id"]], None


def failing_fetcher(src, timeout):
    if src["id"] == "b":
        return src, None, "TimeoutError: timed out"
    return fake_fetcher(src, timeout)


class FakeProvider(S.Provider):
    name, model = "fake", "fake-1"

    def __init__(self):
        self.calls = 0

    def complete(self, system, user):
        self.calls += 1
        if "overview" in user:
            return json.dumps({"overview": "測試概覽"})
        return json.dumps({"title_zh": "測試標題", "summary_zh": "測試摘要。", "what": "w", "why": "y",
                           "market": [{"type": "可能", "text": "m"}], "watch": ["x"], "known_before": "",
                           "new_today": "", "disagreement": "", "terms": []})


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.conn = db.connect(os.path.join(self.tmp, "t.db"))
        self.sources = {s["id"]: s for s in SOURCES}

    def run_once(self, run_id, fetcher=fake_fetcher, force=False):
        st = collect(self.conn, run_id, SOURCES, fetcher=fetcher)
        assign_events(self.conn)
        generate_brief(self.conn, SETTINGS, self.sources, "2030-01-01", now=NOW, force=force)
        return st

    def counts(self):
        q = lambda t: self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
        return {t: q(t) for t in ("articles", "events", "briefs", "brief_events")}

    def test_dedupe_cluster_and_idempotent(self):
        self.run_once("r1")
        first = self.counts()
        self.assertEqual(first["articles"], 4)
        self.assertEqual(first["events"], 3, "兩家媒體報導同一銅礦停產應合併為一個事件")
        self.run_once("r2")
        self.run_once("r3", force=True)
        self.assertEqual(self.counts(), first, "重複執行不應新增任何資料")
        url = self.conn.execute("SELECT url FROM articles WHERE source_id='a' ORDER BY id LIMIT 1").fetchone()[0]
        self.assertNotIn("utm_source", url)

    def test_source_failure_isolated(self):
        st = self.run_once("r1", fetcher=failing_fetcher)
        self.assertEqual(st["sources_ok"], 2)
        err = self.conn.execute("SELECT error FROM fetch_log WHERE source_id='b'").fetchone()[0]
        self.assertIn("timed out", err)

    def test_summary_cache(self):
        self.run_once("r1")
        p = FakeProvider()
        brief_payload(self.conn, self.sources, "2030-01-01", provider=p)
        n = p.calls
        self.assertGreater(n, 0)
        out = brief_payload(self.conn, self.sources, "2030-01-01", provider=p)
        self.assertEqual(p.calls, n, "文章未變動時不應重複呼叫模型")
        self.assertEqual(out["events"][0]["title"], "測試標題")
        self.assertEqual(out["overview"], "測試概覽")

    def test_export(self):
        self.run_once("r1")
        out = os.path.join(self.tmp, "site")
        export_site(self.conn, SETTINGS, self.sources, out_dir=out, last_success_at=NOW.isoformat())
        idx = json.load(open(os.path.join(out, "index.json"), encoding="utf-8"))
        self.assertEqual(idx["latest"], "2030-01-01")

    def test_parse_atom_and_rdf(self):
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T &amp; U</title><link href="https://x.org/a"/>
        <updated>2026-11-27T10:00:00Z</updated><summary>&lt;p&gt;Hello&lt;/p&gt;</summary></entry></feed>"""
        r = parse_feed(atom)
        self.assertEqual(r[0]["title"], "T & U")
        self.assertEqual(r[0]["summary"], "Hello")
        rdf = b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
        <item><title>X</title><link>https://y.org/b</link><dc:date>2026-11-27T10:00:00+01:00</dc:date></item></rdf:RDF>"""
        r = parse_feed(rdf)
        self.assertEqual(r[0]["published"].hour, 9)


if __name__ == "__main__":
    unittest.main()
