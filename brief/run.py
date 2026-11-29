"""命令列入口。

python -m brief.run            排程模式：收集新聞；若當地時間已過 publish_time 且今天還沒有晨報，就生成；最後輸出網頁資料
python -m brief.run --force    立刻（重新）生成今天的晨報（手動重新整理）
python -m brief.run --no-collect --force   不抓新聞，只用資料庫現有內容重建
"""
import argparse
import json
import logging
import os
import sys
import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import db
from .build import export_site, generate_brief
from .cluster import assign_events
from .collect import load_sources, reclassify_if_needed
from .collect import collect as do_collect
from .summarize import get_provider

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_settings():
    with open(os.path.join(ROOT, "config", "settings.json"), encoding="utf-8") as f:
        s = json.load(f)
    if os.environ.get("PUBLISH_TIME"):
        s["publish_time"] = os.environ["PUBLISH_TIME"]
    if os.environ.get("BRIEF_TIMEZONE"):
        s["timezone"] = os.environ["BRIEF_TIMEZONE"]
    return s


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--force", action="store_true", help="立刻（重新）生成今天的晨報")
    p.add_argument("--no-collect", action="store_true")
    p.add_argument("--db", default=None)
    p.add_argument("--out", default=None, help="網頁資料輸出目錄，預設 site/data")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("run")

    settings = load_settings()
    tz = ZoneInfo(settings["timezone"])
    src_list = load_sources()
    sources = {s["id"]: s for s in src_list}
    conn = db.connect(args.db)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:6]
    conn.execute("INSERT INTO runs(run_id, started_at, status) VALUES (?,?,?)",
                 (run_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), "running"))
    conn.commit()

    status, note = "ok", ""
    try:
        reclassify_if_needed(conn, sources)
        if not args.no_collect:
            st = do_collect(conn, run_id, src_list, timeout=settings.get("fetch_timeout_seconds", 20))
            log.info("收集結果：%s", st)
            note = json.dumps(st, ensure_ascii=False)
            if st["sources_ok"] == 0:
                status = "failed"
                log.error("所有來源都失敗，今天不生成新晨報，網頁繼續顯示上一期")
        assign_events(conn, settings.get("cluster_window_days", 7))

        now = datetime.now(timezone.utc)
        local = now.astimezone(tz)
        today = local.date().isoformat()
        hh, mm = map(int, settings["publish_time"].split(":"))
        due = (local.hour, local.minute) >= (hh, mm)
        if status == "ok" and (args.force or due):
            generate_brief(conn, settings, sources, today, now=now, force=args.force)
        elif status == "ok":
            log.info("當地時間 %s，尚未到生成時間 %s", local.strftime("%H:%M"), settings["publish_time"])
    except Exception as e:  # noqa: BLE001
        status, note = "failed", f"{type(e).__name__}: {e}"
        log.exception("執行失敗")

    finished = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute("UPDATE runs SET finished_at=?, status=?, note=? WHERE run_id=?", (finished, status, note, run_id))
    conn.commit()
    last_ok = conn.execute("SELECT MAX(finished_at) m FROM runs WHERE status='ok'").fetchone()["m"]
    provider = get_provider(settings)
    export_site(conn, settings, sources, out_dir=args.out, provider=provider, last_success_at=last_ok)
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
