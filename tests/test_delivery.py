"""交付检查使用临时数据。"""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from peek.db import Database
from scripts.check_commit_msg import validate_commit_message

ROOT = Path(__file__).resolve().parents[1]


class DeliveryTests(unittest.TestCase):
    def test_unknown_ref(self):
        self.assertTrue(validate_commit_message("fix(db): 修正恢复校验\n\nRefs: specs/9999-missing"))

    def test_gate(self):
        from scripts.verify import checks
        self.assertEqual([cmd[2] for cmd in checks()], ["scripts/check_flow.py", "-m", "scripts/check_ui.py"])

    def test_index(self):
        index = (ROOT / "specs/README.md").read_text(encoding="utf8")
        for path in (ROOT / "specs").glob("[0-9]*/spec.md"):
            self.assertIn(path.parent.name, index)
        self.assertTrue((ROOT / "docs/工程/文档核查.md").is_file())

    def test_snapshot(self):
        from scripts.snapshot import copy_db
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = Database(root / "source.db", seed_path=root / "none")
            db.init()
            try:
                db.save_settings({**db.get_settings(), "default_window": "168h"})
                backup = copy_db(root / "source.db", root / "backup")
                restored = copy_db(backup, root / "restore")
                with self.assertRaises(FileExistsError):
                    copy_db(backup, root / "restore")
                self.assertEqual(db.get_settings()["default_window"], "168h")
                with closing(sqlite3.connect(restored)) as conn:
                    self.assertIn("168h", str(conn.execute("SELECT * FROM settings").fetchall()))
            finally:
                db.close()

    def test_invalid(self):
        from scripts.snapshot import copy_db
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sqlite3.connect(root / "other.db").close()
            with self.assertRaises(ValueError):
                copy_db(root / "other.db", root / "out")
            self.assertFalse((root / "out/peek.db").exists())

    def test_ui(self):
        from scripts.check_ui import fixture
        html = fixture()
        self.assertNotIn("/static/", html)
        self.assertIn("window.fetch", html)
        self.assertIn("PASS", html)

    def test_budget(self):
        guide = (ROOT / "docs/工程/设计与性能.md").read_text(encoding="utf8")
        for term in ("P95", "--surface", "390", "减少动态"):
            self.assertIn(term, guide)
