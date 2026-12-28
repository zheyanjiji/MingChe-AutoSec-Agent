"""从临时旧库验证备份、升级、失败回滚及可重复执行。"""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from backend import db


class Migration(unittest.TestCase):
    def test_upgrade(self):
        """模拟旧任务，注入一次脚本中断后恢复并重试。"""
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(db, "DB", Path(folder) / "old.db"),
        ):
            with closing(db.db()) as c, c:
                c.executescript((db.ROOT / "backend/migrations/003.sql").read_text())
                for i, status in enumerate(["completed", "failed", "running"]):
                    c.execute(
                        "INSERT INTO runs(id,status,summary) VALUES(?,?,?)",
                        (str(i), status, "{}"),
                    )
                c.execute("INSERT INTO events(run_id,stage) VALUES('0','report')")
                c.execute("UPDATE settings SET timeout=18")
            original = Path.read_text

            def fail(path, *args, **kwargs):
                """模拟迁移读取失败。"""
                if path.name == "005.sql":
                    raise OSError()
                return original(path, *args, **kwargs)

            with patch.object(Path, "read_text", fail), self.assertRaises(OSError):
                db.migrate()
            with db.transaction() as c:
                self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 0)
            db.migrate()
            db.migrate()
            with db.transaction() as c:
                self.assertEqual(c.execute("SELECT count(*) FROM revisions").fetchone()[0], 3)
                self.assertEqual(
                    c.execute("SELECT status FROM runs WHERE id='2'").fetchone()[0], "failed"
                )
                self.assertEqual(
                    c.execute("SELECT run_id FROM events WHERE id=1").fetchone()[0], "0"
                )
                self.assertEqual(db.timeout(), 18)
            with (
                closing(sqlite3.connect(next(Path(folder).glob("*.bak")))) as src,
                closing(sqlite3.connect(Path(folder) / "restored.db")) as dst,
            ):
                src.backup(dst)
                self.assertEqual(
                    dst.execute("SELECT status FROM runs WHERE id='2'").fetchone()[0], "running"
                )
