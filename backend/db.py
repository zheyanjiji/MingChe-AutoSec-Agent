"""管理本地数据库和任务状态变更。"""

import os
import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.getenv("CHENGMING_DB", ROOT / ".local/runs.db"))


def db():
    """创建按字段名访问的短连接。"""
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


@asynccontextmanager
async def startup(_):
    """幂等初始化表并标记上次意外中断的任务。"""
    DB.parent.mkdir(exist_ok=True)
    with closing(db()) as c, c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, timeout INTEGER);
        INSERT OR IGNORE INTO settings VALUES(1,30);
        CREATE TABLE IF NOT EXISTS runs(
          id TEXT PRIMARY KEY, name TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
          status TEXT, summary TEXT, checks TEXT, message TEXT);
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY, run_id TEXT, stage TEXT, message TEXT,
          at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS stream ON events(run_id,id);
        """)
        for row in c.execute("SELECT id FROM runs WHERE status='running'").fetchall():
            update(c, row["id"], "failed", "服务中断，请重新创建任务", "failed")
    yield


def update(c, rid, stage, message, status="running"):
    """在同一事务记录任务状态与可回放事件。"""
    c.execute("UPDATE runs SET status=?,message=? WHERE id=?", (status, message, rid))
    c.execute("INSERT INTO events(run_id,stage,message) VALUES(?,?,?)", (rid, stage, message))


def timeout():
    """读取新任务使用的等待上限。"""
    with closing(db()) as c:
        return c.execute("SELECT timeout FROM settings WHERE id=1").fetchone()[0]
