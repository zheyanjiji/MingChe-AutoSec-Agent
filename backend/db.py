"""管理本地数据库和任务状态变更。"""

import os
import sqlite3
import time
from contextlib import asynccontextmanager, closing, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.getenv("CHENGMING_DB", ROOT / ".local/runs.db"))


def db():
    """创建按字段名访问的短连接。"""
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def transaction(write=False):
    """写入前先获得 SQLite 写锁，保证授权与更新基于同一份状态。"""
    with closing(db()) as c, c:
        if write:
            c.execute("BEGIN IMMEDIATE")
        yield c


def migrate():
    """备份既有数据库，事务内按编号执行迁移，失败时保留原始版本。"""
    DB.parent.mkdir(parents=True, exist_ok=True)
    existing = DB.exists() and DB.stat().st_size > 0
    with closing(db()) as c:
        version = c.execute("PRAGMA user_version").fetchone()[0]
        if version > 5:
            raise RuntimeError("数据库版本高于当前程序")
        if version == 5:
            return
        if existing:
            with closing(
                sqlite3.connect(DB.with_name(f"{DB.name}.{time.time_ns()}.bak"))
            ) as backup:
                c.backup(backup)
        with c:
            c.execute("BEGIN IMMEDIATE")
            version = c.execute("PRAGMA user_version").fetchone()[0]
            for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
                number = int(path.stem)
                if number <= version:
                    continue
                statement = ""
                for line in path.read_text(encoding="utf-8-sig").splitlines(True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        c.execute(statement)
                        statement = ""
                if statement.strip():
                    raise RuntimeError("迁移脚本不完整")
                c.execute(f"PRAGMA user_version={number}")
            if c.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("迁移外键检查失败")


@asynccontextmanager
async def startup(_):
    """API 重启不再改变执行中的任务，过期租约由 Worker 回收。"""
    migrate()
    yield


def audit(c, uid, action, target):
    """记录授权和业务操作，不记录密码、令牌或正文。"""
    c.execute("INSERT INTO audit_log(uid,action,target) VALUES(?,?,?)", (uid, action, target))


def event(c, rid, stage, message):
    """追加可供 SSE 重放的事件。"""
    c.execute("INSERT INTO events(run_id,stage,message) VALUES(?,?,?)", (rid, stage, message))


def transition(c, row, status, stage, message):
    """以原状态和版本号为前置条件，禁止终态被覆盖。"""
    allowed = {
        "queued": {"running", "failed", "stopped"},
        "running": {"failed", "completed", "stopped"},
    }
    if status not in allowed.get(row["status"], set()):
        raise ValueError("不允许的任务状态")
    stamp = "started" if status == "running" else "ended"
    changed = c.execute(
        f"UPDATE runs SET status=?,message=?,version=version+1,{stamp}=CURRENT_TIMESTAMP WHERE id=? AND status=? AND version=?",
        (status, message, row["id"], row["status"], row["version"]),
    )
    if changed.rowcount != 1:
        raise RuntimeError("并发修改")
    event(c, row["id"], stage, message)


def timeout():
    """读取新任务使用的等待上限。"""
    with closing(db()) as c:
        return c.execute("SELECT timeout FROM settings WHERE id=1").fetchone()[0]
