"""文本清洗、URL 规范化、分类、打标与热度计算等纯函数。

这里刻意不依赖大模型：全部是可解释的本地规则，离线可用，也便于测试。
"""

from __future__ import annotations

import calendar
import hashlib
import html
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from .catalog import AI_RELATED_PATTERNS, CATEGORY_KEYWORDS, TAG_VOCABULARY
from .config import CATEGORY_ORDER

_AI_RELATED_RE = [re.compile(p, re.IGNORECASE) for p in AI_RELATED_PATTERNS]
_CATEGORY_RES: dict[str, list[tuple[re.Pattern[str], float]]] = {
    category: [(re.compile(pattern, re.IGNORECASE), weight) for pattern, weight in rules]
    for category, rules in CATEGORY_KEYWORDS.items()
}
_TAG_RES: list[tuple[str, re.Pattern[str]]] = []
_seen_tag_names: set[str] = set()
for _tag, _pattern in TAG_VOCABULARY:
    if _tag not in _seen_tag_names:
        _TAG_RES.append((_tag, re.compile(_pattern, re.IGNORECASE)))
        _seen_tag_names.add(_tag)

_TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "ref",
    "ref_src",
    "ref_url",
    "source",
    "spm",
    "from",
    "share",
    "guccounter",
    "guce_referrer",
    "guce_referrer_sig",
    "__twitter_impression",
}

