"""简报生成：把当前时间窗内的资讯整理成可直接复制到编辑器的 Markdown。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .catalog import CATEGORIES
from .config import CATEGORY_ORDER, WINDOW_OPTIONS
from .db import Database


WINDOW_LABELS = {
    "24h": "近 24 小时",
    "72h": "近 3 天",
    "168h": "近 7 天",
    "720h": "近 30 天",
    "all": "全部归档",
}


def _local_time(iso_value: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_value.replace("Z", "+00:00")).astimezone()
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_value


def _clean_summary(text: str, limit: int = 180) -> str:
    value = (text or "").replace("\r", " ").replace("\n", " ").strip()
    if len(value) > limit:
        value = value[: limit - 1].rstrip() + "…"
    return value


def _heat_note(item: dict[str, Any]) -> str:
    label = item["heat_detail"].get("label") or ("实测" if item["heat_measured"] else "时效估算")
    note = f"{item['heat']:.0f}/100（{label}）"
    if item["ref_count"] >= 2:
        note += f" · {item['ref_count']} 源佐证"
    return note


def _format_item(item: dict[str, Any], index: int) -> list[str]:
    published = _local_time(item["published_at"])
    tags = " ".join(f"#{tag}" for tag in item["tags"][:4])
    original_title = (item.get("title") or "").strip()
    chinese_title = (item.get("title_zh") or "").strip()
    title = chinese_title or original_title
    lines = [f"### {index}. {title}"]
    if chinese_title and original_title and chinese_title != original_title:
        lines.append(f"- 原题：{original_title}")
    lines.extend(
        [
            f"- 来源：{item['source']['name']} · {published}",
            f"- 热度：{_heat_note(item)}",
        ]
    )
    if tags:
        lines.append(f"- 标签：{tags}")
    # 优先使用中文概述；尚未译出时回退原文摘要，保证简报始终可用
    summary = _clean_summary(item.get("summary_zh") or item.get("summary") or "")
    if summary:
        lines.append(f"- 概述：{summary}")
    lines.append(f"- 原文：{item['url']}")
    if item["ref_count"] >= 2:
        extra_links = [
            ref for ref in item["refs"] if ref.get("url") and ref.get("url") != item["url"]
        ][:3]
        if extra_links:
            lines.append("- 其他佐证：" + "；".join(f"{ref.get('source_name', '来源')} {ref['url']}" for ref in extra_links))
    lines.append("")
    return lines


def build_digest(
    db: Database,
    *,
    window: str = "72h",
    category: str = "all",
    limit: int = 12,
    q: str = "",
    starred: bool = False,
) -> dict[str, Any]:
    """生成按柜格分组、兼顾各分类的 Markdown 简报。"""
    if window not in WINDOW_OPTIONS:
        window = "72h"
    window_hours = WINDOW_OPTIONS[window]
    if category not in CATEGORIES:
        category = "all"
    limit = max(1, min(int(limit), 40))
    now_local = datetime.now().astimezone()

    selected: list[dict[str, Any]] = []
    if category == "all":
        # 编辑式配比：每个柜格直接向数据库取热度最高的一组，先各取若干条，
        # 再按全局热度补足，避免单一话题刷屏；按分类查询也避免了全库前 400 条截断偏差。
        per_category = max(1, limit // 4)
        buckets: dict[str, list[dict[str, Any]]] = {}
        for cat in CATEGORY_ORDER:
            bucket, _ = db.list_items(window_hours=window_hours, category=cat, sort="heat", limit=limit, q=q, starred_only=starred)
            buckets[cat] = bucket
        selected_ids: set[int] = set()
        for cat in CATEGORY_ORDER:
            for item in buckets[cat][:per_category]:
                selected.append(item)
                selected_ids.add(item["id"])
        if len(selected) < limit:
            remainder = [
                item
                for cat in CATEGORY_ORDER
                for item in buckets[cat]
                if item["id"] not in selected_ids
            ]
            # 与数据库 sort=heat 的排序规则一致：热度降序，其次发布时间、编号降序
            remainder.sort(key=lambda item: (item["heat"], item["published_at"], item["id"]), reverse=True)
            for item in remainder:
                if len(selected) >= limit:
                    break
                selected.append(item)
                selected_ids.add(item["id"])
    else:
        pool, _ = db.list_items(window_hours=window_hours, category=category, sort="heat", limit=limit, q=q, starred_only=starred)
        selected = pool[:limit]

    selected = selected[:limit]
    by_category: dict[str, list[dict[str, Any]]] = {cat: [] for cat in CATEGORY_ORDER}
    for item in selected:
        by_category[item["category"]].append(item)

    window_label = WINDOW_LABELS.get(window, window)
    category_label = "全部柜格" if category == "all" else CATEGORIES[category]["label"]
    if starred:
        category_label = "收藏夹"
    if q:
        category_label += f" · 搜索「{q}」"
    generated = now_local.strftime("%Y-%m-%d %H:%M")
    filename = now_local.strftime("peek-brief-%Y%m%d-%H%M.md")

    lines: list[str] = [
        "# Peek · AI 圈情报简报",
        "",
        f"> 生成时间：{generated}（本地时间）  ",
        f"> 时间范围：{window_label} · 分类：{category_label}  ",
        f"> 本期精选 {len(selected)} 条，内容来自公开 RSS 与官方 API；标题与概述优先使用本机自动生成的中文译文，原文标题、原文链接与原始摘要保留以便核对。",
        "",
    ]
    if not selected:
        lines.extend(["当前筛选范围内还没有可归档的资讯。可以点「同步」抓取最新内容，或在设置里放大抓取时间范围。", ""])
    else:
        index = 1
        for cat in CATEGORY_ORDER:
            bucket = by_category[cat]
            if not bucket:
                continue
            meta = CATEGORIES[cat]
            lines.append(f"## {meta['label']} / {meta['en']}")
            lines.append("")
            for item in bucket:
                lines.extend(_format_item(item, index))
                index += 1
        lines.extend(
            [
                "---",
                "",
                "由 Peek 在本机自动归档生成。中文标题与中文概述由机器翻译自动生成，仅作选题参考；热度为社区互动实测或“时效 + 来源权重”估算，请以原文为准。",
                "",
            ]
        )

    return {
        "markdown": "\n".join(lines),
        "filename": filename,
        "count": len(selected),
        "window": window,
        "category": category,
        "scope": category_label,
        "generated_at": now_local.isoformat(),
    }