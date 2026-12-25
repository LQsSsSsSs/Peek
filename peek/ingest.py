"""公开信源抓取器：RSS/Atom、Hacker News Algolia、GitHub Search API。

这里只负责“取回并标准化”，不写数据库；刷新编排在 service.py。
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urljoin

import feedparser
import httpx

from .catalog import SOURCES, Source
from .config import USER_AGENT
from .textutil import (
    canonicalize_url,
    clamp_future,
    classify,
    clean_inline,
    clean_title,
    detect_language,
    extract_tags,
    github_heat,
    hn_heat,
    html_to_text,
    is_ai_related,
    rss_heat,
    struct_time_to_datetime,
    title_key,
    to_iso,
)

logger = logging.getLogger("peek.ingest")

MAX_FEED_BYTES = 8 * 1024 * 1024
MAX_FEED_ENTRIES = 160
HN_QUERIES: tuple[tuple[str, int], ...] = (
    ("AI", 22),
    ("LLM", 14),
    ("OpenAI", 14),
    ("Claude", 14),
)
GITHUB_TOPICS: tuple[str, ...] = ("topic:llm", "topic:ai-agent", "topic:generative-ai")

_TOPIC_LABELS = {
    "llm": "LLM",
    "large-language-model": "LLM",
    "ai-agent": "Agent",
    "agents": "Agent",
    "agent": "Agent",
    "ai-agents": "Agent",
    "mcp": "MCP",
    "model-context-protocol": "MCP",
    "rag": "RAG",
    "retrieval-augmented-generation": "RAG",
    "generative-ai": "AIGC",
    "genai": "AIGC",
    "ai": "AI",
    "artificial-intelligence": "AI",
    "machine-learning": "ML",
    "deep-learning": "DL",
    "multi-agent": "Agent",
    "multi-agent-systems": "Agent",
    "autonomous-agents": "Agent",
    "coding-agent": "编程",
    "code-generation": "编程",
    "vibe-coding": "编程",
}

DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, application/json, */*",
}


@dataclass
class SourceResult:
    source_id: str
    name: str
    items: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    skipped: bool = False
    latency_ms: int = 0
    fetched_count: int = 0


def _base_item(
    *,
    source: Source,
    title: str,
    summary: str,
    url: str,
    canonical_url: str,
    published: datetime,
    author: str,
    category: str,
    tags: list[str],
    heat: float,
    heat_measured: bool,
    heat_detail: dict[str, Any],
    refs: list[dict[str, Any]],
    language: str,
) -> dict[str, Any]:
    return {
        "title": title,
        "title_key": title_key(title),
        "summary": summary,
        "source_id": source.id,
        "source_name": source.name,
        "source_kind": source.kind,
        "url": url,
        "canonical_url": canonical_url,
        "author": author,
        "published_at": to_iso(published),
        "category": category,
        "tags": tags,
        "heat": heat,
        "heat_measured": heat_measured,
        "heat_detail": heat_detail,
        "refs": refs,
        "language": language,
    }


def _entry_link(entry: Any, source: Source) -> str | None:
    raw_link = entry.get("link") or ""
    if not raw_link:
        links = entry.get("links") or []
        for link in links:
            if isinstance(link, dict) and link.get("rel") == "alternate" and link.get("href"):
                raw_link = link["href"]
                break
    if not raw_link:
        raw_link = entry.get("id") or ""
    if not raw_link:
        return None
    absolute = urljoin(source.homepage, raw_link)
    return canonicalize_url(absolute)


def _entry_summary(entry: Any) -> str:
    raw = entry.get("summary") or ""
    if not raw:
        content = entry.get("content") or []
        if isinstance(content, list) and content and isinstance(content[0], dict):
            raw = content[0].get("value") or ""
    return html_to_text(raw, 600)


async def fetch_rss(
    client: httpx.AsyncClient,
    source: Source,
    now: datetime,
    window_hours: int,
    cutoff: datetime,
) -> SourceResult:
    resp = await client.get(source.url)
    if resp.status_code >= 400:
        return SourceResult(source.id, source.name, error=f"HTTP {resp.status_code}")
    if len(resp.content) > MAX_FEED_BYTES:
        return SourceResult(source.id, source.name, error="Feed 文件超过 8 MB，已跳过")
    parsed = await asyncio.to_thread(feedparser.parse, resp.content)
    entries = list(getattr(parsed, "entries", None) or [])
    if not entries:
        if getattr(parsed, "bozo", False):
            reason = clean_inline(str(getattr(parsed, "bozo_exception", "") or "格式异常"))[:80]
            return SourceResult(source.id, source.name, error=f"Feed 解析失败：{reason}")
        return SourceResult(source.id, source.name, error="Feed 暂时没有条目")

    items: list[dict[str, Any]] = []
    for index, entry in enumerate(entries[:MAX_FEED_ENTRIES]):
        if len(items) >= source.max_items:
            break
        title = clean_title(entry.get("title"))
        if not title:
            continue
        canonical = _entry_link(entry, source)
        if not canonical:
            continue
        raw_link = entry.get("link") or canonical
        url = urljoin(source.homepage, raw_link)

        published = (
            struct_time_to_datetime(entry.get("published_parsed"))
            or struct_time_to_datetime(entry.get("updated_parsed"))
            or struct_time_to_datetime(entry.get("created_parsed"))
        )
        if published is None:
            published = now - timedelta(minutes=index)
        published = clamp_future(published, now)
        if published < cutoff:
            continue

        summary = _entry_summary(entry)
        combined = f"{title} {summary}"
        if source.ai_filter and not is_ai_related(combined):
            continue

        category = classify(title, summary, source.default_category, "rss")
        tags = extract_tags(title, summary, list(source.tags))
        language = detect_language(combined, source.language)
        heat, detail = rss_heat(published, now, window_hours, source.weight)
        author = clean_inline(entry.get("author"))[:80]
        refs = [{"source_id": source.id, "source_name": source.name, "url": url, "role": "primary"}]
        items.append(
            _base_item(
                source=source,
                title=title,
                summary=summary,
                url=url,
                canonical_url=canonical,
                published=published,
                author=author,
                category=category,
                tags=tags,
                heat=heat,
                heat_measured=False,
                heat_detail=detail,
                refs=refs,
                language=language,
            )
        )
    return SourceResult(source.id, source.name, items=items, fetched_count=len(items))


def _hn_item_from_hit(hit: dict[str, Any], source: Source, now: datetime, window_hours: int, cutoff: datetime) -> dict[str, Any] | None:
    title = clean_title(hit.get("title"))
    if not title:
        return None
    # Ask HN / Tell HN 是社区提问与自述观点，不是可核对的资讯，不进入情报流；
    # Show HN（项目发布）与带外部链接的讨论仍然保留。
    lowered = title.lower()
    if lowered.startswith("ask hn:") or lowered.startswith("tell hn:"):
        return None
    try:
        created_ts = int(hit.get("created_at_i") or 0)
    except (TypeError, ValueError):
        return None
    if created_ts <= 0:
        return None
    published = clamp_future(datetime.fromtimestamp(created_ts, tz=timezone.utc), now)
    if published < cutoff:
        return None
    points = int(hit.get("points") or 0)
    comments = int(hit.get("num_comments") or 0)
    object_id = str(hit.get("objectID") or "")
    if points < 1 or not object_id:
        return None

    discussion_url = f"https://news.ycombinator.com/item?id={object_id}"
    story_url_raw = hit.get("url") or ""
    story_url = canonicalize_url(story_url_raw, base="https://news.ycombinator.com/") if story_url_raw else None
    canonical = story_url or discussion_url
    url = story_url or discussion_url

    story_text = html_to_text(hit.get("story_text") or "", 500)
    summary = story_text or f"Hacker News 社区热议：{points} 个赞、{comments} 条评论。"
    language_text = f"{title} {story_text}"
    category = classify(title, story_text, source.default_category, "hackernews")
    tags = extract_tags(title, story_text)
    language = detect_language(language_text, "en")
    heat, detail = hn_heat(points, comments)
    detail = {**detail, "discussion_url": discussion_url}
    refs = [
        {
            "source_id": source.id,
            "source_name": source.name,
            "url": discussion_url,
            "role": "discussion" if story_url else "primary",
        }
    ]
    return _base_item(
        source=source,
        title=title,
        summary=summary,
        url=url,
        canonical_url=canonical,
        published=published,
        author=clean_inline(hit.get("author"))[:80],
        category=category,
        tags=tags,
        heat=heat,
        heat_measured=True,
        heat_detail=detail,
        refs=refs,
        language=language,
    )


async def fetch_hackernews(
    client: httpx.AsyncClient,
    source: Source,
    now: datetime,
    window_hours: int,
    cutoff: datetime,
) -> SourceResult:
    created_cutoff = int(cutoff.timestamp())

    async def fetch_one(query: str, min_points: int) -> tuple[list[dict[str, Any]], str | None]:
        params = {
            "query": query,
            "tags": "story",
            "numericFilters": f"created_at_i>{created_cutoff},points>{min_points}",
            "hitsPerPage": 20,
        }
        try:
            resp = await client.get(source.url, params=params)
            if resp.status_code >= 400:
                return [], f"HTTP {resp.status_code}"
            payload = resp.json()
            hits = payload.get("hits") if isinstance(payload, dict) else None
            return (hits if isinstance(hits, list) else []), None
        except (httpx.HTTPError, ValueError) as exc:
            return [], type(exc).__name__

    responses = await asyncio.gather(*(fetch_one(q, p) for q, p in HN_QUERIES))
    by_object: dict[str, dict[str, Any]] = {}
    by_url: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for hits, error in responses:
        if error:
            errors.append(error)
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            item = _hn_item_from_hit(hit, source, now, window_hours, cutoff)
            if item is None:
                continue
            object_id = str(hit.get("objectID"))
            if object_id in by_object:
                continue
            existing = by_url.get(item["canonical_url"])
            if existing is not None and existing["heat"] >= item["heat"]:
                continue
            if existing is not None:
                by_object.pop(str(existing["_hn_id"]), None)
            item["_hn_id"] = object_id
            by_object[object_id] = item
            by_url[item["canonical_url"]] = item

    items = sorted(by_object.values(), key=lambda x: (-x["heat"], x["published_at"]))[: source.max_items]
    for item in items:
        item.pop("_hn_id", None)
    error = None
    if errors:
        error = "部分查询失败：" + "、".join(sorted(set(errors)))[:120]
    return SourceResult(source.id, source.name, items=items, error=error, fetched_count=len(items))


def _github_extra_tags(repo: dict[str, Any]) -> list[str]:
    extra: list[str] = []
    for topic in (repo.get("topics") or [])[:6]:
        if not isinstance(topic, str):
            continue
        key = topic.strip().lower()
        label = _TOPIC_LABELS.get(key)
        if label and label not in extra:
            extra.append(label)
    language = clean_inline(repo.get("language") or "")
    if language and len(language) <= 18:
        extra.append(language)
    return extra[:4]


def _github_item_from_repo(repo: dict[str, Any], source: Source, now: datetime, cutoff: datetime) -> dict[str, Any] | None:
    full_name = clean_inline(repo.get("full_name") or "")
    html_url = repo.get("html_url") or ""
    if not full_name or not html_url:
        return None
    canonical = canonicalize_url(html_url)
    if not canonical:
        return None
    created_raw = repo.get("created_at") or ""
    try:
        created = datetime.fromisoformat(str(created_raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    created = clamp_future(created, now)
    if created < cutoff:
        return None
    stars = int(repo.get("stargazers_count") or 0)
    forks = int(repo.get("forks_count") or 0)
    open_issues = int(repo.get("open_issues_count") or 0)
    age_days = max((now - created).total_seconds() / 86400.0, 0.5)
    velocity = stars / age_days
    heat, detail = github_heat(stars, velocity)
    detail = {
        **detail,
        "forks": forks,
        "open_issues": open_issues,
        "language": clean_inline(repo.get("language") or ""),
        "created_at": str(created_raw),
        "pushed_at": repo.get("pushed_at"),
        "url": html_url,
    }
    description = html_to_text(repo.get("description") or "", 500)
    summary = description or "作者暂未填写项目简介，可打开仓库查看 README。"
    tags = extract_tags(full_name, description, _github_extra_tags(repo), limit=4)
    refs = [{"source_id": source.id, "source_name": source.name, "url": html_url, "role": "primary"}]
    return _base_item(
        source=source,
        title=full_name,
        summary=summary,
        url=html_url,
        canonical_url=canonical,
        published=created,
        author=clean_inline((repo.get("owner") or {}).get("login") or full_name.split("/")[0])[:80],
        category="open_source",
        tags=tags,
        heat=heat,
        heat_measured=True,
        heat_detail=detail,
        refs=refs,
        language="en",
    )


async def fetch_github(
    client: httpx.AsyncClient,
    source: Source,
    now: datetime,
    cutoff: datetime,
    github_token: str | None = None,
) -> SourceResult:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"
    date_str = cutoff.strftime("%Y-%m-%d")

    async def fetch_topic(topic: str) -> tuple[list[dict[str, Any]], str | None]:
        params = {
            "q": f"{topic} created:>{date_str} stars:>8",
            "sort": "stars",
            "order": "desc",
            "per_page": 30,
        }
        try:
            resp = await client.get(source.url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            return [], type(exc).__name__
        if resp.status_code in (403, 429):
            reset = resp.headers.get("X-RateLimit-Reset")
            hint = "GitHub API 速率受限，稍后自动重试；可设置 GITHUB_TOKEN 提高额度"
            if reset:
                hint += f"（重置时间戳 {reset}）"
            return [], hint
        if resp.status_code == 422:
            return [], "GitHub 搜索查询被拒绝（HTTP 422）"
        if resp.status_code >= 400:
            return [], f"HTTP {resp.status_code}"
        try:
            payload = resp.json()
        except ValueError:
            return [], "返回内容不是有效 JSON"
        repos = payload.get("items") if isinstance(payload, dict) else None
        return (repos if isinstance(repos, list) else []), None

    responses = await asyncio.gather(*(fetch_topic(topic) for topic in GITHUB_TOPICS))
    by_repo: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for repos, error in responses:
        if error:
            errors.append(error)
        for repo in repos:
            if not isinstance(repo, dict):
                continue
            item = _github_item_from_repo(repo, source, now, cutoff)
            if item is None:
                continue
            key = item["canonical_url"]
            if key not in by_repo or item["heat"] > by_repo[key]["heat"]:
                by_repo[key] = item

    items = sorted(by_repo.values(), key=lambda x: (-x["heat"], x["published_at"]))[: source.max_items]
    error = None
    if errors:
        error = "部分查询失败：" + "、".join(sorted(set(errors)))[:220]
    return SourceResult(source.id, source.name, items=items, error=error, fetched_count=len(items))


def _friendly_error(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "请求超时（超过 25 秒）"
    if isinstance(exc, httpx.ConnectError):
        return "网络连接失败，请检查网络或代理"
    if isinstance(exc, httpx.TooManyRedirects):
        return "重定向次数过多"
    if isinstance(exc, httpx.HTTPError):
        return f"网络请求异常：{type(exc).__name__}"
    return f"抓取异常：{type(exc).__name__}"


async def fetch_all_sources(
    settings: dict[str, Any],
    now: datetime,
    *,
    skip_ids: set[str] | None = None,
    github_token: str | None = None,
) -> list[SourceResult]:
    """并发抓取全部信源（并发上限 4，单信源超时 25 秒）；单个信源失败不影响其他信源。"""
    skip_ids = skip_ids or set()
    window_days = int(settings["fetch_window_days"])
    window_hours = window_days * 24
    cutoff = now - timedelta(days=window_days)
    token = github_token or os.environ.get("GITHUB_TOKEN") or os.environ.get("PEEK_GITHUB_TOKEN")
    semaphore = asyncio.Semaphore(4)
    limits = httpx.Limits(max_connections=14, max_keepalive_connections=8)
    timeout = httpx.Timeout(25.0, connect=8.0)

    async with httpx.AsyncClient(
        timeout=timeout,
        limits=limits,
        follow_redirects=True,
        headers=DEFAULT_HEADERS,
    ) as client:

        async def run_one(source: Source) -> SourceResult:
            if source.id in skip_ids:
                return SourceResult(source.id, source.name, skipped=True)
            started = time.perf_counter()
            try:
                async with semaphore:
                    if source.kind == "rss":
                        result = await fetch_rss(client, source, now, window_hours, cutoff)
                    elif source.kind == "hackernews":
                        result = await fetch_hackernews(client, source, now, window_hours, cutoff)
                    elif source.kind == "github":
                        result = await fetch_github(client, source, now, cutoff, token)
                    else:
                        result = SourceResult(source.id, source.name, error=f"未知信源类型：{source.kind}")
            except Exception as exc:  # noqa: BLE001 - 单信源失败必须隔离
                logger.warning("信源 %s 抓取失败: %r", source.id, exc)
                result = SourceResult(source.id, source.name, error=_friendly_error(exc))
            result.latency_ms = int((time.perf_counter() - started) * 1000)
            return result

        return await asyncio.gather(*(run_one(source) for source in SOURCES))