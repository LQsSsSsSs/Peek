"""刷新编排测试：成功/部分失败/全失败、6 源阈值清理快照、节流、异常与取消收尾、定时计划。"""

from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from peek import service
from peek.catalog import SOURCES, SOURCE_MAP
from peek.db import Database
from peek.ingest import SourceResult
from peek.service import (
    GITHUB_COOLDOWN_SECONDS,
    HN_COOLDOWN_SECONDS,
    RefreshManager,
    next_refresh_at,
    scheduler_loop,
)
from peek.textutil import from_iso, to_iso, utc_now
from tests.helpers import make_item, write_seed


def ok(source_id: str, items: list[dict] | None = None, **kwargs) -> SourceResult:
    source = SOURCE_MAP[source_id]
    items = items or []
    return SourceResult(source.id, source.name, items=items, fetched_count=len(items), latency_ms=12, **kwargs)


def fail(source_id: str, error: str = "HTTP 503", items: list[dict] | None = None) -> SourceResult:
    source = SOURCE_MAP[source_id]
    items = items or []
    return SourceResult(source.id, source.name, items=items, error=error, fetched_count=len(items), latency_ms=30)


def all_ok(items_by_source: dict[str, list[dict]] | None = None) -> list[SourceResult]:
    items_by_source = items_by_source or {}
    return [ok(source.id, items_by_source.get(source.id, [])) for source in SOURCES]


