"""FastAPI 接口测试：查询参数、收藏、设置、简报、导出与安全响应头。"""

from __future__ import annotations

import tempfile
import unittest
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", message=r".*TestClient.*deprecated.*")
warnings.filterwarnings("ignore", message=r"Using .*httpx.* deprecated.*")

from fastapi.testclient import TestClient  # noqa: E402

from peek.db import Database  # noqa: E402
from tests.helpers import make_item, make_test_app  # noqa: E402


def seed_items() -> list[dict]:
    multi_refs = [
        {"source_id": "openai", "source_name": "OpenAI News", "url": "https://example.com/m1", "role": "primary"},
        {"source_id": "hackernews", "source_name": "Hacker News · AI 热议", "url": "https://news.ycombinator.com/item?id=1", "role": "discussion"},
    ]
    return [
        make_item(
            "OpenAI 发布 GPT-5.5",
            "https://example.com/m1",
            category="model",
            heat=82,
            measured=True,
            hours_ago=1,
            refs=multi_refs,
            tags=["LLM", "OpenAI"],
            heat_detail={"label": "HN 实测", "points": 1200, "comments": 400, "basis": "测试公式"},
        ),
        make_item("AI 编程工具更新", "https://example.com/t1", category="tool", heat=60, hours_ago=2, tags=["Agent"]),
        make_item(
            "super/repo",
            "https://github.com/super/repo",
            source_id="github_trending",
            source_name="GitHub · 开源新星",
            source_kind="github",
            category="open_source",
            heat=90,
            measured=True,
            hours_ago=3,
            tags=["Agent"],
        ),
        make_item("AI 行业观察", "https://example.com/i1", category="industry", heat=55, hours_ago=100),
        make_item("AI 监管新规", "https://example.com/i2", category="industry", heat=65, hours_ago=1),
        make_item("100% 开源模型", "https://example.com/m2", category="model", heat=40, hours_ago=5),
    ]


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        db = Database(self.tmp / "peek.db", seed_path=self.tmp / "missing.json")
        db.init()
        db.upsert_items(seed_items(), "2026-12-23T00:00:00Z")
        db.close()
        self.app = make_test_app(self.tmp)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        # 测试线程若直接访问过 app.state.db，需要关闭线程本地连接，避免 Windows 下临时目录被占用
        db = getattr(self.app.state, "db", None)
        if db is not None:
            db.close()
        self._tmp.cleanup()


