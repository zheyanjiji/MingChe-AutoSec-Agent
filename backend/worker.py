"""持久队列的单槽执行器，允许多个进程竞争但仅一个领取。"""

import json
import time
import uuid

from backend.db import event, migrate, transaction, transition
from backend.services.monitor import monitor
from backend.services.runner import cleanup, regression
from backend.workflows.config import load
from backend.workflows.execution import resumable
from backend.workflows.graph import execute
from backend.workflows.state import Context


class Cancelled(Exception):
    """停止或失去执行权。"""


def claim():
    """接管过期任务前回收容器，清理失败时阻止领取。"""
    with transaction(True) as c:
        for row in c.execute(
            "SELECT * FROM runs WHERE status='running' OR cleanup=1"
        ).fetchall():
            if row["status"] == "running" and row["lease"] > time.time():
                return
            clean = cleanup(row["container"])
            if row["status"] == "running" and clean and resumable(c, row):
                token = uuid.uuid4().hex
                c.execute(
                    "UPDATE runs SET worker=?,lease=?,resumes=resumes+1,version=version+1 WHERE id=?",
                    (token, time.time() + 45, row["id"]),
                )
                event(c, row["id"], "resume", "已接管任务，复用已提交的节点结果")
                work = c.execute(
                    "SELECT r.*,v.source,v.snapshot FROM runs r JOIN revisions v ON v.id=r.revision_id WHERE r.id=?",
                    (row["id"],),
                ).fetchone()
                return work, token, row["container"]
            if row["status"] == "running":
                transition(
                    c,
                    row,
                    "failed",
                    "failed",
                    "租约到期，任务中断" if clean else "回收失败，暂停领取",
                )
            c.execute("UPDATE runs SET cleanup=? WHERE id=?", (int(not clean), row["id"]))
            if not clean:
                return
        row = c.execute(
            "SELECT r.*,v.source,v.snapshot FROM runs r JOIN revisions v ON v.id=r.revision_id WHERE status='queued' ORDER BY r.rowid LIMIT 1"
        ).fetchone()
        if not row:
            return
        token = uuid.uuid4().hex
        enabled = json.loads(row["config"]).get("workflow", {}).get("enable_regression", True)
        name = "cm-" + token if enabled and row["source"] in ("v1", "v2") else None
        transition(c, row, "running", "inventory", "载入版本清单")
        c.execute(
            "UPDATE runs SET worker=?,lease=?,container=? WHERE id=?",
            (token, time.time() + 45, name, row["id"]),
        )
        return row, token, name


def once():
    """执行一个任务，终态以数据库最新停止意图为准。"""
    work = claim()
    if not work:
        return False
    row, token, name = work
    rid = row["id"]

    armed = False
    sampled = 0

    def pulse(stage=None, message=None):
        """续租并拒绝旧进程写入。"""
        nonlocal armed, sampled
        with transaction(True) as c:
            if not c.execute(
                "UPDATE runs SET lease=? WHERE id=? AND worker=? AND status='running' AND stop_requested=0",
                (time.time() + 45, rid, token),
            ).rowcount:
                raise Cancelled()
            if stage == "metric" or time.monotonic() - sampled >= 1 or stage == "check":
                sampled = time.monotonic()
                event(c, rid, "worker", json.dumps(monitor.sample()))
            if stage == "image":
                armed = True
            if stage:
                event(c, rid, stage, message)

    checks = None
    summary = None
    try:
        config = json.loads(row["config"])
        if "workflow" not in config:
            config["workflow"] = load()
            config["workflow"]["engine"] = "sequential"
        pulse("engine", "执行器 · " + config["workflow"]["engine"])
        summary, checks = execute(Context(row, token, name, config, pulse, regression))
        status, message = "completed", "报告数据已冻结"
    except Cancelled:
        status, message = "stopped", "已停止"
    except TimeoutError:
        status, message = "failed", "容器执行超时"
    except Exception:
        status, message = "failed", "请检查 Docker 服务和镜像" if name else "清单或压缩包无效"
    clean = cleanup(name if armed else None)
    with transaction(True) as c:
        latest = c.execute(
            "SELECT * FROM runs WHERE id=? AND worker=? AND status='running'", (rid, token)
        ).fetchone()
        if not latest:
            return True
        if latest["stop_requested"]:
            status, message = "stopped", "已停止"
        if not clean:
            status, message = "failed", "回收未确认，执行槽暂停"
        c.execute(
            "UPDATE runs SET summary=?,checks=?,cleanup=? WHERE id=?",
            (json.dumps(summary), json.dumps(checks), int(not clean), rid),
        )
        transition(c, latest, status, "report" if status == "completed" else status, message)
    return True


def serve():
    """独立进程入口。"""
    migrate()
    while True:
        if not once():
            time.sleep(0.35)


if __name__ == "__main__":
    serve()
