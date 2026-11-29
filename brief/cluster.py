"""把多家媒體對同一件事的報導合併成一個事件。

做法：標題斷詞（英文單字、中文二字詞），和近 N 天內各事件的文章比相似度，
相似度夠高就歸入該事件，否則新建事件。事件的原始日期 = 所有相關報導中最早的發布時間，
所以一條舊消息今天被重新報導時，仍保留它最初的日期。
"""
import math
import re
from collections import Counter
from datetime import datetime, timedelta

STOP = set("""a an the and or but of to in on for at by with from as is are was were be been being it its this that these those
into over after before about amid says said say new more than up down out off not no will would could may might can has have had
how why what who when where which while after first last year years week weeks day days month months today live update updates latest
news report reports report says amid ahead just also into over under per via vs
january february march april june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec
monday tuesday wednesday thursday friday saturday sunday percent billion million trillion""".split())
YEAR = re.compile(r"^(19|20)\d\d$")
WORD = re.compile(r"[a-z][a-z0-9'&.-]*[a-z0-9]|\d+(?:\.\d+)?%?")
CJK = re.compile(r"[一-鿿]+")


def tokens(text):
    text = (text or "").lower()
    out = set()
    for w in WORD.findall(text):
        w = w.strip("'.-")
        if w in STOP or YEAR.match(w) or (len(w) < 3 and not w[0].isdigit()):
            continue
        if w.endswith("'s"):
            w = w[:-2]
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    for run in CJK.findall(text):
        for i in range(len(run) - 1):
            out.add(run[i:i + 2])
    return out


class Matcher:
    """IDF 加權的標題相似度：專有名詞（如 Nvidia、Poundland）權重高，常見詞權重低。"""

    def __init__(self, docs):
        self.n = max(len(docs), 1)
        self.df = Counter()
        for d in docs:
            self.df.update(d)

    def idf(self, t):
        return math.log((self.n + 1) / (self.df.get(t, 0) + 0.5))

    def score(self, a, b):
        if not a or not b:
            return 0.0
        shared = a & b
        if len(shared) < 2:
            return 0.0
        w = sum(self.idf(t) for t in shared)
        wa, wb = sum(self.idf(t) for t in a), sum(self.idf(t) for t in b)
        jac = w / (wa + wb - w)
        cover = w / min(wa, wb)   # 較短標題有多少被覆蓋
        strong = sum(1 for t in shared if self.idf(t) > math.log(self.n / 20 + 1))  # 罕見詞的數量
        if strong < 2:
            return 0.0
        return max(jac, 0.8 * cover if len(shared) >= 3 else 0.0)


THRESHOLD = 0.39


def assign_events(conn, window_days=7):
    """把還沒有事件的文章歸入事件。冪等：已歸類的文章不會再動。"""
    pending = conn.execute(
        "SELECT * FROM articles WHERE event_id IS NULL ORDER BY COALESCE(published_at, first_seen_at)"
    ).fetchall()
    if not pending:
        return 0
    # 近期事件的文章，用來比對
    newest = max((r["published_at"] or r["first_seen_at"]) for r in pending)
    since = (datetime.fromisoformat(newest) - timedelta(days=window_days)).isoformat()
    rows = conn.execute(
        "SELECT a.id, a.title, a.event_id FROM articles a JOIN events e ON e.id = a.event_id "
        "WHERE e.last_article_at >= ?", (since,)
    ).fetchall()
    pool = [(r["event_id"], tokens(r["title"])) for r in rows]
    m = Matcher([tk for _, tk in pool] + [tokens(a["title"]) for a in pending])

    created = 0
    for a in pending:
        tk = tokens(a["title"])
        when = a["published_at"] or a["first_seen_at"]
        best, best_j = None, 0.0
        for ev_id, etk in pool:
            j = m.score(tk, etk)
            if j >= THRESHOLD and j > best_j:
                best, best_j = ev_id, j
        if best is None:
            cur = conn.execute(
                "INSERT INTO events(event_key, title, region, industry, origin_at, last_article_at) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(event_key) DO NOTHING RETURNING id",
                (a["url_hash"], a["title"], a["region"], a["industry"], when, when),
            ).fetchone()
            if cur is None:  # 理論上不會發生；保險起見
                cur = conn.execute("SELECT id FROM events WHERE event_key=?", (a["url_hash"],)).fetchone()
            best = cur["id"]
            created += 1
        else:
            conn.execute(
                "UPDATE events SET origin_at = MIN(origin_at, ?), last_article_at = MAX(last_article_at, ?) WHERE id = ?",
                (when, when, best),
            )
        conn.execute("UPDATE articles SET event_id=? WHERE id=?", (best, a["id"]))
        pool.append((best, tk))
    conn.commit()
    return created
