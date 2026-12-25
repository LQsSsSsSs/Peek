"""简报生成测试：分组、编辑式配比、时间窗、摘要清洗、原文链接与空态。"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from peek.db import Database
from peek.digest import build_digest
from tests.helpers import make_item


class DigestTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = Database(self.tmp / "peek.db", seed_path=self.tmp / "missing.json")
        self.db.init()
        self.base_time = "2026-12-23T00:00:00Z"
        self.db.upsert_items(
            [
                make_item("模型甲：新一代推理模型发布", "https://example.com/m-a", category="model", heat=90, hours_ago=1, tags=["LLM", "OpenAI", "推理", "长上下文", "第五个标签被截断"]),
                make_item("模型乙：多模态能力更新说明", "https://example.com/m-b", category="model", heat=80, hours_ago=2),
                make_item("模型丙", "https://example.com/m-c", category="model", heat=70, hours_ago=3),
                make_item("工具甲", "https://example.com/t-a", category="tool", heat=85, hours_ago=4, tags=["Agent"]),
                make_item("工具乙", "https://example.com/t-b", category="tool", heat=50, hours_ago=5),
                make_item("工具丙", "https://example.com/t-c", category="tool", heat=45, hours_ago=6),
                make_item("开源新星", "https://github.com/demo/star", source_id="github_trending", source_name="GitHub · 开源新星", source_kind="github", category="open_source", heat=30, hours_ago=7, measured=True),
                make_item("行业甲", "https://example.com/i-a", category="industry", heat=60, hours_ago=8),
                make_item("行业乙", "https://example.com/i-b", category="industry", heat=40, hours_ago=9),
                make_item(
                    "行业旧闻",
                    "https://example.com/i-old",
                    category="industry",
                    heat=95,
                    hours_ago=100,
                ),
            ],
            self.base_time,
        )
        # 给模型甲加上第二信源与长摘要（含换行），验证多源、截断与换行清洗
        first = self.db.list_items(window_hours=None, q="新一代推理模型")[0][0]
        self.db.upsert_items(
            [
                make_item(
                    "模型甲：新一代推理模型发布",
                    "https://other.example.com/m-a",
                    source_id="theverge_ai",
                    source_name="The Verge · AI",
                    category="model",
                    heat=85,
                    hours_ago=2,
                    summary="第一段\r\n第二段 " + "很长的摘要内容" * 40,
                    tags=["LLM"],
                ),
                make_item(
                    "模型乙：多模态能力更新说明",
                    "https://other.example.com/m-b",
                    source_id="hackernews",
                    source_name="Hacker News · AI 热议",
                    source_kind="hackernews",
                    category="model",
                    heat=88,
                    measured=True,
                    hours_ago=3,
                    refs=[
                        {"source_id": "hackernews", "source_name": "Hacker News · AI 热议", "url": "https://news.ycombinator.com/item?id=7", "role": "discussion"}
                    ],
                    heat_detail={"label": "HN 实测", "estimated": False, "basis": "测试"},
                ),
            ],
            self.base_time,
        )
        self.db.close()
        # 重新打开会重新触发 seed 检查，但 seed 缺失且库中已有数据，不会重复导入
        self.db = Database(self.tmp / "peek.db", seed_path=self.tmp / "missing.json")
        self.db.init()

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()

    def test_default_digest_groups_categories_and_links(self):
        data = build_digest(self.db, window="72h", category="all", limit=8)
        markdown = data["markdown"]
        self.assertEqual(data["count"], 8)
        self.assertEqual(data["window"], "72h")
        self.assertEqual(data["category"], "all")
        self.assertRegex(data["filename"], r"^peek-brief-\d{8}-\d{4}\.md$")
        self.assertIn("# Peek · AI 圈情报简报", markdown)
        self.assertIn("时间范围：近 3 天 · 分类：全部柜格", markdown)
        self.assertIn("本期精选 8 条", markdown)
        # 分类标题按照 模型→工具→开源→行业 的顺序出现
        headings = re.findall(r"^## (.+)$", markdown, flags=re.M)
        self.assertEqual(headings, ["模型 / MODELS", "工具 / TOOLS", "开源 / OPEN SOURCE", "行业 / INDUSTRY"])
        # 编辑式配比保证低热度的开源项目也能入选（每类先取 2 条）
        self.assertIn("开源新星", markdown)
        self.assertIn("模型甲：新一代推理模型发布", markdown)
        self.assertNotIn("行业旧闻", markdown)  # 100 小时前，超出 72h
        self.assertIn("https://github.com/demo/star", markdown)
        self.assertIn("原文：", markdown)
        self.assertTrue(markdown.rstrip().endswith("请以原文为准。"))

    def test_item_format_contains_provenance_heat_tags_summary(self):
        data = build_digest(self.db, window="72h", category="model", limit=12)
        markdown = data["markdown"]
        # 模型甲：多源佐证（原信源 + The Verge），标题、来源、摘要截断、最多 4 个标签
        self.assertIn("### 1. 模型甲：新一代推理模型发布", markdown)
        self.assertIn("- 来源：OpenAI News", markdown)
        # 模型甲合并了 OpenAI 与 The Verge 两个信源，估算热度叠加 +5 佐证加成；模型乙被 HN 实测覆盖
        self.assertIn("95/100（时效估算） · 2 源佐证", markdown)
        self.assertIn("88/100（HN 实测） · 2 源佐证", markdown)
        self.assertNotIn("第五个标签被截断", markdown)
        self.assertIn("#LLM", markdown)
        self.assertNotIn("\r", markdown)
        self.assertRegex(markdown, r"概述：[^\n]*…")
        self.assertIn("https://other.example.com/m-a", markdown)
        self.assertIn("其他佐证：", markdown)
        self.assertIn("The Verge · AI https://other.example.com/m-a", markdown)
        self.assertIn("HN 实测", markdown)
        self.assertNotIn("工具甲", markdown)
        self.assertEqual(data["count"], 3)

    def test_windows_limits_and_fallbacks(self):
        week = build_digest(self.db, window="168h", category="industry", limit=12)
        self.assertIn("行业旧闻", week["markdown"])
        self.assertIn("近 7 天 · 分类：行业", week["markdown"])
        self.assertEqual(week["count"], 3)

        all_time = build_digest(self.db, window="all", category="all", limit=1)
        self.assertEqual(all_time["count"], 1)
        self.assertIn("全部归档", all_time["markdown"])
        # limit=1 时每类先取 1 条，再被总上限截为 1；不应报错
        top = build_digest(self.db, window="all", category="all", limit=40)
        self.assertEqual(top["count"], 10)

        # 非法参数回退到默认值，limit 被夹在 1–40
        fallback = build_digest(self.db, window="nope", category="nope", limit=0)
        self.assertEqual((fallback["window"], fallback["category"], fallback["count"]), ("72h", "all", 1))
        clamped = build_digest(self.db, window="all", category="all", limit=999)
        self.assertEqual(clamped["count"], 10)

    def test_digest_prefers_chinese_title_and_overview_with_original_provenance(self):
        self.db.upsert_items(
            [
                make_item(
                    "OpenAI launches a new reasoning model",
                    "https://example.com/en-model",
                    summary="OpenAI released a new reasoning model with longer context windows.",
                    category="model",
                    heat=200,
                    hours_ago=1,
                    language="en",
                )
            ],
            self.base_time,
        )
        item = self.db.list_items(window_hours=None, q="OpenAI launches")[0][0]
        self.assertTrue(
            self.db.save_translation(
                item["id"],
                title_snapshot=item["title"],
                summary_snapshot=item["summary"],
                title_zh="OpenAI 发布新一代推理模型",
                summary_zh="OpenAI 推出新的推理模型，支持更长上下文。",
                provider="volcengine",
                now_iso="2026-12-23T01:00:00Z",
            )
        )
        data = build_digest(self.db, window="72h", category="model", limit=12)
        markdown = data["markdown"]
        self.assertIn("### 1. OpenAI 发布新一代推理模型", markdown)
        self.assertIn("- 原题：OpenAI launches a new reasoning model", markdown)
        self.assertIn("- 概述：OpenAI 推出新的推理模型，支持更长上下文。", markdown)
        self.assertIn("- 原文：https://example.com/en-model", markdown)
        # 未翻译条目仍回退原始标题与摘要，不能因为翻译缺失而消失
        self.assertIn("模型甲：新一代推理模型发布", markdown)
        self.assertIn("中文标题与中文概述由机器翻译自动生成", markdown)

    def test_empty_digest_shows_guidance(self):
        empty_db = Database(self.tmp / "empty.db", seed_path=self.tmp / "missing2.json")
        empty_db.init()
        data = build_digest(empty_db, window="24h", category="tool", limit=12)
        self.assertEqual(data["count"], 0)
        self.assertIn("当前筛选范围内还没有可归档的资讯", data["markdown"])
        self.assertIn("本期精选 0 条", data["markdown"])
        self.assertNotIn("## ", data["markdown"])
        empty_db.close()


if __name__ == "__main__":
    unittest.main()
