"""用本机 Chromium 的无头模式运行隔离的离线界面。"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def fixture():
    html = (WEB / "index.html").read_text(encoding="utf8")
    app = (WEB / "js/app.js").read_text(encoding="utf8")
    suite = (WEB.parent / "tests/ui.js").read_text(encoding="utf8")
    script = app.rstrip().removesuffix("initApp();") + "\n" + suite
    return html.replace('<script type="module" src="/static/js/app.js"></script>',
                        "<script>" + script + "</script>").replace("/static/", WEB.as_uri() + "/")


def run():
    browser = os.getenv("PEEK_BROWSER") or next((p for p in (
        shutil.which("chromium"), shutil.which("google-chrome"), shutil.which("msedge"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ) if p and Path(p).is_file()), None)
    if not browser:
        raise SystemExit("请用 PEEK_BROWSER 指定 Chrome 或 Edge")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "ui.html"
        page.write_text(fixture(), encoding="utf8")
        for width in (1280, 390):
            cmd = [browser, "--headless", "--disable-background-networking", "--no-first-run",
                   "--disable-sync", "--host-resolver-rules=MAP * ~NOTFOUND",
                   f"--user-data-dir={tmp}/profile", f"--window-size={width},844",
                   "--virtual-time-budget=1500", "--dump-dom", page.as_uri()]
            result = subprocess.run(cmd, capture_output=True, timeout=40)
            dom = result.stdout.decode("utf8", "replace")
            if 'data-result="PASS"' not in dom:
                raise SystemExit(dom[:400] + result.stderr.decode("utf8", "replace")[-350:])
            print(width, dom.split('data-ms="')[1].split('"')[0], "ms P95")


if __name__ == "__main__":
    run()
