"""纯函数测试：URL 规范化、HTML 清洗、分类、标签与热度公式。"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from peek import textutil


class CanonicalizeUrlTests(unittest.TestCase):
    def test_removes_tracking_params_fragment_www_and_trailing_slash(self):
        url = "HTTPS://www.Example.com:443/path/?utm_source=rss&b=2&a=1&fbclid=x#section"
        self.assertEqual(textutil.canonicalize_url(url), "https://example.com/path?a=1&b=2")

    def test_invalid_port_and_credentials_are_sanitized(self):
        self.assertIsNone(textutil.canonicalize_url("https://example.com:abc/path"))
        self.assertIsNone(textutil.canonicalize_url("https://example.com:99999/path"))
        # 带用户名密码的链接只保留主机与路径，不把凭据写进规范化地址
        self.assertEqual(textutil.canonicalize_url("https://user:pass@example.com/a"), "https://example.com/a")
        self.assertEqual(textutil.canonicalize_url("https://[::1]:8443/a"), "https://[::1]:8443/a")

    def test_keeps_meaningful_query_and_sorts_it(self):
        url = "https://example.com/search?z=9&a=1&utm_medium=social"
        self.assertEqual(textutil.canonicalize_url(url), "https://example.com/search?a=1&z=9")

    def test_supports_relative_links(self):
        self.assertEqual(
            textutil.canonicalize_url("/posts/hello/?utm_campaign=x", base="https://blog.example.com/"),
            "https://blog.example.com/posts/hello",
        )

    def test_rejects_non_http_and_empty_urls(self):
        self.assertIsNone(textutil.canonicalize_url("javascript:alert(1)"))
        self.assertIsNone(textutil.canonicalize_url("ftp://example.com/file"))
        self.assertIsNone(textutil.canonicalize_url(""))
        self.assertIsNone(textutil.canonicalize_url("   "))

    def test_non_default_port_is_preserved(self):
        self.assertEqual(textutil.canonicalize_url("http://example.com:8080/a/"), "http://example.com:8080/a")


class CleanTextTests(unittest.TestCase):
    def test_html_to_text_strips_scripts_and_decodes_entities(self):
        raw = '<p>Hello&nbsp;<b>AI</b></p><script>alert("x")</script><p>Second &amp; last</p>'
        self.assertEqual(textutil.html_to_text(raw), "Hello AI Second & last")

    def test_html_to_text_removes_boilerplate_and_truncates(self):
        raw = "正文内容 " + "A" * 50 + " The post 某文章 appeared first on 某站点."
        result = textutil.html_to_text(raw, limit=20)
        self.assertLessEqual(len(result), 20)
        self.assertNotIn("appeared first", result)

    def test_clean_title_limits_length(self):
        title = textutil.clean_title("  " + "长" * 300 + "  ")
        self.assertEqual(len(title), 220)

    def test_clean_inline_removes_control_characters_and_collapses_spaces(self):
        self.assertEqual(textutil.clean_inline("a\x00b\n\t  c"), "a b c")

    def test_title_key_normalizes_case_and_symbols(self):
        key1 = textutil.title_key("OpenAI 发布 GPT-5.2：更快、更便宜！")
        key2 = textutil.title_key("openai 发布 gpt 5.2 更快 更便宜")
        self.assertEqual(key1, key2)
        self.assertLessEqual(len(textutil.title_key("x" * 500)), 180)


class TimeTests(unittest.TestCase):
    def test_clamp_future_clamps_only_beyond_tolerance(self):
        now = datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc)
        self.assertEqual(textutil.clamp_future(now + timedelta(minutes=30), now), now + timedelta(minutes=30))
        self.assertEqual(textutil.clamp_future(now + timedelta(hours=8), now), now)

    def test_struct_time_and_iso_roundtrip(self):
        dt = datetime(2026, 12, 22, 17, 3, 0, tzinfo=timezone.utc)
        self.assertEqual(textutil.to_iso(dt), "2026-12-22T17:03:00Z")
        self.assertEqual(textutil.from_iso("2026-12-22T17:03:00Z"), dt)
        self.assertIsNone(textutil.struct_time_to_datetime(None))
        self.assertIsNone(textutil.struct_time_to_datetime(()))

    def test_detect_language(self):
        self.assertEqual(textutil.detect_language("OpenAI releases a new model today"), "en")
        self.assertEqual(textutil.detect_language("OpenAI 发布新一代大模型，支持更长上下文"), "zh")
        self.assertEqual(textutil.detect_language("12345", "en"), "en")


class ClassifyAndTagsTests(unittest.TestCase):
    def test_classify_defaults(self):
        self.assertEqual(textutil.classify("Some industry news", "", "industry", "rss"), "industry")
        self.assertEqual(textutil.classify("repo/name", "", "tool", "github"), "open_source")

    def test_classify_prefers_strong_keywords(self):
        self.assertEqual(
            textutil.classify("OpenAI 发布新一代大语言模型 GPT-5", "模型在推理与上下文能力上提升", "industry", "rss"),
            "model",
        )

    def test_extract_tags_and_extra_tags(self):
        tags = textutil.extract_tags("使用 MCP 构建 AI Agent", "支持 RAG 与多智能体", ["TypeScript"], limit=4)
        self.assertIn("MCP", tags)
        self.assertIn("Agent", tags)
        self.assertIn("TypeScript", tags)
        self.assertLessEqual(len(tags), 4)

    def test_is_ai_related(self):
        self.assertTrue(textutil.is_ai_related("OpenAI launches a new LLM"))
        self.assertFalse(textutil.is_ai_related("A local sports result"))


class HeatFormulaTests(unittest.TestCase):
    def test_hn_heat_matches_new_formula_and_is_capped(self):
        import math

        score, detail = textutil.hn_heat(634, 418)
        expected = round(18 + 12 * math.log10(635) + 9 * math.log10(419), 1)
        self.assertEqual(score, expected)
        self.assertEqual(detail["basis"], "18 + 12·log10(赞+1) + 9·log10(评+1)")
        self.assertEqual(score, 75.2)
        self.assertEqual(textutil.hn_heat(10_000_000, 10_000_000)[0], 100.0)

    def test_github_heat_matches_formula_and_is_capped(self):
        import math

        score, detail = textutil.github_heat(1721, 608)
        expected = round(26 + 10 * math.log10(1722) + 13 * math.log10(609), 1)
        self.assertEqual(score, expected)
        self.assertEqual(detail["stars"], 1721)
        self.assertEqual(detail["velocity"], 608.0)
        self.assertEqual(textutil.github_heat(10**9, 10**9)[0], 100.0)

    def test_rss_heat_is_bounded_and_fresher_is_hotter(self):
        now = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
        fresh, _ = textutil.rss_heat(now, now, 168, 1.0)
        old, _ = textutil.rss_heat(now - timedelta(hours=100), now, 168, 1.0)
        self.assertGreater(fresh, old)
        self.assertGreaterEqual(old, 30.0)
        self.assertLessEqual(fresh, 78.0)

    def test_escape_like(self):
        self.assertEqual(textutil.escape_like("100%_done\\x"), "100\\%\\_done\\\\x")


if __name__ == "__main__":
    unittest.main()
