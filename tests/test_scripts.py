"""脚本级回归测试：build_seed.py 从已有档案柜导出时不污染原库，并遵守数量/字段约定。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from peek.db import Database
from tests.helpers import make_item

ROOT = Path(__file__).resolve().parent.parent


class BuildSeedScriptTests(unittest.TestCase):
    def run_script(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_seed.py"), *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_dump_existing_db_does_not_import_old_seed_into_empty_db(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db_path = tmp / "empty.db"
            db = Database(db_path, seed_path=tmp / "missing.json")
            db.init()
            db.close()
            out = tmp / "out.json"
            proc = self.run_script("--db", str(db_path), "--out", str(out))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            seed = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(seed["items"], [])
            # 原库必须仍然是空的，不能被旧 seed 悄悄填充
            check = Database(db_path, seed_path=tmp / "missing.json")
            check.init()
            self.assertEqual(check.stats()["total_items"], 0)
            check.close()

    def test_dump_existing_db_limit_and_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            db_path = tmp / "archive.db"
            db = Database(db_path, seed_path=tmp / "missing.json")
            db.init()
            db.upsert_items(
                [
                    make_item("脚本导出测试条目一", "https://example.com/s1", heat=80, hours_ago=1),
                    make_item("脚本导出测试条目二", "https://example.com/s2", heat=70, hours_ago=2),
                    make_item("脚本导出测试条目三", "https://example.com/s3", heat=60, hours_ago=3),
                ],
                "2026-12-23T00:00:00Z",
            )
            db.close()
            out = tmp / "seed.json"
            proc = self.run_script("--db", str(db_path), "--out", str(out), "--limit", "2", "--window-days", "14")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            seed = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(seed["app"], "Peek")
            self.assertEqual(seed["window_days"], 14)
            self.assertEqual(seed["source_count"], 16)
            self.assertEqual(len(seed["items"]), 2)
            self.assertEqual([item["title"] for item in seed["items"]], ["脚本导出测试条目一", "脚本导出测试条目二"])
            self.assertIn("从本机档案柜导出", seed["generated_note"])
            self.assertTrue(all("refs" in item and "heat_detail" in item for item in seed["items"]))
            # 再验证 --db 不存在时给出清晰报错
            missing = self.run_script("--db", str(tmp / "missing.db"), "--out", str(out))
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("找不到数据库", missing.stderr)

    def test_bundled_seed_is_valid_and_clean(self):
        seed_path = ROOT / "data" / "seed.json"
        self.assertTrue(seed_path.exists())
        seed = json.loads(seed_path.read_text(encoding="utf-8"))
        self.assertEqual(seed["app"], "Peek")
        self.assertEqual(seed["source_count"], 16)
        self.assertEqual(seed["window_days"], 7)
        self.assertGreaterEqual(len(seed["items"]), 50)
        self.assertLessEqual(seed_path.stat().st_size, 1024 * 1024)
        categories = {"model", "tool", "open_source", "industry"}
        for item in seed["items"]:
            self.assertIn(item["category"], categories)
            self.assertTrue(item["url"].startswith("https://"))
            self.assertTrue(item["refs"])
            self.assertGreater(item["heat"], 0)


if __name__ == "__main__":
    unittest.main()
