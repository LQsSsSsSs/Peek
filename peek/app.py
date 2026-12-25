"""FastAPI 本地服务：只监听 127.0.0.1，提供 JSON API 与静态前端。"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, StrictInt
from starlette.middleware.base import BaseHTTPMiddleware

from . import __version__  # noqa: F401
from .catalog import CATEGORIES
from .config import (
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    AUTO_REFRESH_OPTIONS,
    CATEGORY_ORDER,
    DATA_DIR,
    FETCH_WINDOW_OPTIONS,
    SEED_PATH,
    WEB_DIR,
    WINDOW_OPTIONS,
)
from .db import Database
from .digest import build_digest
from .service import RefreshManager, next_refresh_at, scheduler_loop
from .textutil import to_iso, utc_now
from .translate import TranslationManager

logger = logging.getLogger("peek.app")


class StarBody(BaseModel):
    # 严格布尔：只接受 JSON 的 true / false，避免 "yes" 之类的宽松转换
    starred: StrictBool


class SettingsBody(BaseModel):
    # 严格整数/字符串：拒绝 true、"7" 之类的宽松转换，参数类型不对直接 422
    fetch_window_days: StrictInt | None = Field(default=None)
    default_window: str | None = Field(default=None)
    auto_refresh_minutes: StrictInt | None = Field(default=None)


def _resolve_window(window: str | None, settings: dict[str, Any], *, starred_only: bool = False) -> tuple[str, int | None]:
    value = (window or (("all" if starred_only else None)) or settings["default_window"]).strip()
    if value in WINDOW_OPTIONS:
        return value, WINDOW_OPTIONS[value]
    match = re.fullmatch(r"(\d{1,4})h", value)
    if match:
        hours = int(match.group(1))
        if 1 <= hours <= 24 * 365:
            return value, hours
    raise HTTPException(status_code=400, detail=f"不支持的时间范围：{value}")


def _public_settings(db: Database) -> dict[str, Any]:
    settings = db.get_settings()
    return {
        **settings,
        "github_token_configured": bool(os.environ.get("GITHUB_TOKEN") or os.environ.get("PEEK_GITHUB_TOKEN")),
    }


def _build_bootstrap(
    db: Database,
    manager: RefreshManager,
    translation_manager: TranslationManager | None = None,
) -> dict[str, Any]:
    settings = _public_settings(db)
    stats = db.stats()
    sources = db.sources_payload()
    status_counts = {"ok": 0, "warn": 0, "error": 0, "idle": 0}
    for source in sources:
        status_counts[source["status"]] = status_counts.get(source["status"], 0) + 1
    stats["sources_total"] = len(sources)
    stats["sources_ok"] = status_counts["ok"]
    stats["sources_warn"] = status_counts["warn"]
    stats["sources_error"] = status_counts["error"]
    stats["sources_idle"] = status_counts["idle"]
    snapshot = manager.state_snapshot()
    translation_stats = stats.get("translation") or db.translation_stats()
    tm_state = translation_manager.state_snapshot() if translation_manager is not None else {
        "running": False,
        "started_at": None,
        "finished_at": None,
        "last_error": "",
    }
    translation = {**translation_stats, **tm_state, "enabled": os.environ.get("PEEK_DISABLE_TRANSLATION") != "1"}
    return {
        "app": {
            "name": APP_NAME,
            "version": APP_VERSION,
            "tagline": APP_TAGLINE,
        },
        "settings": settings,
        "stats": stats,
        "sources": sources,
        "refreshing": snapshot["refreshing"],
        "refresh_started_at": snapshot["started_at"],
        "translating": bool(tm_state["running"]),
        "translation": translation,
        "next_refresh_at": next_refresh_at(db),
        "server_time": to_iso(utc_now()),
        "options": {
            "fetch_window_days": list(FETCH_WINDOW_OPTIONS),
            "auto_refresh_minutes": list(AUTO_REFRESH_OPTIONS),
            "windows": list(WINDOW_OPTIONS.keys()),
            "categories": list(CATEGORY_ORDER),
        },
        "data_dir": str(db.path.parent),
    }


def create_app(
    *,
    db_path: Path | str | None = None,
    seed_path: Path | str | None = None,
    enable_background: bool = True,
) -> FastAPI:
    resolved_db_path = Path(db_path) if db_path is not None else Path(os.environ.get("PEEK_DATA_DIR", str(DATA_DIR))) / "peek.db"
    resolved_seed_path = Path(seed_path) if seed_path is not None else SEED_PATH
    web_dir = Path(WEB_DIR)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(resolved_db_path, resolved_seed_path)
        db.init()
        manager = RefreshManager(db)
        translation_manager = TranslationManager(db, should_wait=lambda: manager.is_refreshing)
        manager.add_done_callback(translation_manager.wake)
        app.state.db = db
        app.state.manager = manager
        app.state.translation_manager = translation_manager
        scheduler_task: asyncio.Task | None = None
        if enable_background:
            scheduler_task = asyncio.create_task(scheduler_loop(manager, db), name="peek-scheduler")
            if os.environ.get("PEEK_DISABLE_TRANSLATION") != "1":
                translation_manager.start()
        try:
            yield
        finally:
            if scheduler_task is not None:
                scheduler_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await scheduler_task
            if manager._task is not None and not manager._task.done():  # noqa: SLF001
                manager._task.cancel()  # noqa: SLF001
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await manager._task  # noqa: SLF001
            await translation_manager.stop()
            db.close()

    app = FastAPI(
        title="Peek",
        version=APP_VERSION,
        description="只在本机运行的 AI 圈资讯收纳柜",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    class SecurityHeadersMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next):
            response = await call_next(request)
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            if request.url.path == "/" or request.url.path.startswith("/api/"):
                response.headers.setdefault("Cache-Control", "no-store")
            return response

    app.add_middleware(SecurityHeadersMiddleware)

    if web_dir.exists():
        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

    def get_db(request: Request) -> Database:
        return request.app.state.db

    def get_manager(request: Request) -> RefreshManager:
        return request.app.state.manager

    def get_translation_manager(request: Request) -> TranslationManager:
        return request.app.state.translation_manager

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        index_path = web_dir / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=500, detail="前端文件缺失：web/index.html")
        return FileResponse(index_path, media_type="text/html; charset=utf-8")

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> FileResponse:
        return FileResponse(web_dir / "img" / "favicon.svg", media_type="image/svg+xml")

    @app.get("/api/health")
    async def health(request: Request) -> dict[str, Any]:
        db = get_db(request)
        return {
            "status": "ok",
            "app": APP_NAME,
            "version": APP_VERSION,
            "time": to_iso(utc_now()),
            "items": db.stats()["total_items"],
        }

    @app.get("/api/bootstrap")
    async def bootstrap(request: Request) -> dict[str, Any]:
        return _build_bootstrap(get_db(request), get_manager(request), get_translation_manager(request))

    @app.get("/api/items")
    async def list_items(
        request: Request,
        window: str | None = Query(default=None),
        category: str = Query(default="all"),
        sort: str = Query(default="heat"),
        q: str = Query(default="", max_length=80),
        starred: bool = Query(default=False),
        limit: int = Query(default=160, ge=1, le=400),
        offset: int = Query(default=0, ge=0, le=2_147_483_647),
    ) -> dict[str, Any]:
        db = get_db(request)
        settings = db.get_settings()
        window_value, window_hours = _resolve_window(window, settings, starred_only=starred)
        if category != "all" and category not in CATEGORIES:
            raise HTTPException(status_code=400, detail="未知分类")
        if sort not in ("heat", "latest", "added", "starred"):
            raise HTTPException(status_code=400, detail="未知排序方式")
        items, total = db.list_items(
            window_hours=window_hours,
            category=category,
            sort=sort,
            q=q,
            starred_only=starred,
            limit=limit,
            offset=offset,
        )
        facets = db.get_facets(window_hours, starred_only=starred)
        return {
            "items": items,
            "total": total,
            "facets": facets,
            "window": window_value,
            "window_hours": window_hours,
            "generated_at": to_iso(utc_now()),
        }

    @app.patch("/api/items/{item_id}/star")
    async def star_item(item_id: int, body: StarBody, request: Request) -> dict[str, Any]:
        db = get_db(request)
        item = db.set_star(item_id, body.starred)
        if item is None:
            raise HTTPException(status_code=404, detail="条目不存在")
        return {"item": item}

    @app.post("/api/refresh")
    async def refresh(request: Request) -> dict[str, Any]:
        manager = get_manager(request)
        started = manager.start("manual")
        return {
            "started": started,
            "reason": None if started else "正在同步中，请稍候",
            "refreshing": manager.is_refreshing,
            "started_at": manager.state_snapshot()["started_at"],
        }

    @app.post("/api/translate/retry")
    async def retry_translation(request: Request) -> dict[str, Any]:
        """手动补译：把失败条目放回待译队列，并唤醒后台翻译任务。"""
        db = get_db(request)
        tm = get_translation_manager(request)
        reset = db.reset_failed_translations()
        tm.wake()
        stats = db.translation_stats()
        return {"reset": reset, "pending": stats["pending"], "running": tm.is_running, "stats": stats}

    @app.put("/api/settings")
    async def update_settings(body: SettingsBody, request: Request) -> dict[str, Any]:
        db = get_db(request)
        manager = get_manager(request)
        tm = get_translation_manager(request)
        current = db.get_settings()
        next_settings = dict(current)
        if body.fetch_window_days is not None:
            if body.fetch_window_days not in FETCH_WINDOW_OPTIONS:
                raise HTTPException(status_code=400, detail="抓取范围只支持 1 / 3 / 7 / 14 / 30 天")
            next_settings["fetch_window_days"] = int(body.fetch_window_days)
        if body.default_window is not None:
            if body.default_window not in WINDOW_OPTIONS:
                raise HTTPException(status_code=400, detail="默认时间窗不受支持")
            next_settings["default_window"] = body.default_window
        if body.auto_refresh_minutes is not None:
            if body.auto_refresh_minutes not in AUTO_REFRESH_OPTIONS:
                raise HTTPException(status_code=400, detail="自动刷新间隔不受支持")
            next_settings["auto_refresh_minutes"] = int(body.auto_refresh_minutes)
        saved = db.save_settings(next_settings)
        refresh_started = False
        # 用户把“抓取范围”调大后自动补抓一次，减少手动操作。
        if saved["fetch_window_days"] > current["fetch_window_days"]:
            refresh_started = manager.start("settings")
        return {
            "settings": _public_settings(db),
            "refresh_started": refresh_started,
            "bootstrap": _build_bootstrap(db, manager, tm),
        }

    @app.get("/api/digest")
    async def digest(
        request: Request,
        window: str | None = Query(default=None),
        category: str = Query(default="all"),
        q: str = Query(default="", max_length=80),
        starred: bool = False,
        limit: int = Query(default=12, ge=1, le=40),
    ) -> dict[str, Any]:
        db = get_db(request)
        settings = db.get_settings()
        window_value, _ = _resolve_window(window, settings)
        if category != "all" and category not in CATEGORIES:
            raise HTTPException(status_code=400, detail="未知分类")
        return build_digest(db, window=window_value, category=category, limit=limit, q=q.strip(), starred=starred)

    @app.get("/api/export")
    async def export_all(request: Request) -> JSONResponse:
        db = get_db(request)
        items = db.all_items_for_export()
        now_local = datetime.now().astimezone()
        payload = {
            "app": APP_NAME,
            "version": APP_VERSION,
            "exported_at": now_local.isoformat(),
            "notice": "本文件由本机 Peek 导出，包含归档条目、中文标题与概述、原文链接与热度依据。",
            "settings": db.get_settings(),
            "count": len(items),
            "items": items,
        }
        filename = now_local.strftime("peek-archive-%Y%m%d-%H%M.json")
        return JSONResponse(
            payload,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    return app


# uvicorn 入口：uvicorn peek.app:app
app = create_app()