"""收集：逐一抓取設定檔中的來源，寫入資料庫。個別來源失敗不影響其他來源，失敗原因寫進 fetch_log。"""
import hashlib
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .classify import CLASSIFIER_VERSION, classify
from .fetch import FetchError, http_get, normalize_url, parse_feed

log = logging.getLogger("collect")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_sources(path=None):
    path = path or os.path.join(ROOT, "config", "sources.json")
    with open(path, encoding="utf-8") as f:
        return [s for s in json.load(f)["sources"] if s.get("enabled", True)]


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:24]


def _fetch_one(src, timeout):
    try:
        items = parse_feed(http_get(src["url"], timeout=timeout))
        return src, items, None
    except FetchError as e:
        return src, None, str(e)
    except Exception as e:  # noqa: BLE001
        return src, None, f"{type(e).__name__}: {e}"


def collect(conn, run_id, sources, timeout=20, max_age_days=10, fetcher=None):
    fetcher = fetcher or _fetch_one
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat(timespec="seconds")
    stats = {"sources_ok": 0, "sources_failed": 0, "items": 0, "new": 0, "changed": 0}
    with ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(lambda s: fetcher(s, timeout), sources))

    for src, items, err in results:
        if err is not None:
            stats["sources_failed"] += 1
            log.warning("來源失敗 %s: %s", src["id"], err)
            conn.execute("INSERT INTO fetch_log(run_id, source_id, at, status, error) VALUES (?,?,?,?,?)",
                         (run_id, src["id"], now_iso, "error", err[:500]))
            continue
        if not items:
            stats["sources_failed"] += 1
            conn.execute("INSERT INTO fetch_log(run_id, source_id, at, status, item_count, error) VALUES (?,?,?,?,?,?)",
                         (run_id, src["id"], now_iso, "empty", 0, "來源傳回 0 則項目"))
            continue
        stats["sources_ok"] += 1
        new = 0
        seen = set()
        for it in items:
            pub = it["published"]
            if pub and (now - pub).days > max_age_days:
                continue  # 太舊的不收（有些 RSS 會掛著幾個月前的條目）
            if pub and pub > now:
                pub = now
            url = normalize_url(it["url"])
            uh = sha(url)
            if uh in seen:
                continue  # 同一個 RSS 裡重複出現的條目只取第一次
            seen.add(uh)
            summary = it["summary"] if it["summary"] and it["summary"] != it["title"] else ""
            ch = sha(it["title"] + "\n" + summary)
            region, industry, relevant = classify(it["title"], summary, src)
            row = conn.execute("SELECT id, content_hash FROM articles WHERE url_hash=?", (uh,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO articles(url_hash, url, source_id, title, summary, lang, published_at, first_seen_at,"
                    " updated_at, content_hash, kind, access, paywall, region, industry, relevant)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (uh, url, src["id"], it["title"], summary, src.get("lang", "en"),
                     pub.isoformat(timespec="seconds") if pub else None, now_iso, now_iso, ch,
                     src.get("kind", "media"), "rss_summary" if summary else "title_only",
                     1 if src.get("paywall") else 0, region, industry, 1 if relevant else 0),
                )
                new += 1
            elif row["content_hash"] != ch:
                # 同一篇文章內容有更新：更新文字，保留原本的事件歸屬與首次看到時間
                conn.execute(
                    "UPDATE articles SET title=?, summary=?, content_hash=?, updated_at=?, access=?, region=?, industry=?, relevant=? WHERE id=?",
                    (it["title"], summary, ch, now_iso, "rss_summary" if summary else "title_only",
                     region, industry, 1 if relevant else 0, row["id"]),
                )
                stats["changed"] += 1
        stats["items"] += len(items)
        stats["new"] += new
        conn.execute("INSERT INTO fetch_log(run_id, source_id, at, status, item_count, new_count) VALUES (?,?,?,?,?,?)",
                     (run_id, src["id"], now_iso, "ok", len(items), new))
    conn.commit()
    return stats


def reclassify_if_needed(conn, sources):
    """分類規則改版時，把資料庫裡所有文章重新分類一次（只在版本號變動時執行）。"""
    row = conn.execute("SELECT value FROM meta WHERE key='classifier_version'").fetchone()
    if row and row["value"] == CLASSIFIER_VERSION:
        return 0
    n = 0
    for a in conn.execute("SELECT id, source_id, title, summary FROM articles").fetchall():
        src = sources.get(a["source_id"], {"region": None})
        region, industry, relevant = classify(a["title"], a["summary"] or "", src)
        conn.execute("UPDATE articles SET region=?, industry=?, relevant=? WHERE id=?",
                     (region, industry, 1 if relevant else 0, a["id"]))
        n += 1
    conn.execute("INSERT INTO meta(key, value) VALUES ('classifier_version', ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (CLASSIFIER_VERSION,))
    conn.commit()
    log.info("分類規則更新到 v%s，重新分類 %d 篇文章", CLASSIFIER_VERSION, n)
    return n
