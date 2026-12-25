"""公开信源抓取测试：RSS/Atom 解析、Hacker News、GitHub 与聚合容错（全部使用 MockTransport，不联网）。"""

from __future__ import annotations

import asyncio
import copy
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import httpx

from peek import ingest
from peek.catalog import CATEGORIES, SOURCES, SOURCE_MAP, Source
from peek.ingest import SourceResult
from peek.textutil import github_heat, hn_heat

NOW = datetime(2026, 12, 23, 0, 0, 0, tzinfo=timezone.utc)


def make_client(handler) -> httpx.AsyncClient:
    # 与 fetch_all_sources 构造的客户端保持一致：携带统一的 User-Agent 与 Accept
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), headers=ingest.DEFAULT_HEADERS)


def rss_xml(body: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel><title>测试源</title>'
        f"{body}"
        "</channel></rss>"
    ).encode("utf-8")


RSS_BODY = """
<item>
  <title>OpenAI launches new reasoning model for developers</title>
  <link>https://example.com/news/model?utm_source=rss&amp;id=7</link>
  <description><![CDATA[<p>Hello <b>AI</b> world &amp; friends.</p><script>alert(1)</script>]]></description>
  <pubDate>Tue, 22 Dec 2026 12:00:00 GMT</pubDate>
  <author>Jane Doe</author>
</item>
<item>
  <title>An old story outside the window</title>
  <link>https://example.com/news/old</link>
  <description>Old AI news.</description>
  <pubDate>Mon, 01 Dec 2026 00:00:00 GMT</pubDate>
</item>
<item>
  <title>A story without a publish date</title>
  <link>https://example.com/news/undated</link>
  <description>Large language model notes.</description>
</item>
<item>
  <title></title>
  <link>https://example.com/news/empty-title</link>
</item>
<item>
  <title>普通科技新闻：新款手机发布</title>
  <link>https://example.com/news/phone</link>
  <description>Nothing about machine intelligence here.</description>
  <pubDate>Tue, 22 Dec 2026 13:00:00 GMT</pubDate>
</item>
"""


class CatalogTests(unittest.TestCase):
    def test_catalog_integrity(self):
        self.assertEqual(len(SOURCES), 16)
        ids = [source.id for source in SOURCES]
        self.assertEqual(len(ids), len(set(ids)))
        for source in SOURCES:
            self.assertIn(source.kind, {"rss", "hackernews", "github"})
            self.assertIn(source.default_category, CATEGORIES)
            self.assertTrue(source.url.startswith("https://"))
            self.assertTrue(source.homepage.startswith("https://"))
            self.assertTrue(source.name)
            self.assertGreater(source.weight, 0.5)
            self.assertGreater(source.max_items, 0)


class HelperParsingTests(unittest.TestCase):
    def test_entry_link_prefers_alternate_relative_and_id(self):
        source = Source("s", "S", "rss", "https://example.com/feed", "model", "https://example.com/blog/", "测试信源")
        self.assertEqual(ingest._entry_link({"link": "/post/1?utm_source=x"}, source), "https://example.com/post/1")
        self.assertEqual(
            ingest._entry_link({"links": [{"rel": "self", "href": "https://wrong.example/x"}, {"rel": "alternate", "href": "https://example.com/a"}]}, source),
            "https://example.com/a",
        )
        self.assertEqual(ingest._entry_link({"id": "https://example.com/guid-1"}, source), "https://example.com/guid-1")
        self.assertIsNone(ingest._entry_link({}, source))
        self.assertIsNone(ingest._entry_link({"link": "javascript:alert(1)"}, source))

    def test_entry_summary_uses_html_content_and_content_list(self):
        self.assertEqual(ingest._entry_summary({"summary": "<p>A &amp; B</p><script>x()</script>"}), "A & B")
        self.assertEqual(ingest._entry_summary({"content": [{"value": "<b>Rich</b> content"}]}), "Rich content")
        self.assertEqual(ingest._entry_summary({}), "")

    def test_friendly_error_messages(self):
        self.assertEqual(ingest._friendly_error(httpx.TimeoutException("t")), "请求超时（超过 25 秒）")
        self.assertEqual(ingest._friendly_error(httpx.ConnectError("c")), "网络连接失败，请检查网络或代理")
        self.assertEqual(ingest._friendly_error(httpx.TooManyRedirects("r")), "重定向次数过多")
        self.assertEqual(ingest._friendly_error(httpx.HTTPError("h")), "网络请求异常：HTTPError")
        self.assertEqual(ingest._friendly_error(ValueError("v")), "抓取异常：ValueError")


class RssFetchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.source = SOURCE_MAP["openai"]
        self.cutoff = NOW - timedelta(days=7)
        self.requests: list[httpx.Request] = []

    def handler_for(self, content: bytes, status: int = 200):
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return httpx.Response(status, content=content, headers={"content-type": "application/xml"})

        return handler

    async def test_parses_entries_filters_window_and_cleans_content(self):
        async with make_client(self.handler_for(rss_xml(RSS_BODY))) as client:
            result = await ingest.fetch_rss(client, self.source, NOW, 168, self.cutoff)
        self.assertIsNone(result.error)
        self.assertEqual(result.source_id, "openai")
        self.assertEqual(result.fetched_count, 3)  # 新文章 + 无日期文章 + 普通科技新闻（openai 信源不做 AI 过滤）
        titles = [item["title"] for item in result.items]
        self.assertEqual(titles[0], "OpenAI launches new reasoning model for developers")
        self.assertNotIn("An old story outside the window", titles)
        first = result.items[0]
        self.assertEqual(first["url"], "https://example.com/news/model?utm_source=rss&id=7")
        self.assertEqual(first["canonical_url"], "https://example.com/news/model?id=7")
        self.assertEqual(first["summary"], "Hello AI world & friends.")
        self.assertEqual(first["author"], "Jane Doe")
        self.assertEqual(first["published_at"], "2026-12-22T12:00:00Z")
        self.assertEqual(first["source_id"], "openai")
        self.assertEqual(first["source_kind"], "rss")
        self.assertFalse(first["heat_measured"])
        self.assertTrue(first["refs"][0]["url"].endswith("id=7"))
        self.assertEqual(first["language"], "en")
        self.assertTrue(0 < first["heat"] <= 100)
        # 无日期文章以 now - 原始条目序号（第 3 条，index=2）分钟兜底
        undated = result.items[1]
        self.assertEqual(undated["title"], "A story without a publish date")
        self.assertEqual(undated["published_at"], "2026-12-22T23:58:00Z")
        self.assertLessEqual(undated["published_at"], "2026-12-23T00:00:00+00:00")
        self.assertEqual(self.requests[0].headers["user-agent"], ingest.USER_AGENT)

    async def test_ai_filter_source_drops_unrelated_entries(self):
        source = SOURCE_MAP["simonw"]
        async with make_client(self.handler_for(rss_xml(RSS_BODY))) as client:
            result = await ingest.fetch_rss(client, source, NOW, 168, self.cutoff)
        self.assertIsNone(result.error)
        titles = [item["title"] for item in result.items]
        self.assertNotIn("普通科技新闻：新款手机发布", titles)
        self.assertIn("OpenAI launches new reasoning model for developers", titles)
        self.assertEqual(result.fetched_count, len(result.items))

    async def test_http_error(self):
        async with make_client(self.handler_for(b"oops", status=503)) as client:
            result = await ingest.fetch_rss(client, self.source, NOW, 168, self.cutoff)
        self.assertEqual(result.error, "HTTP 503")
        self.assertEqual(result.items, [])

    async def test_invalid_and_empty_feed(self):
        async with make_client(self.handler_for(b"this is definitely not xml")) as client:
            broken = await ingest.fetch_rss(client, self.source, NOW, 168, self.cutoff)
        self.assertTrue(broken.error and broken.error.startswith("Feed 解析失败"))
        empty_xml = b"<?xml version='1.0'?><rss version='2.0'><channel><title>Empty</title></channel></rss>"
        async with make_client(self.handler_for(empty_xml)) as client:
            empty = await ingest.fetch_rss(client, self.source, NOW, 168, self.cutoff)
        self.assertEqual(empty.error, "Feed 暂时没有条目")
        self.assertEqual(empty.items, [])

    async def test_oversized_feed_is_skipped(self):
        oversized = b"x" * (ingest.MAX_FEED_BYTES + 1)
        async with make_client(self.handler_for(oversized)) as client:
            result = await ingest.fetch_rss(client, self.source, NOW, 168, self.cutoff)
        self.assertEqual(result.error, "Feed 文件超过 8 MB，已跳过")
        self.assertEqual(result.items, [])


class HackerNewsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.source = SOURCE_MAP["hackernews"]
        self.cutoff = NOW - timedelta(days=7)

    def hit(self, object_id: str, title: str, *, url: str | None = "https://example.com/story", points: int = 10, comments: int = 2, hours_ago: float = 2, **extra):
        created = int((NOW - timedelta(hours=hours_ago)).timestamp())
        data = {
            "objectID": object_id,
            "title": title,
            "url": url,
            "points": points,
            "num_comments": comments,
            "created_at_i": created,
            "author": "tester",
        }
        data.update(extra)
        return data

    def test_item_from_hit_rules_and_heat_formula(self):
        base = self.hit("634", "A new open source LLM tool", url="https://example.com/post?utm_source=hn", points=634, comments=418, story_text="<p>Some <b>AI</b> details</p>")
        item = ingest._hn_item_from_hit(base, self.source, NOW, 168, self.cutoff)
        self.assertIsNotNone(item)
        self.assertEqual(item["heat"], hn_heat(634, 418)[0])
        self.assertEqual(item["heat"], 75.2)
        self.assertTrue(item["heat_measured"])
        self.assertEqual(item["canonical_url"], "https://example.com/post")
        self.assertEqual(item["url"], "https://example.com/post")
        self.assertEqual(item["refs"], [{"source_id": "hackernews", "source_name": self.source.name, "url": "https://news.ycombinator.com/item?id=634", "role": "discussion"}])
        self.assertEqual(item["summary"], "Some AI details")
        self.assertEqual(item["heat_detail"]["discussion_url"], "https://news.ycombinator.com/item?id=634")
        self.assertIn(item["category"], CATEGORIES)  # 标题含 LLM，关键词分类会覆盖默认行业归类

        # 没有外链的讨论帖：原文即 HN 讨论页，role=primary
        ask = ingest._hn_item_from_hit(self.hit("1", "Show HN: My local LLM app", url=None, points=50, comments=20), self.source, NOW, 168, self.cutoff)
        self.assertEqual(ask["url"], "https://news.ycombinator.com/item?id=1")
        self.assertEqual(ask["canonical_url"], ask["url"])
        self.assertEqual(ask["refs"][0]["role"], "primary")
        self.assertIn("Hacker News 社区热议：50 个赞、20 条评论", ask["summary"])

        # Ask HN / Tell HN 不算可核对资讯，直接丢弃
        self.assertIsNone(ingest._hn_item_from_hit(self.hit("2", "Ask HN: Which model should I use?"), self.source, NOW, 168, self.cutoff))
        self.assertIsNone(ingest._hn_item_from_hit(self.hit("3", "Tell HN: My thoughts on GPT"), self.source, NOW, 168, self.cutoff))
        # Show HN 保留
        self.assertIsNotNone(ingest._hn_item_from_hit(self.hit("4", "Show HN: A small agent"), self.source, NOW, 168, self.cutoff))
        # 零赞、无对象 ID、超出时间窗、非法时间都丢弃
        self.assertIsNone(ingest._hn_item_from_hit(self.hit("5", "No points yet", points=0), self.source, NOW, 168, self.cutoff))
        self.assertIsNone(ingest._hn_item_from_hit(self.hit("", "No id"), self.source, NOW, 168, self.cutoff))
        self.assertIsNone(ingest._hn_item_from_hit(self.hit("6", "Too old", hours_ago=24 * 10), self.source, NOW, 168, self.cutoff))
        self.assertIsNone(ingest._hn_item_from_hit({"objectID": "7", "title": "Bad time", "created_at_i": "abc", "points": 9}, self.source, NOW, 168, self.cutoff))
        self.assertIsNone(ingest._hn_item_from_hit(self.hit("8", "   "), self.source, NOW, 168, self.cutoff))

    async def test_fetch_hackernews_dedupes_by_id_and_canonical_url(self):
        def handler(request: httpx.Request) -> httpx.Response:
            query = request.url.params.get("query")
            self.assertIn("numericFilters", request.url.params)
            if query == "AI":
                hits = [
                    self.hit("1", "Show HN: Open source agent framework", url="https://github.com/demo/agent", points=634, comments=418),
                    self.hit("2", "Ask HN: Which agent is best?", points=900, comments=500),
                    self.hit("3", "Tell HN: My agent stack", points=800, comments=300),
                    self.hit("4", "Zero points story", points=0, comments=0),
                ]
            elif query == "LLM":
                hits = [
                    self.hit("1", "Show HN: Open source agent framework", url="https://github.com/demo/agent", points=634, comments=418),
                    # 同一讨论被不同查询命中，or 同一篇文章获得更高热度：按热度高者保留
                    self.hit("5", "Show HN: Open source agent framework", url="https://github.com/demo/agent?utm_source=hn", points=800, comments=500),
                ]
            elif query == "OpenAI":
                hits = [self.hit("6", "OpenAI ships new tool", url="https://openai.com/news/tool", points=30, comments=10)]
            else:  # Claude
                hits = [self.hit("7", "Claude Code gets an update", url="https://example.com/claude-code", points=90, comments=20)]
            return httpx.Response(200, json={"hits": hits})

        async with make_client(handler) as client:
            result = await ingest.fetch_hackernews(client, self.source, NOW, 168, self.cutoff)
        self.assertIsNone(result.error)
        self.assertEqual(result.fetched_count, 3)
        self.assertEqual(result.items[0]["title"], "Show HN: Open source agent framework")
        self.assertEqual(result.items[0]["refs"][0]["url"], "https://news.ycombinator.com/item?id=5")
        self.assertEqual(result.items[0]["canonical_url"], "https://github.com/demo/agent")
        heats = [item["heat"] for item in result.items]
        self.assertEqual(heats, sorted(heats, reverse=True))
        self.assertEqual([item["title"] for item in result.items][1:], ["Claude Code gets an update", "OpenAI ships new tool"])

    async def test_fetch_hackernews_partial_failure(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.params.get("query") == "Claude":
                return httpx.Response(503, text="unavailable")
            if request.url.params.get("query") == "OpenAI":
                raise httpx.ConnectError("no route")
            return httpx.Response(200, json={"hits": [self.hit("10", "LLM story from AI query", points=20, comments=3)]})

        async with make_client(handler) as client:
            result = await ingest.fetch_hackernews(client, self.source, NOW, 168, self.cutoff)
        self.assertIsNotNone(result.error)
        self.assertIn("部分查询失败", result.error)
        self.assertIn("HTTP 503", result.error)
        self.assertIn("ConnectError", result.error)
        self.assertEqual(len(result.items), 1)  # 其他查询仍可用
        self.assertEqual(result.fetched_count, 1)


class GitHubFetchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.source = SOURCE_MAP["github_trending"]
        self.cutoff = NOW - timedelta(days=7)
        self.requests: list[httpx.Request] = []

    def repo(self, full_name: str, *, url: str | None = None, stars: int = 1200, days_old: float = 3.0, description: str | None = "<p>An AI <b>agent</b> toolkit</p>", topics: list[str] | None = None, language: str | None = "Python", forks: int = 80, issues: int = 7):
        created = NOW - timedelta(days=days_old)
        return {
            "full_name": full_name,
            "html_url": url or f"https://github.com/{full_name}",
            "description": description,
            "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "pushed_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stargazers_count": stars,
            "forks_count": forks,
            "open_issues_count": issues,
            "language": language,
            "topics": topics if topics is not None else ["llm", "ai-agent", "mcp", "unknown-topic"],
            "owner": {"login": full_name.split("/")[0]},
        }

    def test_item_from_repo_fields_and_filters(self):
        raw = self.repo("demo/agent-kit")
        item = ingest._github_item_from_repo(raw, self.source, NOW, self.cutoff)
        self.assertIsNotNone(item)
        self.assertEqual(item["title"], "demo/agent-kit")
        self.assertEqual(item["category"], "open_source")
        self.assertEqual(item["author"], "demo")
        self.assertEqual(item["summary"], "An AI agent toolkit")
        self.assertEqual(item["url"], "https://github.com/demo/agent-kit")
        self.assertTrue(item["heat_measured"])
        velocity = 1200 / 3.0
        self.assertEqual(item["heat"], github_heat(1200, velocity)[0])
        self.assertEqual(item["refs"][0]["role"], "primary")
        self.assertIn("LLM", item["tags"])
        self.assertIn("Agent", item["tags"])
        self.assertIn("MCP", item["tags"])
        self.assertIn("Python", item["tags"])
        self.assertNotIn("unknown-topic", item["tags"])
        self.assertEqual(item["heat_detail"]["forks"], 80)
        self.assertEqual(item["heat_detail"]["open_issues"], 7)
        self.assertEqual(item["language"], "en")

        no_desc = ingest._github_item_from_repo(self.repo("demo/no-desc", description=None, language=None, topics=[]), self.source, NOW, self.cutoff)
        self.assertEqual(no_desc["summary"], "作者暂未填写项目简介，可打开仓库查看 README。")

        old = ingest._github_item_from_repo(self.repo("demo/old", days_old=30), self.source, NOW, self.cutoff)
        self.assertIsNone(old)
        self.assertIsNone(ingest._github_item_from_repo({"full_name": "x/y"}, self.source, NOW, self.cutoff))
        self.assertIsNone(ingest._github_item_from_repo(self.repo("demo/bad-date") | {"created_at": "not-a-date"}, self.source, NOW, self.cutoff))

    async def test_fetch_github_dedupes_and_sends_auth_header(self):
        seen_queries: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            seen_queries.append(request.url.params.get("q", ""))
            self.assertEqual(request.headers.get("authorization"), "Bearer test-token")
            self.assertEqual(request.url.params.get("sort"), "stars")
            if "topic:llm" in request.url.params["q"]:
                repos = [self.repo("demo/agent-kit", stars=1200), self.repo("demo/old", days_old=30)]
            elif "topic:ai-agent" in request.url.params["q"]:
                # 同一个仓库的较低热度版本与高热度版本同时出现
                repos = [self.repo("demo/agent-kit", stars=900), self.repo("demo/rag-notes", stars=300, days_old=1.0, topics=["rag"], language=None, description=None)]
            else:
                repos = [{"bad": "entry"}, self.repo("demo/agent-kit", url="https://github.com/demo/agent-kit/", stars=500)]
            return httpx.Response(200, json={"items": repos})

        async with make_client(handler) as client:
            result = await ingest.fetch_github(client, self.source, NOW, self.cutoff, github_token="test-token")
        self.assertIsNone(result.error)
        self.assertEqual(len(seen_queries), 3)
        self.assertEqual(result.fetched_count, 2)
        self.assertEqual(result.items[0]["title"], "demo/agent-kit")
        self.assertEqual(result.items[0]["heat"], github_heat(1200, 1200 / 3.0)[0])
        self.assertEqual(result.items[1]["title"], "demo/rag-notes")
        self.assertEqual(result.items[1]["summary"], "作者暂未填写项目简介，可打开仓库查看 README。")
        self.assertIn("RAG", result.items[1]["tags"])
        cutoff_str = self.cutoff.strftime("%Y-%m-%d")
        self.assertTrue(all(f"created:>{cutoff_str}" in q for q in seen_queries))

    async def test_fetch_github_rate_limit_and_partial_errors(self):
        def handler(request: httpx.Request) -> httpx.Response:
            q = request.url.params["q"]
            if "topic:llm" in q:
                return httpx.Response(403, headers={"X-RateLimit-Reset": "1790000000"}, json={"message": "rate limited"})
            if "topic:ai-agent" in q:
                return httpx.Response(422, json={"message": "validation failed"})
            return httpx.Response(200, json={"items": [self.repo("demo/ok", stars=200, days_old=2.0)]})

        async with make_client(handler) as client:
            result = await ingest.fetch_github(client, self.source, NOW, self.cutoff)
        self.assertIn("部分查询失败", result.error)
        self.assertIn("GitHub API 速率受限", result.error)
        self.assertIn("1790000000", result.error)
        self.assertIn("HTTP 422", result.error)
        self.assertEqual([item["title"] for item in result.items], ["demo/ok"])
        self.assertEqual(result.fetched_count, 1)

    async def test_fetch_github_all_failed(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("slow", request=request)

        async with make_client(handler) as client:
            result = await ingest.fetch_github(client, self.source, NOW, self.cutoff)
        self.assertIn("部分查询失败", result.error)
        self.assertIn("TimeoutException", result.error)
        self.assertEqual(result.items, [])


class FetchAllSourcesTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrency_layer_success_skip_token_and_error_isolation(self):
        calls: dict[str, int] = {"rss": 0, "hn": 0, "gh": 0}
        received_token: list[str | None] = []

        async def fake_rss(client, source, now, window_hours, cutoff):
            calls["rss"] += 1
            if source.id == "openai":
                raise RuntimeError("boom")
            return SourceResult(source.id, source.name, items=[], error=None, fetched_count=0, latency_ms=5)

        async def fake_hn(client, source, now, window_hours, cutoff):
            calls["hn"] += 1
            return SourceResult(source.id, source.name, items=[], error=None, fetched_count=0)

        async def fake_gh(client, source, now, cutoff, github_token=None):
            calls["gh"] += 1
            received_token.append(github_token)
            return SourceResult(source.id, source.name, items=[], error=None, fetched_count=0)

        settings = {"fetch_window_days": 3, "default_window": "72h", "auto_refresh_minutes": 60}
        with patch.object(ingest, "fetch_rss", new=AsyncMock(side_effect=fake_rss)), patch.object(
            ingest, "fetch_hackernews", new=AsyncMock(side_effect=fake_hn)
        ), patch.object(ingest, "fetch_github", new=AsyncMock(side_effect=fake_gh)):
            results = await ingest.fetch_all_sources(settings, NOW, skip_ids={"github_trending"}, github_token="tok-123")
            first_calls = dict(calls)
            second = await ingest.fetch_all_sources(settings, NOW, skip_ids={"openai", "hackernews", "github_trending"})

        self.assertEqual(len(results), 16)
        by_id = {r.source_id: r for r in results}
        self.assertTrue(by_id["github_trending"].skipped)
        self.assertIsNone(by_id["github_trending"].error)
        self.assertEqual(by_id["openai"].error, "抓取异常：RuntimeError")
        self.assertTrue(by_id["openai"].latency_ms >= 0)
        self.assertEqual(first_calls["gh"], 0)  # 被跳过时不会调用抓取器
        self.assertEqual(first_calls["rss"], 14)
        self.assertEqual(first_calls["hn"], 1)
        self.assertEqual(sum(1 for r in results if r.error is None and not r.skipped), 14)  # 16 - 1 跳过 - 1 异常 = 14

        # 第二次跳过 OpenAI、HN、GitHub：只调用 13 个 RSS 源，累计 27 次
        self.assertEqual(calls["rss"], 27)
        self.assertEqual(calls["hn"], 1)
        self.assertEqual(sum(1 for r in second if r.skipped), 3)

    async def test_github_token_falls_back_to_environment(self):
        received_token: list[str | None] = []

        async def fake_rss(client, source, now, window_hours, cutoff):
            return SourceResult(source.id, source.name, items=[])

        async def fake_hn(client, source, now, window_hours, cutoff):
            return SourceResult(source.id, source.name, items=[])

        async def fake_gh(client, source, now, cutoff, github_token=None):
            received_token.append(github_token)
            return SourceResult(source.id, source.name, items=[])

        settings = {"fetch_window_days": 7}
        with patch.dict("os.environ", {"GITHUB_TOKEN": "env-token"}, clear=False), patch.object(
            ingest, "fetch_rss", new=AsyncMock(side_effect=fake_rss)
        ), patch.object(ingest, "fetch_hackernews", new=AsyncMock(side_effect=fake_hn)), patch.object(
            ingest, "fetch_github", new=AsyncMock(side_effect=fake_gh)
        ):
            await ingest.fetch_all_sources(settings, NOW)
        # fetch_all_sources 内部读取一次环境变量，arg 优先；这里验证环境变量被传入
        self.assertEqual(received_token, ["env-token"])

    async def test_fetch_all_sources_is_bounded_by_timeout(self):
        # 只验证信号量上限配置可被构造：并发执行 16 个协程不应死锁
        started = time.perf_counter()

        async def fake_rss(client, source, now, window_hours, cutoff):
            await asyncio.sleep(0)
            return SourceResult(source.id, source.name, items=[])

        async def fake_hn(client, source, now, window_hours, cutoff):
            await asyncio.sleep(0)
            return SourceResult(source.id, source.name, items=[])

        async def fake_gh(client, source, now, cutoff, github_token=None):
            await asyncio.sleep(0)
            return SourceResult(source.id, source.name, items=[])

        with patch.object(ingest, "fetch_rss", new=AsyncMock(side_effect=fake_rss)), patch.object(
            ingest, "fetch_hackernews", new=AsyncMock(side_effect=fake_hn)
        ), patch.object(ingest, "fetch_github", new=AsyncMock(side_effect=fake_gh)):
            results = await ingest.fetch_all_sources({"fetch_window_days": 7}, NOW)
        self.assertEqual(len(results), 16)
        self.assertLess(time.perf_counter() - started, 5.0)


if __name__ == "__main__":
    unittest.main()
