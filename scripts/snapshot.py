"""手动备份和恢复均创建新目录，不替换现有数据库。"""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def copy_db(source: Path, directory: Path) -> Path:
    uri = source.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as src:
        tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"items", "settings", "runs", "source_status"} <= tables:
            raise ValueError("缺少 Peek 数据表")
        directory.mkdir(parents=True, exist_ok=False)
        temp = directory / "snapshot.partial"
        with closing(sqlite3.connect(temp)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("副本完整性检查失败")
        target = directory / "peek.db"
        temp.rename(target)
        return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("source", type=Path, help="来源数据库文件")
    parser.add_argument("directory", type=Path, help="新的输出目录")
    args = parser.parse_args()
    print(copy_db(args.source, args.directory))
