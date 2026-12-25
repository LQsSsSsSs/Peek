@echo off
rem Peek 一键启动（Windows）：只在项目目录内创建和使用 .venv，不修改系统 PATH、注册表或全局 Python 环境。
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "PEEK_ROOT=%CD%"
set "VENV_DIR=%PEEK_ROOT%\.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"

rem ===== 进程级环境隔离：只对本次启动的 cmd 窗口生效，退出即恢复 =====
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH="
set "PYTHONHOME="
set "PIP_REQUIRE_VIRTUALENV=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "PIP_NO_INPUT=1"
set "PIP_USER="
set "PIP_TARGET="
set "PIP_PREFIX="

if exist "%VENV_PY%" goto check_venv

echo [Peek] 首次运行：正在查找本机 Python 3.11+ 并创建项目内虚拟环境 .venv ...
call :find_base_python
if not defined BASE_PY (
  echo.
  echo [Peek] 未找到可用的 Python 3.11+。Peek 不会自动修改系统环境，请先安装 Python 3.11+（安装时勾选 "Add Python to PATH"），再重新双击 start.bat。
  goto fail
)
echo [Peek] 使用基础解释器：%BASE_PY%
"%BASE_PY%" -I -m venv "%VENV_DIR%"
if not exist "%VENV_PY%" (
  echo.
  echo [Peek] 创建项目内虚拟环境 .venv 失败。请确认该 Python 带有 venv 模块，并且当前项目目录可写。
  goto fail
)

:check_venv
rem 确认 .venv 属于本项目、Python 版本合格，并且没有开启 system-site-packages
"%VENV_PY%" -I -c "import sys,pathlib; cfg=pathlib.Path('.venv/pyvenv.cfg').read_text(encoding='utf-8',errors='ignore'); iso=any(line.replace(' ','').lower()=='include-system-site-packages=false' for line in cfg.splitlines()); sys.exit(0 if sys.version_info >= (3,11) and sys.platform == 'win32' and pathlib.Path(sys.prefix).resolve() == pathlib.Path('.venv').resolve() and iso else 1)" >nul 2>nul
if errorlevel 1 (
  echo.
  echo [Peek] 检测到 .venv 不可用、版本低于 3.11 或未隔离系统包。请删除项目内的 .venv 目录后重新双击 start.bat；这不会影响系统 Python。
  goto fail
)
set "VIRTUAL_ENV=%VENV_DIR%"

rem 用 requirements.txt 的 sha256 作为依赖指纹：依赖没变就跳过安装，变了才向项目内 .venv 重装
"%VENV_PY%" -I -c "import hashlib,pathlib,sys; stem=pathlib.Path('.venv/.peek-deps.sha'); digest=hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest(); sys.exit(0 if stem.exists() and stem.read_text(encoding='utf-8').strip()==digest else 1)"
if not errorlevel 1 goto run

echo [Peek] 正在向项目内 .venv 安装依赖（不写系统 Python、不使用全局缓存，只在首次或 requirements.txt 变化时执行，需要联网）...
"%VENV_PY%" -I -m pip install --no-cache-dir --disable-pip-version-check --no-input --only-binary=:all: -q -r requirements.txt
if errorlevel 1 (
  echo.
  echo [Peek] 依赖安装失败。请检查网络后重新双击 start.bat；Peek 没有向系统 Python 安装任何包。
  goto fail
)
"%VENV_PY%" -I -c "import hashlib,pathlib; pathlib.Path('.venv/.peek-deps.sha').write_text(hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest(), encoding='utf-8')"

:run
echo [Peek] 运行环境：项目内虚拟环境 %VENV_DIR%
"%VENV_PY%" run.py %*
if errorlevel 1 (
  echo.
  echo [Peek] 启动失败，请查看上方提示。
  goto fail
)
exit /b 0

:find_base_python
set "BASE_PY="
rem 优先使用官方 py 启动器（若存在）
where py >nul 2>nul
if not errorlevel 1 (
  for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do call :accept_python "%%P"
)
if defined BASE_PY exit /b 0
rem 再依次检查 PATH 中的 python / python3，自动跳过应用商店占位别名与临时沙箱运行时
for /f "delims=" %%P in ('where python 2^>nul') do call :accept_python "%%P"
if defined BASE_PY exit /b 0
for /f "delims=" %%P in ('where python3 2^>nul') do call :accept_python "%%P"
exit /b 0

:accept_python
if defined BASE_PY exit /b 0
set "CAND=%~1"
if not exist "%CAND%" exit /b 0
if /i not "%CAND:\WindowsApps\=%"=="%CAND%" exit /b 0
if /i not "%CAND:sandbox_runtime=%"=="%CAND%" exit /b 0
"%CAND%" -I -c "import sys; sys.exit(0 if sys.version_info >= (3,11) and sys.platform == 'win32' else 1)" >nul 2>nul
if errorlevel 1 exit /b 0
set "BASE_PY=%CAND%"
exit /b 0

:fail
echo.
pause
exit /b 1