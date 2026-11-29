"""抓取並解析 RSS 2.0 / RSS 1.0 (RDF) / Atom。只用 Python 標準函式庫。"""
import gzip
import html
import re
import urllib.request
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

UA = "Mozilla/5.0 (compatible; PersonalMorningBrief/1.0; personal non-commercial reader)"
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ocid|cmpid|ref$|src$|rss$|traffic_source)", re.I)


class FetchError(Exception):
    pass


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
        "Accept-Encoding": "gzip, deflate",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            enc = (r.headers.get("Content-Encoding") or "").lower()
    except Exception as e:  # noqa: BLE001 — 任何網路錯誤都轉成 FetchError，由上層記錄
        raise FetchError(f"{type(e).__name__}: {e}") from e
    if enc == "gzip" or data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    elif enc == "deflate":
        data = zlib.decompress(data)
    return data


def clean_text(s, limit=None):
    if not s:
        return ""
    s = html.unescape(TAG_RE.sub(" ", html.unescape(s)))
    s = WS_RE.sub(" ", s).strip()
    if limit and len(s) > limit:
        cut = s[:limit]
        for p in ("。", ". ", "！", "? "):
            i = cut.rfind(p)
            if i > limit * 0.5:
                return cut[: i + 1].strip()
        return cut.rstrip() + "…"
    return s


def normalize_url(url):
    url = (url or "").strip()
    try:
        p = urlsplit(url)
    except ValueError:
        return url
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)]
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, urlencode(q), ""))


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    dt = None
    try:
        dt = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        pass
    if dt is None:
        iso = s.replace("Z", "+00:00")
        if re.match(r".*[+-]\d{4}$", iso):
            iso = iso[:-2] + ":" + iso[-2:]
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError:
            m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
            if not m:
                return None
            dt = datetime.fromisoformat(m.group(1))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)  # 沒有時區時假設 UTC
    return dt.astimezone(timezone.utc)


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _child_text(el, *names):
    for c in el:
        if _local(c.tag) in names:
            if c.text and c.text.strip():
                return c.text
            inner = "".join(c.itertext())
            if inner.strip():
                return inner
    return None


def _link(el):
    for c in el:
        if _local(c.tag) == "link":
            href = c.get("href")
            rel = c.get("rel", "alternate")
            if href and rel == "alternate":
                return href
            if c.text and c.text.strip():
                return c.text.strip()
    for c in el:
        if _local(c.tag) == "link" and c.get("href"):
            return c.get("href")
    guid = _child_text(el, "guid")
    if guid and guid.startswith("http"):
        return guid.strip()
    return None


def parse_feed(data):
    """回傳 [{title, url, summary, published}]。"""
    text = data
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        # 有些來源的 XML 不合法（未跳脫的 &），嘗試修補後重試
        fixed = re.sub(rb"&(?!(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);)", b"&amp;", text)
        try:
            root = ET.fromstring(fixed)
        except ET.ParseError as e:
            raise FetchError(f"XML 解析失敗: {e}") from e
    items = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    out = []
    for el in items:
        title = clean_text(_child_text(el, "title"))
        url = _link(el)
        if not title or not url or not url.startswith("http"):
            continue
        summary = _child_text(el, "description", "summary", "content", "encoded")
        published = _child_text(el, "pubdate", "published", "updated", "date", "issued")
        out.append({
            "title": title,
            "url": url,
            "summary": clean_text(summary, limit=600),
            "published": parse_date(published),
        })
    return out