class StaticAndHealthTests(ApiTestCase):
    def test_health_and_security_headers(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["app"], "Peek")
        self.assertEqual(resp.json()["items"], 6)
        self.assertEqual(resp.headers["x-content-type-options"], "nosniff")
        self.assertEqual(resp.headers["x-frame-options"], "DENY")
        self.assertEqual(resp.headers["referrer-policy"], "no-referrer")
        self.assertEqual(resp.headers["cache-control"], "no-store")

    def test_index_and_static_assets(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn('id="view"', resp.text)
        self.assertIn('lang="zh-CN"', resp.text)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        self.assertIn("no-store", self.client.get("/api/bootstrap").headers["cache-control"])
        self.assertEqual(self.client.get("/favicon.ico").status_code, 200)
        css = self.client.get("/static/css/style.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn("peek-eye", css.text)
        js = self.client.get("/static/js/app.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn("initApp", js.text)
        self.assertEqual(self.client.get("/static/img/icons.svg").status_code, 200)
        self.assertEqual(self.client.get("/static/assets/fonts/fusion-pixel-12.woff2").status_code, 200)
        # 静态目录不允许穿越读取项目后端的 Python 文件
        self.assertEqual(self.client.get("/static/../peek/config.py").status_code, 404)

    def test_bootstrap_shape(self):
        data = self.client.get("/api/bootstrap").json()
        self.assertEqual(data["app"]["name"], "Peek")
        self.assertEqual(data["stats"]["total_items"], 6)
        self.assertEqual(data["stats"]["sources_total"], 16)
        self.assertEqual(data["stats"]["sources_idle"], 16)
        self.assertEqual(data["settings"]["default_window"], "72h")
        self.assertFalse(data["refreshing"])
        self.assertEqual(len(data["sources"]), 16)
        self.assertEqual(data["options"]["categories"], ["model", "tool", "open_source", "industry"])
        self.assertEqual(data["data_dir"], str(self.tmp))
        self.assertTrue(Path(data["data_dir"], "peek.db").exists())


class ItemsApiTests(ApiTestCase):
    def test_default_window_and_sorting(self):
        data = self.client.get("/api/items").json()
        self.assertEqual(data["window"], "72h")
        self.assertEqual(data["window_hours"], 72)
        self.assertEqual(data["total"], 5)
        self.assertEqual(len(data["items"]), 5)
        self.assertEqual(data["items"][0]["title"], "super/repo")
        self.assertEqual(data["facets"]["total"], 5)
        self.assertEqual(data["facets"]["by_category"], {"model": 2, "tool": 1, "open_source": 1, "industry": 1})
        self.assertEqual(data["facets"]["high_heat"], 2)
        self.assertEqual(data["facets"]["multi_source"], 1)
        self.assertEqual(data["facets"]["measured"], 2)
        self.assertEqual(data["facets"]["snapshot"], 0)

    def test_limit_offset_category_window(self):
        page = self.client.get("/api/items?limit=2&offset=1").json()
        self.assertEqual(page["total"], 5)
        self.assertEqual(len(page["items"]), 2)
        self.assertEqual([item["title"] for item in page["items"]], ["OpenAI 发布 GPT-5.5", "AI 监管新规"])
        open_source = self.client.get("/api/items?category=open_source").json()
        self.assertEqual(open_source["total"], 1)
        self.assertEqual(open_source["items"][0]["title"], "super/repo")
        week = self.client.get("/api/items?window=168h").json()
        self.assertEqual(week["total"], 6)
        day = self.client.get("/api/items?window=24h").json()
        self.assertEqual(day["total"], 5)
        custom = self.client.get("/api/items?window=1h").json()
        self.assertEqual(custom["window_hours"], 1)
        all_items = self.client.get("/api/items?window=all&sort=starred").json()
        self.assertEqual(all_items["total"], 6)
        latest = self.client.get("/api/items?sort=latest").json()
        self.assertEqual(latest["items"][0]["title"], "OpenAI 发布 GPT-5.5")

    def test_invalid_query_parameters(self):
        cases = [
            ("/api/items?category=nope", 400),
            ("/api/items?sort=nope", 400),
            ("/api/items?window=7d", 400),
            ("/api/items?window=0h", 400),
            ("/api/items?window=99999h", 400),
            ("/api/items?limit=0", 422),
            ("/api/items?limit=401", 422),
            ("/api/items?offset=-1", 422),
            ("/api/items?q=" + "a" * 81, 422),
        ]
        for path, expected in cases:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, expected)

    def test_search_uses_escaped_like(self):
        data = self.client.get("/api/items", params={"q": "100%"}).json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["title"], "100% 开源模型")
        self.assertEqual(self.client.get("/api/items", params={"q": "%"}).json()["total"], 1)
        self.assertEqual(self.client.get("/api/items", params={"q": "%' OR 1=1 --"}).json()["total"], 0)
        # 搜索覆盖标题、摘要、信源名和标签：默认 72h 命中 4 条（含信源 OpenAI News），放宽到全部命中 5 条
        self.assertEqual(self.client.get("/api/items", params={"q": "AI"}).json()["total"], 4)
        self.assertEqual(self.client.get("/api/items", params={"q": "AI", "window": "all"}).json()["total"], 5)

    def test_star_patch_and_starred_filter(self):
        target = self.client.get("/api/items", params={"q": "super/repo"}).json()["items"][0]
        resp = self.client.patch(f"/api/items/{target['id']}/star", json={"starred": True})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["item"]["starred"])
        starred = self.client.get("/api/items", params={"starred": "true"}).json()
        self.assertEqual(starred["total"], 1)
        self.assertEqual(starred["window"], "all")
        self.assertEqual(starred["items"][0]["id"], target["id"])
        bootstrap = self.client.get("/api/bootstrap").json()
        self.assertEqual(bootstrap["stats"]["starred_items"], 1)

        self.assertEqual(self.client.patch("/api/items/999999/star", json={"starred": True}).status_code, 404)
        self.assertEqual(self.client.patch(f"/api/items/{target['id']}/star", json={"starred": "yes"}).status_code, 422)
        self.assertEqual(self.client.patch(f"/api/items/{target['id']}/star", json={}).status_code, 422)
        unstar = self.client.patch(f"/api/items/{target['id']}/star", json={"starred": False})
        self.assertFalse(unstar.json()["item"]["starred"])
        self.assertEqual(self.client.get("/api/items", params={"starred": "true"}).json()["total"], 0)


