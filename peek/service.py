"""刷新编排与后台调度。

没有引入 APScheduler：这里只有一个固定间隔的异步定时任务，
用 asyncio 循环 + 数据库里的 run 记录即可，避免为单个定时器增加二十多个传递依赖。
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta
from typing import Any, Callable

from .config import USER_AGENT  # noqa: F401  (保持配置入口集中)
from .db import Database
from .ingest import SourceResult, fetch_all_sources
from .textutil import from_iso, to_iso, utc_now

logger = logging.getLogger("peek.service")

GITHUB_COOLDOWN_SECONDS = 180
HN_COOLDOWN_SECONDS = 20


class RefreshManager:
    def __init__(self, db: Database):
        self.db = db
        self._task: asyncio.Task | None = None
        self._refreshing = False
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._trigger: str | None = None
        self._last_status: str | None = None
        self._last_new_count = 0
        self._last_errors: list[dict[str, str]] = []
        self._github_last_attempt: datetime | None = None
        self._hn_last_attempt: datetime | None = None
        self._done_callbacks: list[Callable[[], None]] = []

    def add_done_callback(self, callback: Callable[[], None]) -> None:
        """注册刷新结束后的回调（例如唤醒中文翻译队列）。"""
        if callback not in self._done_callbacks:
            self._done_callbacks.append(callback)

    def _notify_done(self) -> None:
        for callback in list(self._done_callbacks):
            try:
                callback()
            except Exception:  # noqa: BLE001 - 回调失败不能影响刷新收尾
                logger.exception("刷新结束回调执行失败")

    @property
    def is_refreshing(self) -> bool:
        return self._refreshing

    def state_snapshot(self) -> dict[str, Any]:
        return {
            "refreshing": self._refreshing,
            "started_at": self._started_at,
            "finished_at": self._finished_at,
            "trigger": self._trigger,
            "last_status": self._last_status,
            "last_new_count": self._last_new_count,
            "last_errors": self._last_errors,
        }

    def reset_cooldowns(self) -> None:
        """仅供测试使用：清空对公共 API 的节流时间。"""
        self._github_last_attempt = None
        self._hn_last_attempt = None

    def start(self, trigger: str = "manual") -> bool:
        """启动一次后台刷新；若已在刷新则返回 False（不排队、不重复请求）。"""
        if self._refreshing or (self._task is not None and not self._task.done()):
            return False
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        self._refreshing = True
        self._started_at = to_iso(utc_now())
        self._trigger = trigger
        self._last_errors = []
        self._task = loop.create_task(self._run(trigger))
        return True

    async def run_and_wait(self, trigger: str = "manual") -> bool:
        """执行一次刷新并等待完成（用于命令行预热与测试）。"""
        if not self.start(trigger):
            return False
        if self._task is not None:
            await self._task
        return True

    async def _run(self, trigger: str) -> None:
        started_perf = time.perf_counter()
        now = utc_now()
        started_iso = to_iso(now)
        run_id = self.db.start_run(trigger, started_iso)
        new_count = 0
        updated_count = 0
        ok_sources = 0
        errors: list[dict[str, str]] = []
        all_items: list[dict[str, Any]] = []

        try:
            settings = self.db.get_settings()
            skip_ids: set[str] = set()
            if self._github_last_attempt is not None and (now - self._github_last_attempt).total_seconds() < GITHUB_COOLDOWN_SECONDS:
                skip_ids.add("github_trending")
            else:
                self._github_last_attempt = now
            if self._hn_last_attempt is not None and (now - self._hn_last_attempt).total_seconds() < HN_COOLDOWN_SECONDS:
                skip_ids.add("hackernews")
            else:
                self._hn_last_attempt = now

            results = await fetch_all_sources(settings, now, skip_ids=skip_ids)
            finished = utc_now()
            finished_iso = to_iso(finished)

            for result in results:
                if result.skipped:
                    continue
                self.db.record_source_result(
                    result.source_id,
                    result.name,
                    ok=result.error is None,
                    error=result.error or "",
                    item_count=result.fetched_count,
                    latency_ms=result.latency_ms,
                    now_iso=finished_iso,
                )
                if result.error:
                    errors.append({"source_id": result.source_id, "name": result.name, "error": result.error})
                else:
                    ok_sources += 1
                    all_items.extend(result.items)

            # 失败的信源也可能返回了部分条目（例如 HN 某一条查询失败），仍然归档，不浪费已取回的数据。
            for result in results:
                if not result.skipped and result.error and result.items:
                    all_items.extend(result.items)

            new_count, updated_count = self.db.upsert_items(all_items, finished_iso)
            # 至少 6 个信源成功时才清理未收藏的快照，避免断网时把内置快照误删。
            removed_snapshots = self.db.remove_unstarred_snapshots() if ok_sources >= 6 else 0

            if errors and ok_sources > 0:
                status = "partial"
            elif errors and ok_sources == 0:
                status = "error"
            else:
                status = "ok"

            duration_ms = int((time.perf_counter() - started_perf) * 1000)
            self.db.finish_run(
                run_id,
                finished_at=finished_iso,
                status=status,
                new_count=new_count,
                updated_count=updated_count,
                total_seen=len(all_items),
                errors=errors,
                duration_ms=duration_ms,
            )
            self._last_status = status
            self._last_new_count = new_count
            self._last_errors = errors
            self._finished_at = finished_iso
            logger.info(
                "刷新完成 trigger=%s status=%s 新入库=%s 更新=%s 抓取=%s 清理快照=%s 用时=%sms 错误源=%s",
                trigger,
                status,
                new_count,
                updated_count,
                len(all_items),
                removed_snapshots,
                duration_ms,
                len(errors),
            )
        except asyncio.CancelledError:
            # 应用退出或任务被取消时也要收尾，否则 runs 表会残留一条永远 running 的记录。
            finished_iso = to_iso(utc_now())
            duration_ms = int((time.perf_counter() - started_perf) * 1000)
            errors = [{"source_id": "internal", "name": "抓取流程", "error": "任务被取消（应用退出或重启）"}]
            try:
                self.db.finish_run(
                    run_id,
                    finished_at=finished_iso,
                    status="error",
                    new_count=new_count,
                    updated_count=updated_count,
                    total_seen=len(all_items),
                    errors=errors,
                    duration_ms=duration_ms,
                )
            except Exception:  # noqa: BLE001
                logger.exception("写入取消记录时再次异常")
            self._last_status = "error"
            self._last_new_count = new_count
            self._last_errors = errors
            self._finished_at = finished_iso
            raise
        except Exception as exc:  # noqa: BLE001 - 后台任务必须兜底，避免静默死亡
            logger.exception("刷新流程异常")
            finished_iso = to_iso(utc_now())
            duration_ms = int((time.perf_counter() - started_perf) * 1000)
            errors = [{"source_id": "internal", "name": "抓取流程", "error": f"内部错误：{type(exc).__name__}"}]
            try:
                self.db.finish_run(
                    run_id,
                    finished_at=finished_iso,
                    status="error",
                    new_count=new_count,
                    updated_count=updated_count,
                    total_seen=len(all_items),
                    errors=errors,
                    duration_ms=duration_ms,
                )
            except Exception:  # noqa: BLE001
                logger.exception("写入刷新失败记录时再次异常")
            self._last_status = "error"
            self._last_new_count = new_count
            self._last_errors = errors
            self._finished_at = finished_iso
        finally:
            self._refreshing = False
            # 无论成功、部分成功还是失败，都唤醒翻译队列处理仍为 pending 的条目
            self._notify_done()


def next_refresh_at(db: Database) -> str | None:
    settings = db.get_settings()
    minutes = int(settings["auto_refresh_minutes"])
    if minutes <= 0:
        return None
    last_run = db.last_run()
    base: datetime | None = None
    if last_run and last_run.get("finished_at"):
        try:
            base = from_iso(last_run["finished_at"])
        except ValueError:
            base = None
    if base is None:
        base = utc_now()
    return to_iso(base + timedelta(minutes=minutes))


async def scheduler_loop(manager: RefreshManager, db: Database) -> None:
    """启动后按需刷新；之后按用户设置的间隔自动同步。"""
    if os.environ.get("PEEK_DISABLE_AUTO_REFRESH") == "1":
        return
    await asyncio.sleep(0.8)
    try:
        last_success = db.last_success_run()
        now = utc_now()
        need_startup = True
        if last_success and last_success.get("finished_at"):
            try:
                age = (now - from_iso(last_success["finished_at"])).total_seconds()
                need_startup = age > 30 * 60
            except ValueError:
                need_startup = True
        if need_startup:
            manager.start("startup")
    except Exception:  # noqa: BLE001
        logger.exception("启动刷新判断失败")

    while True:
        await asyncio.sleep(20)
        try:
            settings = db.get_settings()
            minutes = int(settings["auto_refresh_minutes"])
            if minutes <= 0 or manager.is_refreshing:
                continue
            now = utc_now()
            last_run = db.last_run()
            last_success = db.last_success_run()
            if last_run and last_run.get("finished_at"):
                try:
                    if (now - from_iso(last_run["finished_at"])).total_seconds() < minutes * 60:
                        continue
                except ValueError:
                    pass
            if last_success and last_success.get("finished_at"):
                try:
                    if (now - from_iso(last_success["finished_at"])).total_seconds() < minutes * 60:
                        continue
                except ValueError:
                    pass
            manager.start("auto")
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.exception("自动刷新循环异常")