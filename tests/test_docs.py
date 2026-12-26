"""离线检查入口与相对链接。"""
import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def links(page):
    for link in re.findall(r"\]\(([^)\s]+)\)", page.read_text(encoding="utf8")):
        url = urlsplit(link)
        if not url.scheme and url.path:
            yield (page.parent / unquote(url.path)).resolve()


class DocsTests(unittest.TestCase):
    def test_entry(self):
        page = ROOT / "README.md"
        text = page.read_text(encoding="utf8")
        self.assertLessEqual(len(text.splitlines()), 90)
        self.assertIn("PEEK_DISABLE_TRANSLATION", text)
        self.assertIn(ROOT / "docs/README.md", set(links(page)))
        self.assertIn("备份", text)
        for name in ("start.bat", "./start.sh"):
            self.assertIn(name, text)
        self.assertIn(ROOT / "LICENSE", set(links(page)))
        preview = ROOT / "docs/screenshots/peek-preview.png"
        self.assertIn(preview, set(links(page)))
        self.assertTrue(preview.is_file())

    def test_links(self):
        docs = ROOT / "docs"
        pages = set(docs.rglob("*.md"))
        index = docs / "README.md"
        self.assertIn(docs / "档案/README.md", set(links(index)))
        reachable = {index}
        for _ in range(len(pages)):
            found = {target for p in reachable for target in links(p) if target in pages}
            if found <= reachable:
                break
            reachable.update(found)
        self.assertEqual(pages - reachable, set())
        for p in pages | set((ROOT / "specs").rglob("*.md")) | set(ROOT.glob("*.md")):
            for target in links(p):
                self.assertTrue(target.is_relative_to(ROOT) and target.exists(), f"{p} -> {target}")
