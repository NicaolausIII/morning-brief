"""挑選當日事件、寫入晨報表，並輸出給網頁讀取的 JSON。"""
import json
import logging
import os
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import summarize as S
from .classify import FALLBACK_INDUSTRY, INDUSTRIES, REGIONS, classify_event

log = logging.getLogger("build")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIND_LABEL = {"media": "媒體報導", "official": "官方公告", "press_release": "公司新聞稿", "aggregator": "聚合轉載"}


def _when(a):
    return a["published_at"] or a["first_seen_at"]


def _article_dict(a, sources):
    src = sources.get(a["source_id"], {})
    if a["paywall"]:
        access = "可能有付費牆：僅讀到標題與 RSS 摘要" if a["access"] == "rss_summary" else "可能有付費牆：僅讀到標題"
    else:
        access = "已讀取 RSS 摘要（非全文）" if a["access"] == "rss_summary" else "僅讀到標題"
    return {
        "id": a["id"], "title": a["title"], "summary": a["summary"] or "", "url": a["url"],
        "source_id": a["source_id"], "source_name": src.get("name", a["source_id"]), "org": src.get("org", a["source_id"]),
        "kind": a["kind"], "kind_label": KIND_LABEL.get(a["kind"], a["kind"]), "access": access,
        "lang": a["lang"], "published_at": a["published_at"], "first_seen_at": a["first_seen_at"],
        "date_estimated": a["published_at"] is None, "content_hash": a["content_hash"],
    }


