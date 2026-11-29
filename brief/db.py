"""SQLite 儲存層。所有寫入都是冪等的（UNIQUE 約束 + UPSERT），重複執行不會產生重複資料。"""
import json
import os
import sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.environ.get("BRIEF_DB", os.path.join(ROOT, "data", "brief.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY,
    url_hash TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    lang TEXT,
    published_at TEXT,            -- UTC ISO8601；來源沒給時間時為 NULL
    first_seen_at TEXT NOT NULL,  -- 第一次被我們抓到的時間 (UTC)
    updated_at TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    kind TEXT NOT NULL,           -- media / official / press_release / aggregator
    access TEXT NOT NULL,         -- rss_summary / title_only
    paywall INTEGER NOT NULL DEFAULT 0,
    region TEXT,
    industry TEXT,
    relevant INTEGER NOT NULL DEFAULT 1,
    event_id INTEGER REFERENCES events(id)
);
CREATE INDEX IF NOT EXISTS idx_articles_event ON articles(event_id);
CREATE INDEX IF NOT EXISTS idx_articles_pub ON articles(published_at);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    event_key TEXT NOT NULL UNIQUE,   -- 第一篇文章的 url_hash，穩定不變
    title TEXT NOT NULL,
    region TEXT,
    industry TEXT,
    origin_at TEXT NOT NULL,          -- 事件原始日期：所有相關報導中最早的發布時間
    last_article_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS briefs (
    brief_date TEXT PRIMARY KEY,      -- 當地日期 YYYY-MM-DD
    generated_at TEXT NOT NULL,
    overview TEXT,
    event_count INTEGER NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS brief_events (
    brief_date TEXT NOT NULL,
    event_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    is_top INTEGER NOT NULL DEFAULT 0,
    score REAL,
    new_article_ids TEXT NOT NULL,    -- JSON：這一期新增的文章
    PRIMARY KEY (brief_date, event_id)
);

CREATE TABLE IF NOT EXISTS summaries (
    cache_key TEXT PRIMARY KEY,       -- provider + model + 提示版本 + 文章內容雜湊
    event_id INTEGER NOT NULL,
    provider TEXT NOT NULL,
    model TEXT,
    content TEXT NOT NULL,            -- JSON
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    at TEXT NOT NULL,
    status TEXT NOT NULL,             -- ok / empty / error
    item_count INTEGER,
    new_count INTEGER,
    error TEXT
);
"""


def connect(path=None):
    path = path or DEFAULT_DB
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False)