class SettingsApiTests(ApiTestCase):
    def test_rejects_invalid_settings(self):
        cases = [
            ({"fetch_window_days": 5}, "抓取范围"),
            ({"default_window": "2d"}, "默认时间窗"),
            ({"auto_refresh_minutes": 15}, "自动刷新"),
            ({"fetch_window_days": "abc"}, None),
            ({"fetch_window_days": True}, None),
            ({"auto_refresh_minutes": 60.5}, None),
        ]
        for body, hint in cases:
            with self.subTest(body=body):
                resp = self.client.put("/api/settings", json=body)
                self.assertIn(resp.status_code, (400, 422))
                if hint:
                    self.assertIn(hint, resp.text)

    def test_valid_settings_persist_and_change_default_window(self):
        resp = self.client.put(
            "/api/settings",
            json={"default_window": "168h", "fetch_window_days": 3, "auto_refresh_minutes": 30},
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertFalse(payload["refresh_started"])
        self.assertEqual(payload["settings"]["default_window"], "168h")
        self.assertEqual(payload["settings"]["fetch_window_days"], 3)
        self.assertEqual(payload["settings"]["auto_refresh_minutes"], 30)
        self.assertIn("github_token_configured", payload["settings"])
        self.assertEqual(self.client.get("/api/bootstrap").json()["settings"]["default_window"], "168h")
        items = self.client.get("/api/items").json()
        self.assertEqual(items["window"], "168h")
        self.assertEqual(items["total"], 6)
        # 空请求体只回显当前设置，不改变值
        same = self.client.put("/api/settings", json={}).json()
        self.assertEqual(same["settings"]["default_window"], "168h")
        self.assertFalse(same["refresh_started"])

    def test_enlarging_fetch_window_triggers_refresh(self):
        manager = self.app.state.manager
        calls: list[str] = []

        def fake_start(trigger: str = "manual") -> bool:
            calls.append(trigger)
            manager._refreshing = True
            return True

        manager.start = fake_start
        try:
            resp = self.client.put("/api/settings", json={"fetch_window_days": 14})
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            self.assertEqual(calls, ["settings"])
            self.assertTrue(payload["refresh_started"])
            self.assertTrue(payload["bootstrap"]["refreshing"])
            self.assertEqual(payload["settings"]["fetch_window_days"], 14)
        finally:
            manager._refreshing = False
            manager.start = lambda trigger="manual": False  # 避免 tearDown 期间触发真实网络

    def test_refresh_endpoint_returns_reason_when_already_running(self):
        manager = self.app.state.manager
        manager.start = lambda trigger="manual": False
        resp = self.client.post("/api/refresh").json()
        self.assertFalse(resp["started"])
        self.assertIn("正在同步", resp["reason"])
        self.assertFalse(resp["refreshing"])


class DigestAndExportTests(ApiTestCase):
    def test_digest_default_and_category(self):
        data = self.client.get("/api/digest").json()
        self.assertEqual(data["count"], 5)
        self.assertEqual(data["window"], "72h")
        markdown = data["markdown"]
        self.assertIn("# Peek · AI 圈情报简报", markdown)
        self.assertIn("## 模型 / MODELS", markdown)
        self.assertIn("https://example.com/m1", markdown)
        self.assertIn("2 源佐证", markdown)
        self.assertIn("HN 实测", markdown)
        self.assertEqual(len(data["markdown"]), len(markdown))
        self.assertTrue(data["filename"].startswith("peek-brief-") and data["filename"].endswith(".md"))

        tool = self.client.get("/api/digest", params={"category": "tool", "window": "all"}).json()
        self.assertEqual(tool["count"], 1)
        self.assertIn("AI 编程工具更新", tool["markdown"])
        self.assertNotIn("super/repo", tool["markdown"])
        self.assertIn("## 工具 / TOOLS", tool["markdown"])

    def test_digest_matches_search_and_stars(self):
        query = {"q": "super/repo", "window": "all"}
        for category in ("all", "open_source"):
            data = self.client.get("/api/digest", params={**query, "category": category}).json()
            self.assertEqual(data["count"], 1)
            self.assertIn("super/repo", data["markdown"])
        query["starred"] = True
        self.assertEqual(self.client.get("/api/digest", params=query).json()["count"], 0)
        item_id = self.client.get("/api/items?q=super/repo").json()["items"][0]["id"]
        self.client.patch(f"/api/items/{item_id}/star", json={"starred": True})
        self.assertEqual(self.client.get("/api/digest", params=query).json()["count"], 1)

    def test_deep_pagination(self):
        page = self.client.get("/api/items?offset=6000&window=all").json()
        self.assertEqual(page["total"], 6)
        self.assertEqual(page["items"], [])

    def test_digest_limits_and_validation(self):
        two = self.client.get("/api/digest", params={"limit": 2, "window": "all"}).json()
        self.assertEqual(two["count"], 2)
        self.assertIn("本期精选 2 条", two["markdown"])
        self.assertEqual(self.client.get("/api/digest", params={"category": "bad"}).status_code, 400)
        self.assertEqual(self.client.get("/api/digest", params={"window": "bad"}).status_code, 400)
        self.assertEqual(self.client.get("/api/digest", params={"limit": 0}).status_code, 422)
        self.assertEqual(self.client.get("/api/digest", params={"limit": 41}).status_code, 422)

    def test_digest_with_single_category_window(self):
        data = self.client.get("/api/digest", params={"window": "24h", "category": "open_source"}).json()
        self.assertEqual(data["count"], 1)
        self.assertIn("super/repo", data["markdown"])
        self.assertIn("近 24 小时 · 分类：开源", data["markdown"])

    def test_export_json(self):
        resp = self.client.get("/api/export")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/json", resp.headers["content-type"])
        self.assertRegex(resp.headers["content-disposition"], r'^attachment; filename="peek-archive-\d{8}-\d{4}\.json"$')
        payload = resp.json()
        self.assertEqual(payload["app"], "Peek")
        self.assertEqual(payload["count"], 6)
        self.assertEqual(len(payload["items"]), 6)
        self.assertIn("原文链接", payload["notice"])
        self.assertTrue(all("url" in item and "refs" in item for item in payload["items"]))


class TranslationApiTests(ApiTestCase):
    def test_bootstrap_includes_translation_stats_and_state(self):
        data = self.client.get("/api/bootstrap").json()
        self.assertFalse(data["translating"])
        self.assertEqual(data["translation"]["total"], 6)
        self.assertEqual(data["translation"]["done"], 0)
        self.assertEqual(data["translation"]["pending"], 6)
        self.assertEqual(data["translation"]["failed"], 0)
        self.assertFalse(data["translation"]["running"])
        self.assertEqual(data["translation"]["last_error"], "")
        self.assertEqual(data["stats"]["translation"]["pending"], 6)

    def test_items_search_digest_and_export_use_chinese_translation(self):
        items = self.client.get("/api/items", params={"window": "all"}).json()["items"]
        target = next(item for item in items if item["title"] == "super/repo")
        for key in (
            "title_zh",
            "summary_zh",
            "translation_status",
            "translation_error",
            "translated_at",
            "translation_provider",
        ):
            self.assertIn(key, target)
        self.assertEqual(target["translation_status"], "pending")
        self.assertTrue(
            self.app.state.db.save_translation(
                target["id"],
                title_snapshot=target["title"],
                summary_snapshot=target["summary"],
                title_zh="超级仓库：开源 AI 工具",
                summary_zh="这是一个面向 AI 智能体的开源命令行工具。",
                provider="test",
                now_iso="2026-12-23T01:00:00Z",
            )
        )

        found = self.client.get("/api/items", params={"window": "all", "q": "超级仓库"}).json()
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["items"][0]["id"], target["id"])
        self.assertEqual(found["items"][0]["title_zh"], "超级仓库：开源 AI 工具")
        by_summary = self.client.get("/api/items", params={"window": "all", "q": "命令行工具"}).json()
        self.assertEqual(by_summary["total"], 1)

        digest = self.client.get("/api/digest", params={"window": "all", "category": "open_source"}).json()
        self.assertIn("### 1. 超级仓库：开源 AI 工具", digest["markdown"])
        self.assertIn("- 原题：super/repo", digest["markdown"])
        self.assertIn("- 概述：这是一个面向 AI 智能体的开源命令行工具。", digest["markdown"])
        self.assertIn("- 原文：https://github.com/super/repo", digest["markdown"])

        export = self.client.get("/api/export").json()
        exported = next(item for item in export["items"] if item["id"] == target["id"])
        self.assertEqual(exported["title_zh"], "超级仓库：开源 AI 工具")
        self.assertEqual(exported["summary_zh"], "这是一个面向 AI 智能体的开源命令行工具。")
        self.assertIn("中文标题与概述", export["notice"])

    def test_retry_translation_resets_failed_items_and_wakes_manager(self):
        items = self.client.get("/api/items", params={"window": "all"}).json()["items"]
        db = self.app.state.db
        self.assertTrue(db.fail_translation(items[0]["id"], "上游超时"))
        before = self.client.get("/api/bootstrap").json()["translation"]
        self.assertEqual((before["failed"], before["pending"]), (1, 5))

        resp = self.client.post("/api/translate/retry")
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertEqual(payload["reset"], 1)
        self.assertEqual(payload["pending"], 6)
        self.assertEqual(payload["stats"]["failed"], 0)
        after = self.client.get("/api/bootstrap").json()["translation"]
        self.assertEqual((after["failed"], after["pending"]), (0, 6))


if __name__ == "__main__":
    unittest.main()
