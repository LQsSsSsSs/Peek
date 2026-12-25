#!/usr/bin/env python3
"""Peek 启动入口：双击脚本或执行 `python run.py` 即可在本机打开。"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_PORT = 8765


def _fail(message: str) -> None:
    print(f"\n[Peek] {message}", file=sys.stderr)
    raise SystemExit(1)


def _peek_is_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.6) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            return payload.get("app") == "Peek"
    except (OSError, ValueError, urllib.error.URLError):
        return False


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _pick_port(preferred: int) -> int:
    for candidate in range(preferred, preferred + 30):
        if _port_free(candidate):
            return candidate
    _fail("从 8765 开始的连续端口都被占用，请关闭占用端口的程序后重试。")
    return preferred  # 不会执行到这里


def _open_browser_when_ready(port: int) -> None:
    url = f"http://127.0.0.1:{port}/"
    for _ in range(25):
        if _peek_is_running(port):
            try:
                webbrowser.open(url, new=2)
            except Exception:  # noqa: BLE001
                pass
            return
        time.sleep(0.25)


def main() -> None:
    if sys.version_info < (3, 11):
        _fail("需要 Python 3.11 或更高版本（FastAPI / Uvicorn 当前版本的要求）。请从 https://www.python.org/downloads/ 安装后重试。")

    parser = argparse.ArgumentParser(description="Peek：只在本机运行的 AI 圈情报收纳柜")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PEEK_PORT", DEFAULT_PORT)), help="本地端口，默认 8765")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    parser.add_argument("--data-dir", default=None, help="可选：指定数据目录（默认使用项目下的 data/）")
    parser.add_argument("--log-level", default="info", choices=["critical", "error", "warning", "info", "debug"])
    args = parser.parse_args()

    if args.data_dir:
        os.environ["PEEK_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())

    # 延迟导入：确保 --data-dir 在读取配置前已经写入环境变量。
    import uvicorn

    from peek.app import create_app
    from peek.config import DATA_DIR

    # 如果同一端口已经有 Peek 在运行，直接打开它，避免重复拉起后台抓取。
    if _peek_is_running(args.port):
        url = f"http://127.0.0.1:{args.port}/"
        print(f"[Peek] 已检测到正在运行的 Peek：{url}")
        if not args.no_browser and os.environ.get("PEEK_NO_BROWSER") != "1":
            try:
                webbrowser.open(url, new=2)
            except Exception:  # noqa: BLE001
                pass
        return

    port = _pick_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    print("")
    print("  PEEK / AI 圈 · 情报收纳柜")
    print("  ------------------------------------------")
    print(f"  本机地址 : {url}")
    print(f"  数据目录 : {DATA_DIR}")
    print("  数据只保存在这台电脑上；按 Ctrl+C 或关闭本窗口即可退出。")
    print("")

    app = create_app(enable_background=True)
    should_open = not args.no_browser and os.environ.get("PEEK_NO_BROWSER") != "1"
    if should_open:
        threading.Thread(target=_open_browser_when_ready, args=(port,), daemon=True).start()

    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level=args.log_level, access_log=False)
    except KeyboardInterrupt:
        print("\n[Peek] 已退出，档案柜已安全合上。")


if __name__ == "__main__":
    main()