_BOILERPLATE_RES = (
    re.compile(r"\s*The post .{0,220}? appeared first on .{0,80}?\.?\s*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\s*(?:Continue reading|Read more|Read the full story|The post)\s*.{0,120}$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\s*\[…\]\s*$"),
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    """统一成 UTC ISO 字符串（秒精度，带 Z），便于 SQLite 按字符串排序。"""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def clamp_future(dt: datetime, now: datetime, tolerance_minutes: int = 60) -> datetime:
    """部分 RSS 会把本地时间误标成 GMT；对“未来时间”做温和钳制，避免排序错乱。"""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    if dt > now + timedelta(minutes=tolerance_minutes):
        return now
    return dt


def struct_time_to_datetime(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def clean_inline(value: str | None) -> str:
    if not value:
        return ""
    text = html.unescape(str(value))
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def html_to_text(raw: str | None, limit: int = 600) -> str:
    """把 Feed 里的 HTML 摘要转成纯文本；只保留文本，前端永远按纯文本渲染。"""
    if not raw:
        return ""
    text = str(raw)
    text = re.sub(r"(?is)<(script|style|noscript|iframe|svg)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?is)<!--.*?-->", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h[1-6]>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = clean_inline(text)
    for pattern in _BOILERPLATE_RES:
        text = pattern.sub("", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip(" ,.;，。；") + "…"
    return text


def clean_title(raw: str | None, limit: int = 220) -> str:
    text = html_to_text(raw, limit=limit + 20)
    return text[:limit].strip()


def canonicalize_url(raw: str | None, base: str | None = None) -> str | None:
    """规范化 URL：去掉跟踪参数、片段、www 前缀与末尾斜杠，用于去重和稳定标识。"""
    if not raw:
        return None
    value = html.unescape(str(raw)).strip()
    if base:
        value = urljoin(base, value)
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    if host.startswith("www."):
        host = host[4:]
    try:
        port = parts.port
    except ValueError:
        # 非法端口（如 https://example.com:abc/）直接视为无效链接，避免单条坏链接拖垮整个信源
        return None
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"  # IPv6 主机在 netloc 中必须带方括号
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"

    path = re.sub(r"/{2,}", "/", parts.path or "")
    if path != "/":
        path = path.rstrip("/")
    if not path:
        path = "/"

    kept_query: list[tuple[str, str]] = []
    for key, val in parse_qsl(parts.query, keep_blank_values=True):
        lower_key = key.lower()
        if lower_key.startswith("utm_") or lower_key in _TRACKING_PARAMS:
            continue
        kept_query.append((key, val))
    kept_query.sort(key=lambda pair: (pair[0], pair[1]))
    query = urlencode(kept_query, doseq=True)
    return urlunsplit((scheme, netloc, path, query, ""))


def title_key(title: str) -> str:
    """标题指纹：只保留字母、数字与汉字，用于识别不同信源对同一事件的重复报道。"""
    text = unicodedata.normalize("NFKC", html.unescape(title or "")).lower()
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text)
    text = text.replace("_", " ")
    return re.sub(r"\s+", " ", text).strip()[:180]


def fingerprint_for(canonical_url: str) -> str:
    return hashlib.sha1(canonical_url.encode("utf-8")).hexdigest()[:24]


def detect_language(text: str, default: str = "en") -> str:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text or ""))
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    if cjk >= 4 and cjk / max(cjk + latin / 3, 1) > 0.12:
        return "zh"
    if cjk == 0 and latin >= 4:
        return "en"
    return default


def is_ai_related(text: str) -> bool:
    sample = text or ""
    return any(pattern.search(sample) for pattern in _AI_RELATED_RE)


def classify(title: str, summary: str = "", default_category: str = "industry", source_kind: str = "rss") -> str:
    """基于关键词权重自动归档；命中不明确时回落到信源默认柜格。"""
    if source_kind == "github":
        return "open_source"
    text = f"{title} {summary}".lower()
    scores: dict[str, float] = {category: 0.0 for category in CATEGORY_ORDER}
    hint = 0.65 if source_kind == "hackernews" else 1.0
    if default_category in scores:
        scores[default_category] += hint
    for category, rules in _CATEGORY_RES.items():
        for pattern, weight in rules:
            hits = pattern.findall(text)
            if hits:
                # 同一关键词重复出现只按最多 3 次加权，防止摘要堆词影响分类。
                scores[category] += weight * (1.0 + 0.25 * (min(len(hits), 3) - 1))
    best = max(CATEGORY_ORDER, key=lambda cat: (scores[cat], 1 if cat == default_category else 0))
    return best


def extract_tags(title: str, summary: str = "", extra: list[str] | None = None, limit: int = 4) -> list[str]:
    text = f"{title} {summary}"
    tags: list[str] = []
    for tag, pattern in _TAG_RES:
        if tag not in tags and pattern.search(text):
            tags.append(tag)
        if len(tags) >= limit:
            break
    for item in extra or []:
        cleaned = clean_inline(item).strip("#").replace("_", "-")
        if cleaned and len(cleaned) <= 24 and cleaned not in tags:
            tags.append(cleaned)
        if len(tags) >= limit:
            break
    return tags[:limit]


def rss_heat(published: datetime, now: datetime, window_hours: int, source_weight: float) -> tuple[float, dict]:
    """RSS 没有公开互动数据，用“时效 + 信源权重”给出透明的估算热度（计算值约 48–78，钳制在 30–78）。"""
    age_hours = max(0.0, (now - published).total_seconds() / 3600.0)
    freshness = max(0.0, 1.0 - age_hours / max(window_hours, 1))
    score = 48.0 + 16.0 * freshness + (source_weight - 0.8) * 15.0
    score = round(max(30.0, min(78.0, score)), 1)
    detail = {
        "label": "时效估算",
        "estimated": True,
        "freshness": round(freshness, 2),
        "source_weight": source_weight,
        "basis": "发布时间时效 + 信源权重（多源佐证会加权）",
    }
    return score, detail


def hn_heat(points: int, comments: int) -> tuple[float, dict]:
    """Hacker News 实测热度：18 + 12·log10(赞+1) + 9·log10(评+1)，封顶 100。

    权重刻意低于 GitHub 与 RSS 顶格估算，避免纯讨论帖长期霸占头条；
    同时仍让高互动讨论能进入高热区间。
    """
    pts = max(0, int(points or 0))
    cms = max(0, int(comments or 0))
    score = 18.0 + 12.0 * math.log10(pts + 1) + 9.0 * math.log10(cms + 1)
    score = round(max(20.0, min(100.0, score)), 1)
    detail = {
        "label": "HN 实测",
        "estimated": False,
        "points": pts,
        "comments": cms,
        "basis": "18 + 12·log10(赞+1) + 9·log10(评+1)",
    }
    return score, detail


def github_heat(stars: int, velocity: float) -> tuple[float, dict]:
    """GitHub 实测热度：26 + 10·log10(星+1) + 13·log10(日均涨星+1)，封顶 100。"""
    st = max(0, int(stars or 0))
    vel = max(0.0, float(velocity or 0.0))
    score = 26.0 + 10.0 * math.log10(st + 1) + 13.0 * math.log10(vel + 1)
    score = round(max(20.0, min(100.0, score)), 1)
    detail = {
        "label": "GitHub 实测",
        "estimated": False,
        "stars": st,
        "velocity": round(vel, 1),
        "basis": "26 + 10·log10(星+1) + 13·log10(日均涨星+1)",
    }
    return score, detail


def heat_level(score: float) -> str:
    if score >= 75:
        return "high"
    if score >= 55:
        return "medium"
    return "low"


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def short_source_label(name: str) -> str:
    return name.replace(" · ", " / ")