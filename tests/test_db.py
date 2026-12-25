"""SQLite 数据层测试：去重、多源合并、热度加成、快照、筛选、收藏与设置。"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from peek.db import Database
from tests.helpers import make_item, write_seed


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = Database(self.tmp / "peek.db", seed_path=self.tmp / "missing.json")
        self.db.init()

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()

    def test_settings_defaults_and_save(self):
        settings = self.db.get_settings()
        self.assertEqual(settings, {"fetch_window_days": 7, "default_window": "72h", "auto_refresh_minutes": 60})
        saved = self.db.save_settings({"fetch_window_days": 14, "default_window": "168h", "auto_refresh_minutes": 0})
        self.assertEqual(saved, {"fetch_window_days": 14, "default_window": "168h", "auto_refresh_minutes": 0})
        self.assertEqual(self.db.get_settings()["fetch_window_days"], 14)

    def test_url_normalization_deduplicates_tracking_variants(self):
        first = make_item("OpenAI 发布新模型", "https://example.com/news/gpt?utm_source=rss")
        second = make_item("OpenAI 发布新模型", "https://www.example.com/news/gpt/?fbclid=abc#top")
        self.assertEqual((self.db.upsert_items([first], "2026-12-23T00:00:00Z")), (1, 0))
        self.assertEqual((self.db.upsert_items([second], "2026-12-23T00:01:00Z")), (0, 1))
        items, total = self.db.list_items(window_hours=None)
        self.assertEqual(total, 1)
        self.assertEqual(items[0]["ref_count"], 1)

    def test_title_fingerprint_merges_same_event_with_bonus(self):
        first = make_item("OpenAI releases GPT-5.2 with longer context", "https://a.example.com/story", heat=60, hours_ago=2)
        second = make_item(
            "OpenAI releases GPT-5.2 with longer context",
            "https://b.example.com/coverage",
            source_id="theverge_ai",
            source_name="The Verge · AI",
            heat=62,
            hours_ago=3,
        )
        self.assertEqual(self.db.upsert_items([first, second], "2026-12-23T00:00:00Z"), (1, 1))
        items, _ = self.db.list_items(window_hours=None)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["ref_count"], 2)
        self.assertEqual(item["base_heat"], 62.0)
        self.assertEqual(item["heat"], 67.0)
        self.assertEqual(item["heat_detail"]["corroboration_bonus"], 5.0)
        self.assertEqual(item["published_at"], second["published_at"])  # 取更早的发布时间
        self.assertEqual(len(item["refs"]), 2)

    def test_short_titles_are_not_merged(self):
        self.db.upsert_items([make_item("AI", "https://a.example.com/1"), make_item("AI", "https://b.example.com/2")], "2026-12-23T00:00:00Z")
        _, total = self.db.list_items(window_hours=None)
        self.assertEqual(total, 2)

    def test_measured_heat_priority_and_primary_source_swap(self):
        hn = make_item(
            "OpenAI Voyager launch",
            "https://news.ycombinator.com/item?id=99",
            source_id="hackernews",
            source_name="Hacker News · AI 热议",
            source_kind="hackernews",
            heat=80,
            measured=True,
            hours_ago=6,
        )
        hn["refs"] = [{"source_id": "hackernews", "source_name": "Hacker News", "url": "https://news.ycombinator.com/item?id=99", "role": "primary"}]
        self.db.upsert_items([hn], "2026-12-23T00:00:00Z")
        item = self.db.list_items(window_hours=None)[0][0]
        self.assertEqual(item["source"]["kind"], "hackernews")
        self.assertTrue(item["heat_measured"])
        self.assertEqual(item["heat"], 80.0)

        rss = make_item("OpenAI Voyager launch", "https://openai.com/index/voyager", heat=65, hours_ago=5)
        self.db.upsert_items([rss], "2026-12-23T00:03:00Z")
        item = self.db.list_items(window_hours=None)[0][0]
        # 原始媒体报道到达后成为主信源，但实测热度与讨论佐证都保留
        self.assertEqual(item["source"]["kind"], "rss")
        self.assertEqual(item["source"]["name"], "OpenAI News")
        self.assertTrue(item["heat_measured"])
        self.assertEqual(item["heat"], 80.0)
        self.assertEqual(item["ref_count"], 2)

        later = make_item(
            "OpenAI Voyager launch",
            "https://theverge.com/voyager",
            source_id="theverge_ai",
            source_name="The Verge · AI",
            heat=66,
            hours_ago=1,
        )
        self.db.upsert_items([later], "2026-12-23T00:05:00Z")
        item = self.db.list_items(window_hours=None)[0][0]
        # 已切换为主信源后不再反复横跳，只继续累积佐证
        self.assertEqual(item["source"]["name"], "OpenAI News")
        self.assertEqual(item["heat"], 80.0)
        self.assertEqual(item["ref_count"], 3)

    def test_windows_categories_sort_and_pagination(self):
        self.db.upsert_items(
            [
                make_item("模型新鲜事", "https://example.com/m1", category="model", hours_ago=1, heat=70),
                make_item("工具较旧事", "https://example.com/t1", category="tool", hours_ago=48, heat=90),
                make_item("行业很久以前", "https://example.com/i1", category="industry", hours_ago=200, heat=80),
            ],
            "2026-12-23T00:00:00Z",
        )
        self.assertEqual(self.db.list_items(window_hours=24)[1], 1)
        self.assertEqual(self.db.list_items(window_hours=72)[1], 2)
        self.assertEqual(self.db.list_items(window_hours=168)[1], 2)
        self.assertEqual(self.db.list_items(window_hours=None)[1], 3)
        self.assertEqual(self.db.list_items(window_hours=None, category="tool")[1], 1)
        by_heat, _ = self.db.list_items(window_hours=None, sort="heat")
        self.assertEqual([i["title"] for i in by_heat], ["工具较旧事", "行业很久以前", "模型新鲜事"])
        by_latest, _ = self.db.list_items(window_hours=None, sort="latest")
        self.assertEqual(by_latest[0]["title"], "模型新鲜事")
        page, total = self.db.list_items(window_hours=None, limit=1, offset=1, sort="latest")
        self.assertEqual(total, 3)
        self.assertEqual(len(page), 1)
        self.assertEqual(page[0]["title"], "工具较旧事")

    def test_search_escapes_like_wildcards(self):
        self.db.upsert_items(
            [
                make_item("100% 开源模型发布", "https://example.com/p1", category="open_source"),
                make_item("普通 AI 新闻", "https://example.com/p2", category="industry"),
                make_item("带下划线_的标题", "https://example.com/p3", category="tool"),
            ],
            "2026-12-23T00:00:00Z",
        )
        self.assertEqual(self.db.list_items(window_hours=None, q="%")[0][0]["title"], "100% 开源模型发布")
        self.assertEqual(self.db.list_items(window_hours=None, q="100%")[1], 1)
        self.assertEqual(self.db.list_items(window_hours=None, q="_")[0][0]["title"], "带下划线_的标题")
        # 注入式输入只会被当作普通 LIKE 文本
        self.assertEqual(self.db.list_items(window_hours=None, q="%' OR 1=1 --")[1], 0)
        self.assertEqual(self.db.list_items(window_hours=None, q="不存在的词")[1], 0)

    def test_facets_and_star_operations(self):
        items = [
            make_item("高热实测", "https://example.com/1", category="model", heat=80, measured=True),
            make_item("多源估算", "https://example.com/2", category="tool", heat=70),
            make_item("普通行业", "https://example.com/3", category="industry", heat=50),
        ]
        items[1]["refs"].append({"source_id": "x", "source_name": "X", "url": "https://x.example.com/2", "role": "also_on"})
        self.db.upsert_items(items, "2026-12-23T00:00:00Z")
        facets = self.db.get_facets(None)
        self.assertEqual(facets["total"], 3)
        self.assertEqual(facets["by_category"], {"model": 1, "tool": 1, "open_source": 0, "industry": 1})
        self.assertEqual(facets["high_heat"], 1)
        self.assertEqual(facets["measured"], 1)

        target = self.db.list_items(window_hours=None, q="多源估算")[0][0]
        updated = self.db.set_star(target["id"], True)
        self.assertTrue(updated["starred"])
        self.assertEqual(self.db.get_facets(None, starred_only=True)["total"], 1)
        starred, total = self.db.list_items(window_hours=None, starred_only=True, sort="starred")
        self.assertEqual((total, starred[0]["id"]), (1, target["id"]))
        self.assertFalse(self.db.set_star(target["id"], False)["starred"])
        self.assertIsNone(self.db.set_star(999999, True))

    def test_export_and_seed_dump_exclude_snapshots(self):
        self.db.remove_unstarred_snapshots()
        live = make_item("实时条目", "https://example.com/live", summary="实时摘要")
        self.db.upsert_items([live], "2026-12-23T00:00:00Z")
        exported = self.db.all_items_for_export()
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["title"], "实时条目")
        dumped = self.db.dump_for_seed()
        self.assertEqual(len(dumped), 1)
        self.assertIn("refs", dumped[0])
        self.assertIn("heat_detail", dumped[0])
        self.assertNotIn("starred", dumped[0])


class SeedTests(unittest.TestCase):
    def test_seed_imports_as_snapshot_and_cleanup_keeps_starred(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            seed = write_seed(
                tmp / "seed.json",
                [
                    make_item("快照一号", "https://example.com/s1", hours_ago=2),
                    make_item("快照二号", "https://example.com/s2", hours_ago=3),
                ],
            )
            db = Database(tmp / "peek.db", seed_path=seed)
            db.init()
            items, total = db.list_items(window_hours=None)
            self.assertEqual(total, 2)
            self.assertTrue(all(i["is_snapshot"] for i in items))
            self.assertEqual(db.stats()["snapshot_items"], 2)
            self.assertEqual(db.dump_for_seed(), [])

            db.set_star(items[0]["id"], True)
            self.assertEqual(db.remove_unstarred_snapshots(), 1)
            left, total = db.list_items(window_hours=None)
            self.assertEqual(total, 1)
            self.assertTrue(left[0]["starred"])
            self.assertTrue(left[0]["is_snapshot"])

            # 在线同步命中同一 URL 后，快照转为实时条目且保留收藏状态
            live = make_item("快照一号（实时更新）", "https://example.com/s1?utm_source=live", heat=72)
            new_count, updated_count = db.upsert_items([live], "2026-12-23T01:00:00Z")
            self.assertEqual((new_count, updated_count), (0, 1))
            item = db.get_item(left[0]["id"])
            self.assertFalse(item["is_snapshot"])
            self.assertTrue(item["starred"])
            self.assertEqual(item["title"], "快照一号（实时更新）")
            self.assertEqual(item["heat"], 72.0)
            db.close()

    def test_seed_duplicates_are_ignored_and_counted_accurately(self):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            item = make_item("重复快照条目：只应导入一次", "https://example.com/dup", hours_ago=2)
            seed = write_seed(tmp / "seed.json", [item, item])
            db = Database(tmp / "peek.db", seed_path=seed)
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                db.init()
            self.assertEqual(db.stats()["total_items"], 1)
            self.assertIn("已从内置快照导入 1 条资讯", buffer.getvalue())
            db.close()

    def test_malformed_seed_does_not_crash_startup(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            seed = tmp / "seed.json"
            seed.write_text("{not valid json", encoding="utf-8")
            db = Database(tmp / "peek.db", seed_path=seed)
            db.init()
            self.assertEqual(db.stats()["total_items"], 0)
            db.close()


class TranslationStorageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = Database(self.tmp / "peek.db", seed_path=self.tmp / "missing.json")
        self.db.init()

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()

    def _translate_first(self, items, *, title_zh="中文标题", summary_zh="中文概述", provider="volcengine"):
        ok = self.db.save_translation(
            items[0]["id"],
            title_snapshot=items[0]["title"],
            summary_snapshot=items[0]["summary"],
            title_zh=title_zh,
            summary_zh=summary_zh,
            provider=provider,
            now_iso="2026-12-23T01:00:00Z",
        )
        self.assertTrue(ok)

    def test_translation_fields_search_stats_and_retry_queue(self):
        self.db.upsert_items(
            [
                make_item("OpenAI launches quantum model", "https://example.com/en-1", heat=90, summary="English summary about chips."),
                make_item("国产模型发布", "https://example.com/zh-1", heat=10, summary="中文摘要"),
            ],
            "2026-12-23T00:00:00Z",
        )
        items, _ = self.db.list_items(window_hours=None)
        self.assertEqual(len(items), 2)
        self.assertTrue(all(item["translation_status"] == "pending" for item in items))
        self.assertTrue(all(item["title_zh"] == "" and item["summary_zh"] == "" for item in items))
        self.assertEqual(self.db.translation_stats(), {"total": 2, "done": 0, "pending": 2, "failed": 0})
        # 待译队列按热度优先
        pending = self.db.pending_translation_items(limit=10)
        self.assertEqual(pending[0]["title"], "OpenAI launches quantum model")

        self._translate_first(items, title_zh="OpenAI 发布量子模型", summary_zh="中文概述提到光子芯片。")
        saved = self.db.get_item(items[0]["id"])
        self.assertEqual(saved["title_zh"], "OpenAI 发布量子模型")
        self.assertEqual(saved["summary_zh"], "中文概述提到光子芯片。")
        self.assertEqual(saved["translation_status"], "done")
        self.assertEqual(saved["translation_provider"], "volcengine")
        self.assertEqual(saved["translated_at"], "2026-12-23T01:00:00Z")

        # 中文译文标题和概述都参与搜索
        by_title, total = self.db.list_items(window_hours=None, q="量子模型")
        self.assertEqual(total, 1)
        self.assertEqual(by_title[0]["id"], items[0]["id"])
        by_summary, total = self.db.list_items(window_hours=None, q="光子芯片")
        self.assertEqual(total, 1)
        self.assertEqual(by_summary[0]["id"], items[0]["id"])

        other = self.db.get_item(items[1]["id"])
        self.assertTrue(self.db.fail_translation(other["id"], "HTTP 503"))
        self.assertEqual(self.db.translation_stats(), {"total": 2, "done": 1, "pending": 0, "failed": 1})
        failed = self.db.get_item(other["id"])
        self.assertEqual((failed["translation_status"], failed["translation_error"]), ("failed", "HTTP 503"))
        self.assertEqual(self.db.reset_failed_translations(), 1)
        self.assertEqual(self.db.get_item(other["id"])["translation_status"], "pending")

    def test_translation_preserved_when_text_unchanged_and_reset_when_text_changes(self):
        original = make_item("OpenAI launches new model", "https://example.com/live-1", summary="English summary.", heat=70, hours_ago=1)
        self.db.upsert_items([original], "2026-12-23T00:00:00Z")
        items, _ = self.db.list_items(window_hours=None)
        self._translate_first(items, title_zh="OpenAI 发布新模型", summary_zh="英文摘要的中文概述。")

        # 同一 URL、同一标题与摘要：再次 upsert 不应丢掉已有译文
        self.db.upsert_items([original], "2026-12-23T00:10:00Z")
        kept = self.db.get_item(items[0]["id"])
        self.assertEqual(kept["translation_status"], "done")
        self.assertEqual(kept["title_zh"], "OpenAI 发布新模型")

        # 摘要变长触发摘要更新，旧译文失效并重新排队
        changed_summary = make_item(
            "OpenAI launches new model",
            "https://example.com/live-1",
            summary="English summary with much more detail and context.",
            heat=72,
            hours_ago=1,
        )
        self.db.upsert_items([changed_summary], "2026-12-23T00:20:00Z")
        reset = self.db.get_item(items[0]["id"])
        self.assertEqual(reset["translation_status"], "pending")
        self.assertEqual((reset["title_zh"], reset["summary_zh"]), ("", ""))
        self.assertIsNone(reset["translated_at"])

        # 标题改写来自内置快照被实时内容替换；若标题变化，旧译文同样失效
        seed_path = write_seed(
            self.tmp / "title-seed.json",
            [make_item("Old snapshot title", "https://example.com/snap-title", summary="Snapshot summary.", hours_ago=2)],
        )
        snap_db = Database(self.tmp / "snap.db", seed_path=seed_path)
        snap_db.init()
        try:
            snap_item = snap_db.list_items(window_hours=None)[0][0]
            self.assertTrue(snap_item["is_snapshot"])
            self.assertTrue(
                snap_db.save_translation(
                    snap_item["id"],
                    title_snapshot=snap_item["title"],
                    summary_snapshot=snap_item["summary"],
                    title_zh="旧快照标题译文",
                    summary_zh="快照摘要译文。",
                    provider="test",
                    now_iso="2026-12-23T01:00:00Z",
                )
            )
            live_replacement = make_item("New live title", "https://example.com/snap-title", summary="Snapshot summary.", hours_ago=1)
            snap_db.upsert_items([live_replacement], "2026-12-23T02:00:00Z")
            replaced = snap_db.get_item(snap_item["id"])
            self.assertFalse(replaced["is_snapshot"])
            self.assertEqual(replaced["title"], "New live title")
            self.assertEqual(replaced["translation_status"], "pending")
            self.assertEqual(replaced["title_zh"], "")
        finally:
            snap_db.close()

    def test_save_translation_rejects_stale_snapshot(self):
        self.db.upsert_items([make_item("Stored title", "https://example.com/stale", summary="Old summary")], "2026-12-23T00:00:00Z")
        item = self.db.list_items(window_hours=None)[0][0]
        self.db.upsert_items(
            [make_item("Stored title", "https://example.com/stale", summary="A much longer new summary for the same story.")],
            "2026-12-23T00:05:00Z",
        )
        saved = self.db.save_translation(
            item["id"],
            title_snapshot="Stored title",
            summary_snapshot="Old summary",
            title_zh="旧标题译文",
            summary_zh="旧摘要译文",
            provider="test",
            now_iso="2026-12-23T01:00:00Z",
        )
        self.assertFalse(saved)
        current = self.db.get_item(item["id"])
        self.assertEqual(current["translation_status"], "pending")
        self.assertEqual(current["title_zh"], "")

    def test_old_database_is_migrated_without_losing_archived_items(self):
        self.db.upsert_items([make_item("Archived item", "https://example.com/old", summary="Old summary")], "2026-12-23T00:00:00Z")
        item = self.db.list_items(window_hours=None)[0][0]
        self.db.set_star(item["id"], True)
        self.db.close()

        # 模拟升级前的数据库：删掉新列与索引，只留旧 schema
        conn = sqlite3.connect(self.tmp / "peek.db")
        conn.execute("DROP INDEX IF EXISTS idx_items_translation")
        for column in ("title_zh", "summary_zh", "translation_status", "translation_error", "translated_at", "translation_provider"):
            conn.execute(f"ALTER TABLE items DROP COLUMN {column}")
        conn.commit()
        conn.close()

        migrated = Database(self.tmp / "peek.db", seed_path=self.tmp / "missing.json")
        migrated.init()
        try:
            columns = {row[1] for row in migrated._conn().execute("PRAGMA table_info(items)")}
            self.assertTrue({"title_zh", "summary_zh", "translation_status", "translation_error", "translated_at", "translation_provider"} <= columns)
            items, total = migrated.list_items(window_hours=None)
            self.assertEqual(total, 1)
            restored = items[0]
            self.assertEqual(restored["title"], "Archived item")
            self.assertTrue(restored["starred"])
            self.assertEqual(restored["translation_status"], "pending")
            self.assertEqual(restored["title_zh"], "")
            self.assertEqual(migrated.translation_stats()["pending"], 1)
        finally:
            migrated.close()


if __name__ == "__main__":
    unittest.main()
