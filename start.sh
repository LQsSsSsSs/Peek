#!/usr/bin/env bash
# Peek 一键启动（macOS / Linux）：只在项目目录内创建和使用 .venv，不修改系统 Python 环境。
# requirements.txt 变化时会自动重新校验/安装依赖（用 Python 计算 sha256，不依赖 shasum）。
set -euo pipefail
cd "$(dirname "$0")"

# 进程级隔离：只影响本次启动，不写入用户 site-packages 或全局 pip 缓存
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONPATH PYTHONHOME PIP_USER PIP_TARGET PIP_PREFIX || true
export PIP_REQUIRE_VIRTUALENV=1
export PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_NO_INPUT=1

if [ -n "${PYTHON:-}" ]; then
  PY="$PYTHON"
elif command -v python3 >/dev/null 2>&1; then
  PY="python3"
else
  echo "[Peek] 未找到 python3，请先安装 Python 3.11 或更高版本（Peek 不会修改系统环境）。" >&2
  exit 1
fi

if ! "$PY" -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "[Peek] 需要 Python 3.11 或更高版本，请升级后再运行 start.sh。" >&2
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[Peek] 首次运行：正在创建项目内虚拟环境 .venv …"
  if ! "$PY" -I -m venv .venv; then
    echo "[Peek] 创建虚拟环境失败。Debian/Ubuntu 用户可先执行：sudo apt install python3-venv" >&2
    exit 1
  fi
fi

if ! .venv/bin/python -I -c 'import sys,pathlib; cfg=pathlib.Path(".venv/pyvenv.cfg").read_text(encoding="utf-8",errors="ignore"); iso=any(line.replace(" ","").lower()=="include-system-site-packages=false" for line in cfg.splitlines()); sys.exit(0 if sys.version_info >= (3, 11) and iso else 1)'; then
  echo "[Peek] 检测到 .venv 不可用、版本低于 3.11 或未隔离系统包。请删除项目内的 .venv 目录后重新运行 start.sh；这不会影响系统 Python。" >&2
  exit 1
fi
export VIRTUAL_ENV="$PWD/.venv"

STAMP=".venv/.peek-deps.sha"
# 输出 no 表示依赖已是最新；否则输出本次 requirements.txt 的 sha256
NEED_INSTALL="$(.venv/bin/python -I - <<'PY'
import hashlib
from pathlib import Path

stamp = Path(".venv/.peek-deps.sha")
digest = hashlib.sha256(Path("requirements.txt").read_bytes()).hexdigest()
ok = stamp.exists() and stamp.read_text(encoding="utf-8").strip() == digest
print("no" if ok else digest)
PY
)"

if [ "$NEED_INSTALL" != "no" ]; then
  echo "[Peek] 正在向项目内 .venv 安装依赖（不写系统 Python、不写全局 pip 缓存；只在首次或 requirements.txt 变化时执行，需要联网）…"
  if ! .venv/bin/python -I -m pip install --no-cache-dir --disable-pip-version-check --no-input -q -r requirements.txt; then
    echo "[Peek] 依赖安装失败。请检查网络后重新运行 start.sh；Peek 没有向系统 Python 安装任何包。" >&2
    exit 1
  fi
  printf '%s' "$NEED_INSTALL" > "$STAMP"
fi

exec .venv/bin/python run.py "$@"