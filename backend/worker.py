"""持久队列的单槽执行器，允许多个进程竞争但仅一个领取。"""

import json
import time
import uuid

from backend.db import event, migrate, transaction, transition
from backend.services.monitor import monitor
from backend.services.runner import cleanup, regression
from backend.services.runtimes import catalog, local_images, match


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
        name = "cm-" + token if row["source"] in ("v1", "v2") else None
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
        data = json.loads(row["snapshot"])
        if "invalid" in data:
            raise ValueError()
        summary = data
        config = json.loads(row["config"])
        seconds = config["timeout"]
        pulse()
        summary["matches"] = match(
            data["manifests"],
            config.get("runtimes") or catalog(),
            local_images() if data["manifests"] else None,
        )
        summary.update(source=row["source"], timeout=seconds if name else None)
        pulse("profile", f"识别到 {data['files']} 个文件")
        pulse("check", "固定回归" if name else "基线核对，未执行上传代码")
        if name:
            checks = regression(row["source"], seconds, name, pulse)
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
