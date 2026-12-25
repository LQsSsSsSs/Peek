#!/usr/bin/env python3
"""生成随包附带的只读情报快照 data/seed.json。

用法（在项目根目录执行）：
    # 方式一：使用现有的本机档案柜
    .venv/bin/python scripts/build_seed.py --db data/peek.db

    # 方式二：现场抓取一轮最新公开信源，再写入 data/seed.json（推荐，可复现）
    .venv/bin/python scripts/build_seed.py --refresh

说明：
- 快照只用于“第一次打开还没联网同步”时展示内容，首次真实同步成功后，
  Peek 会自动清理未被收藏的快照条目（见 peek/service.py）。
- 所有条目都来自公开 RSS/Atom 与官方 API，保留原始链接与热度依据。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


async def _refresh_into_temp(data_dir: Path, window_days: int) -> dict:
    """在临时数据目录里执行一轮真实抓取，返回运行摘要。"""
    os.environ["PEEK_DATA_DIR"] = str(data_dir)
    os.environ["PEEK_DISABLE_AUTO_REFRESH"] = "1"

    from peek.config import SEED_PATH  # noqa: PLC0415
    from peek.db import Database  # noqa: PLC0415
    from peek.service import RefreshManager  # noqa: PLC0415

    db = Database(data_dir / "peek.db", seed_path=SEED_PATH)
    db.init()
    # 抓取回溯天数写入临时库设置，确保快照覆盖的天数与声明一致
    db.save_settings({**db.get_settings(), "fetch_window_days": window_days})
    manager = RefreshManager(db)
    await manager.run_and_wait("seed-build")
    run = db.last_run() or {}
    stats = db.stats()
    items = db.dump_for_seed()
    db.close()
    return {"run": run, "stats": stats, "items": items}


def _dump_existing(db_path: Path) -> list[dict]:
    from peek.db import Database  # noqa: PLC0415

    if not db_path.exists():
        raise SystemExit(f"找不到数据库：{db_path}（可改用 --refresh 现场抓取）")
    # 读取已有档案柜时故意指向一个不存在的 seed 路径：避免把旧 seed.json 又导入用户的库
    db = Database(db_path, seed_path=db_path.parent / "__peek_no_seed__.json")
    db.init()
    items = db.dump_for_seed()
    db.close()
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 Peek 的内置情报快照 data/seed.json")
    parser.add_argument("--refresh", action="store_true", help="现场抓取一轮公开信源后生成快照")
    parser.add_argument("--db", default=str(ROOT / "data" / "peek.db"), help="已有档案柜路径（非 --refresh 模式）")
    parser.add_argument("--out", default=str(ROOT / "data" / "seed.json"), help="输出的 seed.json 路径")
    parser.add_argument("--window-days", type=int, default=7, choices=[1, 3, 7, 14, 30], help="快照覆盖的抓取回溯天数")
    parser.add_argument("--limit", type=int, default=0, help="最多写入多少条（0 表示全部）")
    args = parser.parse_args()

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if args.refresh:
        temp_dir = Path(tempfile.mkdtemp(prefix="peek-seed-"))
        try:
            result = asyncio.run(_refresh_into_temp(temp_dir, args.window_days))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        run = result["run"]
        items = result["items"]
        print(f"抓取状态：{run.get('status')}，新增 {run.get('new_count')} 条，错误 {len(run.get('errors') or [])} 个，耗时 {run.get('duration_ms')} ms")
        for error in run.get("errors") or []:
            print(f"  ! {error.get('name')}: {error.get('error')}")
        if run.get("status") not in {"ok", "partial"} or not items:
            print("抓取结果不足以生成有效快照，已中止。", file=sys.stderr)
            return 1
        generated_note = "由 scripts/build_seed.py --refresh 现场抓取生成"
    else:
        items = _dump_existing(Path(args.db))
        print(f"读取已有档案柜：{len(items)} 条实时条目")
        generated_note = "由 scripts/build_seed.py 从本机档案柜导出"

    if args.limit and args.limit > 0:
        items = items[: args.limit]

    # 延迟导入：--refresh 模式下环境变量已经设置完毕
    from peek import __version__  # noqa: PLC0415
    from peek.catalog import SOURCES  # noqa: PLC0415
    from peek.textutil import to_iso, utc_now  # noqa: PLC0415

    payload = {
        "app": "Peek",
        "app_version": __version__,
        "generated_at": to_iso(utc_now()),
        "window_days": args.window_days,
        "source_count": len(SOURCES),
        "notice": (
            "内置快照：仅用于首次打开 Peek 且尚未完成在线同步时展示，所有条目均来自公开 RSS/Atom "
            "与官方 API 并保留原文链接。首次在线同步成功后，未收藏的快照会被实时内容替换。"
        ),
        "generated_note": generated_note,
        "items": items,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = out_path.stat().st_size / 1024
    print(f"已写入 {out_path}：{len(items)} 条，{size_kb:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())