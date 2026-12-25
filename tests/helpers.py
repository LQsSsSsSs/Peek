"""测试公用的小工具：构造条目、快照与应用实例。"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from peek.app import create_app
from peek.textutil import canonicalize_url, to_iso, title_key, utc_now


def make_item(
    title: str = "OpenAI 发布新一代推理模型",
    url: str = "https://example.com/news/1",
    *,
    source_id: str = "openai",
    source_name: str = "OpenAI News",
    source_kind: str = "rss",
    hours_ago: float = 1.0,
    category: str = "model",
    heat: float = 60.0,
    measured: bool = False,
    summary: str = "这是一段用于测试的摘要。",
    tags: list[str] | None = None,
    refs: list[dict] | None = None,
    heat_detail: dict | None = None,
    author: str = "Peek Test",
    language: str = "zh",
    published_at: str | None = None,
) -> dict:
    canonical_url = canonicalize_url(url) or url
    published = published_at or to_iso(utc_now() - timedelta(hours=hours_ago))
    if refs is None:
        refs = [{"source_id": source_id, "source_name": source_name, "url": url, "role": "primary"}]
    if heat_detail is None:
        heat_detail = {
            "label": "GitHub 实测" if measured else "时效估算",
            "estimated": not measured,
            "basis": "测试用热度依据",
        }
    return {
        "title": title,
        "title_key": title_key(title),
        "summary": summary,
        "source_id": source_id,
        "source_name": source_name,
        "source_kind": source_kind,
        "url": url,
        "canonical_url": canonical_url,
        "author": author,
        "published_at": published,
        "category": category,
        "tags": tags or [],
        "heat": heat,
        "heat_measured": measured,
        "heat_detail": heat_detail,
        "refs": refs,
        "language": language,
    }


def write_seed(path: Path, items: list[dict]) -> Path:
    payload = {
        "app": "Peek",
        "app_version": "1.0.0",
        "generated_at": to_iso(utc_now()),
        "window_days": 7,
        "items": items,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def make_test_app(tmp_path: Path, *, seed_path: Path | None = None, enable_background: bool = False):
    """创建不依赖真实网络和真实 data/ 目录的测试应用。"""
    if seed_path is None:
        seed_path = tmp_path / "missing-seed.json"
    return create_app(
        db_path=tmp_path / "peek.db",
        seed_path=seed_path,
        enable_background=enable_background,
    )
