"""应用配置：路径、默认设置与可选的时间窗。"""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Peek"
APP_VERSION = "1.0.0"
APP_TAGLINE = "AI 圈 · 情报收纳柜"

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"

# 数据目录支持用环境变量改写，方便测试或多开一个独立档案柜。
DATA_DIR = Path(os.environ.get("PEEK_DATA_DIR", str(ROOT_DIR / "data"))).expanduser().resolve()
SEED_PATH = ROOT_DIR / "data" / "seed.json"

USER_AGENT = f"Peek/{APP_VERSION} (personal local RSS reader; respectful public API usage)"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765

# 设置项与允许值（后端也做校验，避免前端传入异常值）。
DEFAULT_SETTINGS: dict[str, str] = {
    "fetch_window_days": "7",
    "default_window": "72h",
    "auto_refresh_minutes": "60",
}
FETCH_WINDOW_OPTIONS = (1, 3, 7, 14, 30)
AUTO_REFRESH_OPTIONS = (0, 30, 60, 180)
# 展示时间窗 -> 小时数；all 表示不设时间上限。
WINDOW_OPTIONS: dict[str, int | None] = {
    "24h": 24,
    "72h": 72,
    "168h": 168,
    "720h": 720,
    "all": None,
}

CATEGORY_ORDER = ("model", "tool", "open_source", "industry")