def generate_brief(conn, settings, sources, brief_date, now=None, force=False):
    """產生某一天的晨報。已存在且沒有 force 時不重做（冪等）。"""
    now = now or datetime.now(timezone.utc)
    exists = conn.execute("SELECT 1 FROM briefs WHERE brief_date=?", (brief_date,)).fetchone()
    if exists and not force:
        log.info("%s 的晨報已存在，略過（用 --force 重新生成）", brief_date)
        return False
    end = now
    # 時間窗：從上一期晨報結束時起算（最多回看 48 小時）；第一期回看 48 小時
    prev = conn.execute("SELECT MAX(window_end) w FROM briefs WHERE brief_date < ?", (brief_date,)).fetchone()["w"]
    floor = end - timedelta(hours=48)
    start = max(datetime.fromisoformat(prev), floor) if prev else floor
    start = min(start, end - timedelta(hours=settings.get("lookback_hours", 28)))
    s_iso, e_iso = start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")

    # 已在「更早的」晨報中列為新增的文章，不再當作今天的新聞
    shown = set()
    for r in conn.execute("SELECT new_article_ids FROM brief_events WHERE brief_date < ?", (brief_date,)):
        shown.update(json.loads(r["new_article_ids"]))

    # 每個來源第一次被抓取的時間：沒有發布時間的文章，只有在來源已經抓過一次之後才新出現，才算「新」
    first_fetch = {r["source_id"]: r["t"] for r in conn.execute(
        "SELECT source_id, MIN(at) t FROM fetch_log WHERE status='ok' GROUP BY source_id")}
    rows = conn.execute(
        "SELECT * FROM articles WHERE relevant=1 AND event_id IS NOT NULL AND COALESCE(published_at, first_seen_at) BETWEEN ? AND ?",
        (s_iso, e_iso)).fetchall()
    by_event = {}
    for a in rows:
        if a["id"] in shown:
            continue
        if a["published_at"] is None and a["first_seen_at"] <= first_fetch.get(a["source_id"], a["first_seen_at"]):
            continue
        by_event.setdefault(a["event_id"], []).append(a)

    # 重要性看事件近 72 小時被多少不同來源報導（含今天之前的報導）
    since72 = (end - timedelta(hours=72)).isoformat(timespec="seconds")
    cands = []
    for ev_id, arts in by_event.items():
        recent = conn.execute(
            "SELECT DISTINCT source_id FROM articles WHERE event_id=? AND relevant=1 AND COALESCE(published_at, first_seen_at) >= ?",
            (ev_id, since72)).fetchall()
        srcs = {r["source_id"] for r in recent} | {a["source_id"] for a in arts}
        weights = sorted(sources.get(s, {}).get("weight", 0.8) for s in srcs)
        regions = Counter(a["region"] for a in arts)
        inds = Counter(a["industry"] for a in arts)
        majority = next((i for i, _ in inds.most_common() if i != FALLBACK_INDUSTRY), FALLBACK_INDUSTRY)
        industry = classify_event([(a["title"], a["summary"]) for a in arts], majority)
        score = (min(len(srcs), 6) * 1.2 + weights[-1] + 0.4 * sum(weights[:-1])
                 + (0.3 if any(a["kind"] == "official" for a in arts) else 0)
                 + (0.2 if any(a["summary"] for a in arts) else -0.2)
                 - (0.4 if industry == FALLBACK_INDUSTRY else 0))
        cands.append({"event_id": ev_id, "articles": arts, "score": round(score, 3),
                      "region": regions.most_common(1)[0][0], "industry": industry,
                      "sources": {a["source_id"] for a in arts}})
    cands.sort(key=lambda c: (-c["score"], min(_when(a) for a in c["articles"])))

    picked, per_region, per_source, per_ind = [], Counter(), Counter(), Counter()
    for c in cands:
        if len(picked) >= settings.get("max_events", 12):
            break
        if c["score"] < settings.get("min_score", 1.6):
            continue
        if per_region[c["region"]] >= settings.get("max_per_region", 4):
            continue
        if per_ind[c["industry"]] >= settings.get("max_per_industry", 4):
            continue
        if any(per_source[s] >= settings.get("max_per_source", 3) for s in c["sources"]) and len(c["sources"]) == 1:
            continue
        picked.append(c)
        per_region[c["region"]] += 1
        per_ind[c["industry"]] += 1
        for s in c["sources"]:
            per_source[s] += 1

    with conn:
        conn.execute("DELETE FROM brief_events WHERE brief_date=?", (brief_date,))
        for rank, c in enumerate(picked):
            conn.execute(
                "INSERT INTO brief_events(brief_date, event_id, rank, is_top, score, new_article_ids) VALUES (?,?,?,?,?,?)",
                (brief_date, c["event_id"], rank, 1 if rank < settings.get("top_n", 3) else 0, c["score"],
                 json.dumps(sorted(a["id"] for a in c["articles"]))))
            conn.execute("UPDATE events SET region=?, industry=? WHERE id=?", (c["region"], c["industry"], c["event_id"]))
        conn.execute(
            "INSERT INTO briefs(brief_date, generated_at, overview, event_count, window_start, window_end) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(brief_date) DO UPDATE SET generated_at=excluded.generated_at, overview=excluded.overview, "
            "event_count=excluded.event_count, window_start=excluded.window_start, window_end=excluded.window_end",
            (brief_date, now.isoformat(timespec="seconds"), None, len(picked), s_iso, e_iso))
    log.info("%s 晨報：候選 %d 個事件，收錄 %d 個", brief_date, len(cands), len(picked))
    return True


def _template_overview(events):
    if not events:
        return "今天收集到的新聞較少，暫無符合收錄標準的事件。"
    regions = [r for r, _ in Counter(e["region"] for e in events).most_common(3)]
    inds = [i for i, _ in Counter(e["industry"] for e in events).most_common(3) if i != FALLBACK_INDUSTRY][:2]
    n_off = sum(1 for e in events if any(s["kind"] == "official" for s in e["sources"]))
    s = f"今日收錄 {len(events)} 個事件"
    if n_off:
        s += f"（其中 {n_off} 個含官方公告）"
    s += f"，地區以{'、'.join(regions)}為主"
    if inds:
        s += f"，行業集中在{'、'.join(inds)}"
    return s + "。"