class RefreshManagerTests(unittest.IsolatedAsyncioTestCase):
    def make_db(self, tmp: Path, with_seed: bool = False) -> Database:
        seed_path = tmp / "missing-seed.json"
        if with_seed:
            seed_path = write_seed(
                seed_path,
                [
                    make_item("内置快照一号：离线也能读", "https://example.com/snap-1", hours_ago=2),
                    make_item("内置快照二号：离线也能读", "https://example.com/snap-2", hours_ago=3),
                ],
            )
        db = Database(tmp / "peek.db", seed_path=seed_path)
        db.init()
        return db

    async def test_successful_refresh_upserts_items_cleans_snapshots_and_sets_cooldowns(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp, with_seed=True)
            self.assertEqual(db.stats()["snapshot_items"], 2)
            manager = RefreshManager(db)
            live = [
                make_item("实时资讯一：新一代模型正式发布", "https://example.com/live-1", hours_ago=1, heat=70),
                make_item("实时资讯二：工具更新", "https://example.com/live-2", hours_ago=1, category="tool", heat=60),
            ]
            cross = make_item(
                "实时资讯一：新一代模型正式发布",
                "https://theverge.com/live-1",
                source_id="theverge_ai",
                source_name="The Verge · AI",
                category="model",
                hours_ago=1,
                heat=65,
            )
            results = all_ok({"openai": live, "theverge_ai": [cross]})
            startup_before = utc_now() - timedelta(seconds=1)

            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=results)) as fetch_mock:
                started = await manager.run_and_wait("manual")

            self.assertTrue(started)
            fetch_mock.assert_awaited_once()
            call_args, call_kwargs = fetch_mock.await_args
            self.assertEqual(call_args[0], {"fetch_window_days": 7, "default_window": "72h", "auto_refresh_minutes": 60})
            self.assertEqual(call_kwargs["skip_ids"], set())
            self.assertGreaterEqual(call_args[1], startup_before)

            last = db.last_run()
            self.assertEqual(last["status"], "ok")
            self.assertEqual(last["trigger"], "manual")
            self.assertEqual(last["new_count"], 2)
            self.assertEqual(last["updated_count"], 1)  # 同标题的第二条来源合并进已有条目，形成 2 源佐证
            self.assertEqual(last["total_seen"], 3)
            self.assertEqual(last["errors"], [])
            self.assertIsNotNone(last["finished_at"])
            self.assertGreaterEqual(last["duration_ms"], 0)

            self.assertFalse(manager.is_refreshing)
            snap = manager.state_snapshot()
            self.assertEqual(snap["last_status"], "ok")
            self.assertEqual(snap["last_new_count"], 2)
            self.assertEqual(snap["last_errors"], [])
            self.assertEqual(snap["trigger"], "manual")

            stats = db.stats()
            self.assertEqual(stats["snapshot_items"], 0)
            self.assertEqual(stats["live_items"], 2)
            self.assertEqual(stats["total_items"], 2)
            self.assertIsNotNone(stats["last_success_at"])
            payload = db.sources_payload()
            self.assertTrue(all(source["status"] == "ok" for source in payload))
            self.assertTrue(all(source["last_success_at"] for source in payload))
            self.assertEqual(db.get_facets(None)["multi_source"], 1)

            # 冷却期内的第二次刷新：GitHub 与 HN 进入 skip_ids
            results2 = [SourceResult(s.id, s.name, skipped=s.id in {"github_trending", "hackernews"}) for s in SOURCES]
            results2[0].items = [make_item("实时资讯三：新文章", "https://example.com/live-3", hours_ago=1)]
            results2[0].fetched_count = 1
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=results2)) as fetch_mock2:
                self.assertTrue(await manager.run_and_wait("auto"))
            self.assertEqual(fetch_mock2.await_args.kwargs["skip_ids"], {"github_trending", "hackernews"})
            last2 = db.last_run()
            self.assertEqual(last2["status"], "ok")
            self.assertEqual(last2["trigger"], "auto")
            self.assertEqual(last2["new_count"], 1)
            self.assertEqual(last2["total_seen"], 1)  # 被跳过的信源不计入 total_seen/状态覆盖
            # 跳过的信源仍保留上一轮成功状态
            statuses = {s["id"]: s["status"] for s in db.sources_payload()}
            self.assertEqual(statuses["github_trending"], "ok")
            self.assertEqual(statuses["hackernews"], "ok")
            self.assertFalse(manager.is_refreshing)

            manager.reset_cooldowns()
            self.assertIsNone(manager._github_last_attempt)
            self.assertIsNone(manager._hn_last_attempt)
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=all_ok())) as fetch_mock3:
                await manager.run_and_wait("manual")
            self.assertEqual(fetch_mock3.await_args.kwargs["skip_ids"], set())
            db.close()

    async def test_cooldown_skips_only_when_within_window(self):
        self.assertGreater(GITHUB_COOLDOWN_SECONDS, 0)
        self.assertGreater(HN_COOLDOWN_SECONDS, 0)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp)
            manager = RefreshManager(db)
            # 预置一个刚好超出 GitHub 冷却、仍在 HN 冷却内的上次尝试时间
            now = utc_now()
            manager._github_last_attempt = now - timedelta(seconds=GITHUB_COOLDOWN_SECONDS + 5)
            manager._hn_last_attempt = now - timedelta(seconds=HN_COOLDOWN_SECONDS - 5)
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=all_ok())) as fetch_mock:
                await manager.run_and_wait("manual")
            self.assertEqual(fetch_mock.await_args.kwargs["skip_ids"], {"hackernews"})
            db.close()

    async def test_partial_failure_with_enough_ok_sources_cleans_snapshots_and_marks_warn(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp, with_seed=True)
            manager = RefreshManager(db)
            ok_ids = ["openai", "huggingface", "mittr_ai", "theverge_ai", "wired_ai", "ars_ai"]
            results = []
            for source in SOURCES:
                if source.id in ok_ids:
                    items = [make_item("部分成功仍归档的文章", "https://example.com/partial-1", hours_ago=1)] if source.id == "openai" else []
                    results.append(ok(source.id, items))
                else:
                    results.append(fail(source.id, "HTTP 503"))
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=results)):
                self.assertTrue(await manager.run_and_wait("manual"))
            last = db.last_run()
            self.assertEqual(last["status"], "partial")
            self.assertEqual(last["new_count"], 1)
            self.assertEqual(len(last["errors"]), len(SOURCES) - 6)
            self.assertTrue(all("source_id" in e and "error" in e for e in last["errors"]))
            # 6 个成功源达到阈值：快照被清理
            self.assertEqual(db.stats()["snapshot_items"], 0)
            payload = {s["id"]: s for s in db.sources_payload()}
            self.assertEqual(payload["openai"]["status"], "ok")
            self.assertEqual(payload["github_trending"]["status"], "error")
            self.assertEqual(payload["github_trending"]["last_error"], "HTTP 503")
            # 部分成功也算一次成功运行
            self.assertEqual(db.last_success_run()["status"], "partial")

            # 第二轮：之前成功过的 openai 这次失败 → warn；从未成功的仍为 error
            results2 = []
            for source in SOURCES:
                if source.id == "openai":
                    results2.append(fail(source.id, "请求超时（超过 25 秒）"))
                elif source.id in {"huggingface", "mittr_ai", "theverge_ai", "wired_ai", "ars_ai", "ieee_ai"}:
                    results2.append(ok(source.id, []))
                else:
                    results2.append(ok(source.id, []))
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=results2)):
                await manager.run_and_wait("manual")
            payload2 = {s["id"]: s for s in db.sources_payload()}
            self.assertEqual(payload2["openai"]["status"], "warn")
            self.assertEqual(payload2["openai"]["last_error"], "请求超时（超过 25 秒）")
            self.assertEqual(payload2["openai"]["item_count"], 1)  # 失败不清空上一轮成功抓取的条数，界面按 warn 展示
            self.assertEqual(payload2["github_trending"]["status"], "ok")
            db.close()

    async def test_fewer_than_six_ok_sources_keeps_snapshots(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp, with_seed=True)
            manager = RefreshManager(db)
            ok_ids = {"openai", "huggingface", "mittr_ai", "theverge_ai", "wired_ai"}  # 只有 5 个
            results = []
            for source in SOURCES:
                if source.id in ok_ids:
                    results.append(ok(source.id, [make_item("少量成功不清理快照", "https://example.com/few-1", hours_ago=1)] if source.id == "openai" else []))
                else:
                    results.append(fail(source.id, "网络连接失败，请检查网络或代理"))
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=results)):
                await manager.run_and_wait("manual")
            last = db.last_run()
            self.assertEqual(last["status"], "partial")
            self.assertEqual(db.stats()["snapshot_items"], 2)  # 5 < 6，保留快照
            self.assertEqual(db.stats()["total_items"], 3)
            # 已取回的 5 个源仍正常入库，不浪费数据
            self.assertEqual(db.stats()["live_items"], 1)

            # 全部失败：status=error，快照同样保留，且不算 last_success_run
            results_all_fail = [fail(source.id, "HTTP 500") for source in SOURCES]
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=results_all_fail)):
                await manager.run_and_wait("manual")
            last2 = db.last_run()
            self.assertEqual(last2["status"], "error")
            self.assertEqual(db.stats()["snapshot_items"], 2)
            self.assertEqual(db.stats()["total_items"], 3)
            db.close()

    async def test_failed_source_with_partial_items_still_archives_them(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp)
            manager = RefreshManager(db)
            results = []
            for source in SOURCES:
                if source.id == "hackernews":
                    partial_item = make_item("HN 部分查询失败的条目", "https://example.com/hn-partial", hours_ago=1, measured=True, heat=72)
                    results.append(fail(source.id, "部分查询失败：HTTP 503", [partial_item]))
                else:
                    results.append(ok(source.id, []))
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=results)):
                await manager.run_and_wait("manual")
            last = db.last_run()
            self.assertEqual(last["status"], "partial")
            self.assertEqual(last["new_count"], 1)
            self.assertEqual(db.stats()["total_items"], 1)
            payload = {s["id"]: s for s in db.sources_payload()}
            self.assertEqual(payload["hackernews"]["status"], "error")
            db.close()

    async def test_fetch_exception_marks_run_error_and_recovers(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp)
            manager = RefreshManager(db)
            with patch("peek.service.fetch_all_sources", new=AsyncMock(side_effect=RuntimeError("kaboom"))), self.assertLogs(
                "peek.service", level="ERROR"
            ):
                self.assertTrue(await manager.run_and_wait("manual"))
            last = db.last_run()
            self.assertEqual(last["status"], "error")
            self.assertIsNotNone(last["finished_at"])
            self.assertEqual(last["errors"][0]["source_id"], "internal")
            self.assertIn("RuntimeError", last["errors"][0]["error"])
            self.assertFalse(manager.is_refreshing)
            self.assertEqual(manager.state_snapshot()["last_status"], "error")
            self.assertIsNone(db.last_success_run())
            # 兜底之后仍可再次启动并成功
            manager.reset_cooldowns()
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=all_ok())):
                self.assertTrue(manager.start("manual"))
                await manager._task
            self.assertEqual(db.last_run()["status"], "ok")
            db.close()

    async def test_cancelled_refresh_is_recorded_and_does_not_leave_running_row(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp)
            manager = RefreshManager(db)

            async def hang(*args, **kwargs):
                await asyncio.sleep(30)

            with patch("peek.service.fetch_all_sources", new=AsyncMock(side_effect=hang)):
                self.assertTrue(manager.start("manual"))
                await asyncio.sleep(0.02)
                self.assertTrue(manager.is_refreshing)
                manager._task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await manager._task
            last = db.last_run()
            self.assertIsNotNone(last)
            self.assertEqual(last["status"], "error")
            self.assertIsNotNone(last["finished_at"])
            self.assertEqual(last["errors"][0]["source_id"], "internal")
            self.assertIn("取消", last["errors"][0]["error"])
            self.assertFalse(manager.is_refreshing)
            # 收尾后可以立刻重新启动
            with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=all_ok())):
                self.assertTrue(await manager.run_and_wait("manual"))
            self.assertEqual(db.last_run()["status"], "ok")
            db.close()

    async def test_done_callbacks_fire_after_refresh_success_and_error(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp)
            try:
                manager = RefreshManager(db)
                calls: list[str] = []

                def wake() -> None:
                    calls.append("wake")

                manager.add_done_callback(wake)
                manager.add_done_callback(wake)  # 重复注册只保留一次

                with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=all_ok())):
                    self.assertTrue(await manager.run_and_wait("manual"))
                self.assertEqual(calls, ["wake"])

                with patch("peek.service.fetch_all_sources", new=AsyncMock(side_effect=RuntimeError("boom"))):
                    self.assertTrue(await manager.run_and_wait("manual"))
                # 刷新异常也要唤醒翻译队列，尝试处理已入库但尚未翻译的条目
                self.assertEqual(calls, ["wake", "wake"])
            finally:
                db.close()

    async def test_done_callback_exception_does_not_break_refresh_finish(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp)
            try:
                manager = RefreshManager(db)
                manager.add_done_callback(lambda: (_ for _ in ()).throw(RuntimeError("callback failed")))
                with patch("peek.service.fetch_all_sources", new=AsyncMock(return_value=all_ok())):
                    self.assertTrue(await manager.run_and_wait("manual"))
                self.assertFalse(manager.is_refreshing)
                self.assertEqual(db.last_run()["status"], "ok")
            finally:
                db.close()

    async def test_start_is_rejected_while_refreshing(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db = self.make_db(tmp)
            manager = RefreshManager(db)
            manager._refreshing = True
            self.assertFalse(manager.start("manual"))
            self.assertFalse(await manager.run_and_wait("manual"))
            self.assertEqual(db.last_run(), None)
            manager._refreshing = False
            db.close()


class SchedulerAndPlanTests(unittest.IsolatedAsyncioTestCase):
    def test_start_without_running_loop_returns_false(self):
        with tempfile.TemporaryDirectory() as td:
            db = Database(Path(td) / "peek.db", seed_path=Path(td) / "missing.json")
            db.init()
            manager = RefreshManager(db)
            self.assertFalse(manager.start("manual"))
            self.assertFalse(manager.is_refreshing)
            db.close()

    def test_next_refresh_at_respects_auto_refresh_setting_and_last_run(self):
        with tempfile.TemporaryDirectory() as td:
            db = Database(Path(td) / "peek.db", seed_path=Path(td) / "missing.json")
            db.init()
            before = utc_now()
            scheduled = next_refresh_at(db)
            after = utc_now()
            self.assertIsNotNone(scheduled)
            target = from_iso(scheduled)
            self.assertGreaterEqual(target, before + timedelta(minutes=60) - timedelta(seconds=1))
            self.assertLessEqual(target, after + timedelta(minutes=60) + timedelta(seconds=1))

            db.save_settings({**db.get_settings(), "auto_refresh_minutes": 0})
            self.assertIsNone(next_refresh_at(db))

            db.save_settings({**db.get_settings(), "auto_refresh_minutes": 30})
            finished = utc_now() - timedelta(hours=2)
            run_id = db.start_run("manual", to_iso(finished - timedelta(minutes=2)))
            db.finish_run(
                run_id,
                finished_at=to_iso(finished),
                status="ok",
                new_count=0,
                updated_count=0,
                total_seen=0,
                errors=[],
                duration_ms=1000,
            )
            self.assertEqual(from_iso(next_refresh_at(db)), finished.replace(microsecond=0) + timedelta(minutes=30))

            # 最近一条运行仍在 running（例如异常掉线）时，以当前时间兜底
            db.start_run("manual", to_iso(utc_now()))
            before2 = utc_now()
            target2 = from_iso(next_refresh_at(db))
            self.assertGreaterEqual(target2, before2 + timedelta(minutes=30) - timedelta(seconds=1))
            self.assertLessEqual(target2, utc_now() + timedelta(minutes=30) + timedelta(seconds=1))
            db.close()

    async def test_scheduler_loop_disabled_by_environment(self):
        with tempfile.TemporaryDirectory() as td:
            db = Database(Path(td) / "peek.db", seed_path=Path(td) / "missing.json")
            db.init()
            manager = RefreshManager(db)
            with patch.dict(os.environ, {"PEEK_DISABLE_AUTO_REFRESH": "1"}, clear=False):
                await asyncio.wait_for(scheduler_loop(manager, db), timeout=1.0)
            self.assertIsNone(db.last_run())
            db.close()

    async def test_scheduler_loop_starts_refresh_when_no_recent_success(self):
        """启动后 0.8 秒应触发一次 startup 刷新，之后进入 20 秒巡检循环（测试在首轮后取消）。"""
        with tempfile.TemporaryDirectory() as td:
            db = Database(Path(td) / "peek.db", seed_path=Path(td) / "missing.json")
            db.init()
            manager = RefreshManager(db)
            with patch.dict(os.environ, {"PEEK_DISABLE_AUTO_REFRESH": "0"}, clear=False), patch(
                "peek.service.fetch_all_sources", new=AsyncMock(return_value=all_ok())
            ) as fetch_mock, patch.object(service.asyncio, "sleep", wraps=asyncio.sleep) as sleep_mock:
                task = asyncio.create_task(scheduler_loop(manager, db))
                # 等待 startup 刷新完成，然后取消循环
                for _ in range(100):
                    await asyncio.sleep(0.02)
                    if fetch_mock.await_count >= 1 and not manager.is_refreshing:
                        break
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertGreaterEqual(fetch_mock.await_count, 1)
            last = db.last_run()
            self.assertIsNotNone(last)
            self.assertEqual(last["trigger"], "startup")
            self.assertEqual(last["status"], "ok")
            db.close()

    async def test_scheduler_loop_skips_startup_when_recent_success_exists(self):
        with tempfile.TemporaryDirectory() as td:
            db = Database(Path(td) / "peek.db", seed_path=Path(td) / "missing.json")
            db.init()
            recent = utc_now() - timedelta(minutes=5)
            run_id = db.start_run("manual", to_iso(recent - timedelta(seconds=5)))
            db.finish_run(
                run_id,
                finished_at=to_iso(recent),
                status="ok",
                new_count=0,
                updated_count=0,
                total_seen=0,
                errors=[],
                duration_ms=1000,
            )
            manager = RefreshManager(db)
            with patch.dict(os.environ, {"PEEK_DISABLE_AUTO_REFRESH": "0"}, clear=False), patch(
                "peek.service.fetch_all_sources", new=AsyncMock(return_value=all_ok())
            ) as fetch_mock:
                task = asyncio.create_task(scheduler_loop(manager, db))
                await asyncio.sleep(1.05)  # 越过 0.8s 的启动判断
                self.assertEqual(fetch_mock.await_count, 0)
                self.assertFalse(manager.is_refreshing)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            db.close()


if __name__ == "__main__":
    unittest.main()
