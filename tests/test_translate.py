"""中文译制测试：语言判断、摘要清洗、专有名词纠正、接口回退与后台队列。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import httpx

from peek.db import Database
from peek.translate import (
    TranslationError,
    TranslationManager,
    TranslationProvider,
    fallback_overview,
    is_chinese_text,
    next_retry_delay,
    postprocess_translation,
    prepare_summary_source,
    prepare_title_source,
    shorten_overview,
    shorten_title,
)
from tests.helpers import make_item


class TextHelpersTests(unittest.TestCase):
    def test_chinese_detection_handles_mixed_text_and_japanese(self):
        self.assertTrue(is_chinese_text("OpenAI 发布新一代推理模型"))
        self.assertTrue(is_chinese_text("Hacker News 社区热议：2155 个赞、535 条评论。"))
        self.assertFalse(is_chinese_text("OpenAI launches a new reasoning model"))
        self.assertFalse(is_chinese_text("最新のAIモデルが公開されました"))
        self.assertFalse(is_chinese_text(""))
        self.assertFalse(is_chinese_text("GPT-5"))

    def test_prepare_title_source_strips_html_urls_and_limits_length(self):
        source = prepare_title_source("<b>OpenAI</b> launches model https://example.com/a")
        self.assertEqual(source, "OpenAI launches model")
        long_title = "A very long headline " + "word " * 100
        prepared = prepare_title_source(long_title)
        self.assertLessEqual(len(prepared), 280)

    def test_prepare_summary_source_distinguishes_chinese_english_and_url_only(self):
        self.assertEqual(prepare_summary_source("https://example.com/only-link"), (None, False))
        self.assertEqual(prepare_summary_source("See also https://example.com/x"), (None, False))
        self.assertEqual(prepare_summary_source("点击查看原文>"), (None, False))
        self.assertEqual(prepare_summary_source("Read more"), (None, False))
        self.assertEqual(prepare_summary_source("")[0], None)
        chinese, already = prepare_summary_source("这是一段中文摘要，保留原样。https://example.com/a")
        self.assertTrue(already)
        self.assertEqual(chinese, "这是一段中文摘要，保留原样。")
        english, already = prepare_summary_source("First sentence about AI. " + "More detail. " * 80)
        self.assertFalse(already)
        self.assertLessEqual(len(english), 460)
        self.assertIsNotNone(english)

    def test_postprocess_translation_fixes_glossary_and_punctuation(self):
        cleaned = postprocess_translation("使用拥抱脸 和 克劳德 模型 ， 很不错 。")
        self.assertIn("使用 Hugging Face", cleaned)
        self.assertIn("Claude 模型", cleaned)
        self.assertIn("，", cleaned)
        self.assertNotIn(" ， ", cleaned)
        self.assertNotIn("拥抱脸", cleaned)
        self.assertNotIn("  ", cleaned)
        # 常见专有名词纠正
        self.assertEqual(postprocess_translation("通过朗图和朗链构建"), "通过 LangGraph 和 LangChain 构建")
        self.assertEqual(postprocess_translation("米斯特拉尔发布新模型"), "Mistral 发布新模型")
        self.assertEqual(postprocess_translation("这是代理工程的现状"), "这是智能体工程的现状")

    def test_shorten_overview_prefers_sentence_boundary_and_respects_limit(self):
        text = "第一句介绍模型。" + "第二句补充细节。" * 40
        shortened = shorten_overview(text, limit=60)
        self.assertLessEqual(len(shortened), 60)
        self.assertTrue(shortened.endswith("。"))
        self.assertTrue(shorten_title("很短", limit=20) == "很短")

    def test_retry_delay_grows_exponentially_and_is_capped(self):
        self.assertEqual(next_retry_delay(5.0), 10.0)
        self.assertEqual(next_retry_delay(160.0), 300.0)
        self.assertEqual(next_retry_delay(300.0), 300.0)
        self.assertEqual(next_retry_delay(0.0), 5.0)

    def test_fallback_overview_uses_source_kind_without_inventing_facts(self):
        hn = fallback_overview({"source_kind": "hackernews", "source_name": "Hacker News"}, "本地大模型讨论")
        self.assertIn("Hacker News 社区正在热议", hn)
        self.assertIn("本地大模型讨论", hn)
        github = fallback_overview({"source_kind": "github", "source_name": "GitHub"}, "owner/repo")
        self.assertIn("GitHub 开源项目", github)
        rss = fallback_overview({"source_kind": "rss", "source_name": "The Verge · AI"}, "新模型发布")
        self.assertIn("The Verge · AI", rss)


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_volcengine_success_sends_expected_payload(self):
        seen: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append({"url": str(request.url), "body": json.loads(request.content)})
            return httpx.Response(
                200,
                json={"translation": "你好，世界", "detected_language": "en", "base_resp": {"status_code": 0}},
            )

        provider = TranslationProvider(transport=httpx.MockTransport(handler))
        try:
            translated, name = await provider.translate("Hello world")
        finally:
            await provider.aclose()
        self.assertEqual((translated, name), ("你好，世界", "volcengine"))
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0]["url"].startswith("https://translate.volcengine.com/crx/translate/v1/"))
        self.assertEqual(seen[0]["body"], {"target_language": "zh", "text": "Hello world"})

    async def test_volcengine_retries_once_before_succeeding(self):
        attempts: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            attempts.append(str(request.url))
            if len(attempts) == 1:
                return httpx.Response(503, json={"message": "busy"})
            return httpx.Response(200, json={"translation": "你好，世界", "base_resp": {"status_code": 0}})

        provider = TranslationProvider(transport=httpx.MockTransport(handler))
        try:
            translated, name = await provider.translate("Hello world")
        finally:
            await provider.aclose()
        self.assertEqual((translated, name), ("你好，世界", "volcengine"))
        self.assertEqual(len(attempts), 2)
        self.assertTrue(all("translate.volcengine.com" in url for url in attempts))

    async def test_falls_back_to_mymemory_when_volcengine_fails(self):
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(str(request.url))
            if "translate.volcengine.com" in str(request.url):
                return httpx.Response(503, json={"message": "busy"})
            return httpx.Response(
                200,
                json={
                    "responseStatus": 200,
                    "quotaFinished": False,
                    "responseData": {"translatedText": "你好，世界"},
                },
            )

        provider = TranslationProvider(transport=httpx.MockTransport(handler))
        try:
            translated, name = await provider.translate("Hello world")
        finally:
            await provider.aclose()
        self.assertEqual((translated, name), ("你好，世界", "mymemory"))
        # 火山重试一次，再回退 MyMemory
        self.assertEqual(len(calls), 3)
        self.assertIn("langpair=en%7Czh-CN", calls[2])
        self.assertIn("q=Hello+world", calls[2])

    async def test_both_providers_failing_raises_translation_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if "translate.volcengine.com" in str(request.url):
                return httpx.Response(200, json={"translation": "", "base_resp": {"status_code": 500}})
            return httpx.Response(200, json={"responseStatus": 403, "responseData": {"translatedText": ""}})

        provider = TranslationProvider(transport=httpx.MockTransport(handler))
        try:
            with self.assertRaises(TranslationError) as ctx:
                await provider.translate("Hello world")
        finally:
            await provider.aclose()
        message = str(ctx.exception)
        self.assertIn("火山翻译", message)
        self.assertIn("MyMemory", message)

    async def test_malformed_mymemory_payload_becomes_translation_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if "translate.volcengine.com" in str(request.url):
                return httpx.Response(503, json={"message": "busy"})
            return httpx.Response(200, json=["unexpected", "shape"])

        provider = TranslationProvider(transport=httpx.MockTransport(handler))
        try:
            with self.assertRaises(TranslationError) as ctx:
                await provider.translate("Hello world")
        finally:
            await provider.aclose()
        self.assertIn("MyMemory", str(ctx.exception))

    async def test_mymemory_quota_warning_is_treated_as_failure(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if "translate.volcengine.com" in str(request.url):
                raise httpx.ConnectError("blocked", request=request)
            return httpx.Response(
                200,
                json={
                    "responseStatus": 200,
                    "quotaFinished": True,
                    "responseData": {"translatedText": "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY"},
                },
            )

        provider = TranslationProvider(transport=httpx.MockTransport(handler))
        try:
            with self.assertRaises(TranslationError) as ctx:
                await provider.translate("Hello world")
        finally:
            await provider.aclose()
        self.assertIn("MyMemory", str(ctx.exception))


class FakeProvider:
    """可控的翻译提供者：按文本片段返回中文，用于验证队列逻辑而不访问网络。"""

    def __init__(self, mapping: dict[str, str], fail_markers: tuple[str, ...] = ()):
        self.mapping = mapping
        self.fail_markers = fail_markers
        self.calls: list[str] = []
        self.closed = False

    async def translate(self, text: str) -> tuple[str, str]:
        self.calls.append(text)
        if any(marker in text for marker in self.fail_markers):
            raise TranslationError("模拟翻译服务不可用")
        for needle, translated in self.mapping.items():
            if needle in text:
                return translated, "fake"
        return "模拟译文", "fake"

    async def aclose(self) -> None:
        self.closed = True


class TranslationManagerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = Database(self.tmp / "peek.db", seed_path=self.tmp / "missing.json")
        self.db.init()

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()

    async def test_batch_translates_english_and_skips_chinese_repo_and_url_only(self):
        self.db.upsert_items(
            [
                make_item(
                    "OpenAI launches model",
                    "https://example.com/en",
                    summary="A new model launched today with better reasoning.",
                    language="en",
                ),
                make_item("国产模型发布", "https://example.com/zh", summary="这是中文摘要。", language="zh"),
                make_item(
                    "owner/repo",
                    "https://github.com/owner/repo",
                    source_id="github_trending",
                    source_name="GitHub · 开源新星",
                    source_kind="github",
                    category="open_source",
                    summary="An open-source CLI for AI agents.",
                    language="en",
                ),
                make_item(
                    "Ask HN: Best local LLM?",
                    "https://news.ycombinator.com/item?id=1",
                    source_id="hackernews",
                    source_name="Hacker News · AI 热议",
                    source_kind="hackernews",
                    summary="https://example.com/only-link",
                    language="en",
                ),
            ],
            "2026-12-23T00:00:00Z",
        )
        provider = FakeProvider(
            {
                "OpenAI launches model": "OpenAI 发布新模型",
                "A new model launched today": "新模型今日发布，推理能力更强。",
                "An open-source CLI": "面向 AI 智能体的开源命令行工具。",
                "Ask HN: Best local LLM?": "Ask HN：最好的本地大模型？",
            }
        )
        manager = TranslationManager(self.db, provider, concurrency=2)
        result = await manager.process_items(self.db.pending_translation_items())
        await manager.stop()

        self.assertEqual(result, {"done": 4, "failed": 0})
        self.assertTrue(provider.closed)
        self.assertEqual(self.db.translation_stats(), {"total": 4, "done": 4, "pending": 0, "failed": 0})
        # 中文条目完全不调用翻译服务；GitHub 仓库名不翻译，只译简介
        self.assertEqual(len(provider.calls), 4)
        self.assertTrue(all("国产模型发布" not in call and "这是中文摘要" not in call for call in provider.calls))
        self.assertTrue(all(call != "owner/repo" for call in provider.calls))

        items, _ = self.db.list_items(window_hours=None)
        by_title = {item["title"]: item for item in items}
        english = by_title["OpenAI launches model"]
        self.assertEqual(english["title_zh"], "OpenAI 发布新模型")
        self.assertEqual(english["summary_zh"], "新模型今日发布，推理能力更强。")
        self.assertEqual(english["translation_status"], "done")
        self.assertEqual(english["translation_provider"], "fake")

        chinese = by_title["国产模型发布"]
        self.assertEqual(chinese["title_zh"], "国产模型发布")
        self.assertEqual(chinese["summary_zh"], "这是中文摘要。")
        self.assertEqual(chinese["translation_provider"], "local")

        repo = by_title["owner/repo"]
        self.assertEqual(repo["title_zh"], "owner/repo")
        self.assertIn("命令行工具", repo["summary_zh"])

        hn = by_title["Ask HN: Best local LLM?"]
        self.assertEqual(hn["title_zh"], "Ask HN：最好的本地大模型？")
        self.assertIn("Hacker News 社区正在热议", hn["summary_zh"])
        self.assertIn("Ask HN：最好的本地大模型？", hn["summary_zh"])

        # 中文译文参与数据库搜索
        self.assertEqual(self.db.list_items(window_hours=None, q="推理能力")[1], 1)
        self.assertEqual(self.db.list_items(window_hours=None, q="命令行工具")[1], 1)

    async def test_single_item_failure_is_recorded_and_can_be_retried(self):
        self.db.upsert_items(
            [
                make_item("Good story title", "https://example.com/good", summary="English summary for good story.", language="en"),
                make_item("FAIL_ME story title", "https://example.com/bad", summary="English summary for bad story.", language="en"),
            ],
            "2026-12-23T00:00:00Z",
        )
        provider = FakeProvider({"Good story title": "好故事标题", "FAIL_ME story title": "坏故事标题"}, fail_markers=("FAIL_ME",))
        manager = TranslationManager(self.db, provider, concurrency=1)
        result = await manager.process_items(self.db.pending_translation_items())
        self.assertEqual(result, {"done": 1, "failed": 1})
        stats = self.db.translation_stats()
        self.assertEqual((stats["done"], stats["failed"], stats["pending"]), (1, 1, 0))
        bad = [item for item in self.db.list_items(window_hours=None)[0] if item["title"] == "FAIL_ME story title"][0]
        self.assertEqual(bad["translation_status"], "failed")
        self.assertIn("模拟翻译服务不可用", bad["translation_error"])
        self.assertEqual(bad["title_zh"], "")

        # 手动补译会先把 failed 放回 pending；模拟翻译服务恢复后重新处理
        self.assertEqual(self.db.reset_failed_translations(), 1)
        provider.fail_markers = ()
        await manager.process_items(self.db.pending_translation_items())
        await manager.stop()
        self.assertTrue(provider.closed)
        retried = [item for item in self.db.list_items(window_hours=None)[0] if item["title"] == "FAIL_ME story title"][0]
        self.assertEqual(retried["translation_status"], "done")
        self.assertEqual(retried["title_zh"], "坏故事标题")

    async def test_consecutive_failures_stop_batch_and_leave_remaining_pending(self):
        items = [
            make_item(f"BROKEN story {index}", f"https://example.com/broken-{index}", summary="English summary.", language="en")
            for index in range(6)
        ]
        self.db.upsert_items(items, "2026-12-23T00:00:00Z")
        provider = FakeProvider({}, fail_markers=("BROKEN",))
        manager = TranslationManager(self.db, provider, concurrency=1)
        result = await manager.process_items(self.db.pending_translation_items())
        self.assertEqual(result, {"done": 0, "failed": 4})
        stats = self.db.translation_stats()
        self.assertEqual((stats["failed"], stats["pending"]), (4, 2))
        self.assertEqual(len(provider.calls), 4)


if __name__ == "__main__":
    unittest.main()