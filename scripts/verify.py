"""在仓库根目录运行交付门禁，遇错停止。"""
import subprocess
import sys
from pathlib import Path


def checks():
    py = [sys.executable, "-B"]
    return [py + args for args in [
        ["scripts/check_flow.py"], ["-m", "unittest", "discover", "-s", "tests", "-v"],
        ["scripts/check_ui.py"],
    ]]


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    hooks = subprocess.check_output(["git", "config", "--local", "--get", "core.hooksPath"],
                                    cwd=root, text=True).strip()
    if hooks != ".githooks":
        raise SystemExit("请执行 git config --local core.hooksPath .githooks")
    for cmd in checks():
        subprocess.run(cmd, cwd=root, check=True)