def brief_payload(conn, sources, brief_date, provider=None):
    b = conn.execute("SELECT * FROM briefs WHERE brief_date=?", (brief_date,)).fetchone()
    if not b:
        return None
    events = []
    budget = 10_000
    for be in conn.execute("SELECT * FROM brief_events WHERE brief_date=? ORDER BY rank", (brief_date,)).fetchall():
        ev = conn.execute("SELECT * FROM events WHERE id=?", (be["event_id"],)).fetchone()
        new_ids = set(json.loads(be["new_article_ids"]))
        arts = conn.execute("SELECT * FROM articles WHERE event_id=? ORDER BY COALESCE(published_at, first_seen_at)",
                            (ev["id"],)).fetchall()
        new = [_article_dict(a, sources) for a in arts if a["id"] in new_ids]
        prior = [_article_dict(a, sources) for a in arts if a["id"] not in new_ids and _when(a) < b["window_start"]]
        lead = next((a for a in new if a["lang"].startswith("zh")), None) or max(
            new, key=lambda a: (len(a["summary"]), -a["id"]))
        analysis, cached = None, None
        if provider and budget > 0:
            try:
                analysis, cached = S.summarize_event(conn, provider, ev["id"], prior[-5:], new)
                budget -= 1
            except Exception as e:  # noqa: BLE001 — 模型失敗時仍顯示原文
                log.warning("事件 %s 摘要失敗：%s", ev["id"], e)
        else:
            row = conn.execute("SELECT content FROM summaries WHERE event_id=? ORDER BY created_at DESC LIMIT 1",
                               (ev["id"],)).fetchone()
            analysis = json.loads(row["content"]) if row else None
        events.append({
            "event_id": ev["id"], "rank": be["rank"], "is_top": bool(be["is_top"]), "score": be["score"],
            "region": ev["region"], "industry": ev["industry"],
            "title": (analysis or {}).get("title_zh") or lead["title"],
            "original_title": lead["title"], "lang": lead["lang"],
            "summary": (analysis or {}).get("summary_zh") or lead["summary"],
            "summary_kind": "zh_model" if analysis else ("rss_original" if lead["summary"] else "title_only"),
            "origin_at": ev["origin_at"], "ongoing": ev["origin_at"] < b["window_start"] and bool(prior),
            "analysis": analysis,
            "prior_articles": prior[-5:], "new_articles": new,
            "sources": [{k: a[k] for k in ("title", "url", "org", "source_name", "kind", "kind_label", "access",
                                         "lang", "published_at", "date_estimated")} for a in new],
        })
    overview = b["overview"]
    if not overview and provider and events:
        try:
            overview = S.summarize_overview(conn, provider, brief_date, events)
            conn.execute("UPDATE briefs SET overview=? WHERE brief_date=?", (overview, brief_date))
            conn.commit()
        except Exception as e:  # noqa: BLE001
            log.warning("概覽生成失敗：%s", e)
    return {
        "brief_date": brief_date, "generated_at": b["generated_at"],
        "window_start": b["window_start"], "window_end": b["window_end"],
        "overview": overview or _template_overview(events), "overview_kind": "zh_model" if overview else "template",
        "events": events,
    }


def export_site(conn, settings, sources, out_dir=None, provider=None, last_success_at=None):
    out_dir = out_dir or os.path.join(ROOT, "site", "data")
    os.makedirs(os.path.join(out_dir, "briefs"), exist_ok=True)
    dates = [r["brief_date"] for r in conn.execute("SELECT brief_date FROM briefs ORDER BY brief_date DESC")]
    for i, d in enumerate(dates):
        payload = brief_payload(conn, sources, d, provider if i == 0 else None)
        with open(os.path.join(out_dir, "briefs", f"{d}.json"), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
    status = []
    for s in sources.values():
        r = conn.execute("SELECT status, at, item_count, error FROM fetch_log WHERE source_id=? ORDER BY id DESC LIMIT 1",
                         (s["id"],)).fetchone()
        status.append({"id": s["id"], "name": s["name"], "org": s["org"], "url": s["url"], "region": s["region"],
                       "kind_label": KIND_LABEL.get(s.get("kind"), ""),
                       "last_status": r["status"] if r else None, "last_at": r["at"] if r else None,
                       "last_error": r["error"] if r else None})
    repo = os.environ.get("GITHUB_REPOSITORY") or settings.get("github_repo") or ""
    index = {
        "dates": dates, "latest": dates[0] if dates else None,
        "last_success_at": last_success_at,
        "timezone": settings.get("timezone"), "publish_time": settings.get("publish_time"),
        "regions": REGIONS, "industries": INDUSTRIES + [FALLBACK_INDUSTRY],
        "refresh_url": f"https://github.com/{repo}/actions/workflows/daily.yml" if repo else None,
        "llm_enabled": provider is not None,
        "sources": status,
    }
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    return dates
