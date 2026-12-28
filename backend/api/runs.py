"""创建任务、查询结果及订阅事件。"""

import asyncio
import hashlib
import json
import uuid
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from backend.db import audit, db, event, transaction, transition
from backend.services.demo import CHECK, sample
from backend.services.runtimes import catalog
from backend.services.source import inspect, revision
from backend.workflows.config import load

from .auth import access, current
from .projects import read_zip

router = APIRouter(tags=["评估任务"])


class Submission(BaseModel):
    """归档版本复跑。"""

    revision_id: str
    profile_id: Literal["baseline"] = "baseline"


def enqueue(pid, user, key, fingerprint, vid=None, source=None):
    """授权、请求去重、快照和排队事件同事务写入。"""
    uid = user["id"]
    with transaction(True) as c:
        access(c, pid, user, write=True)
        if key:
            old = c.execute(
                "SELECT fingerprint,rid FROM requests WHERE uid=? AND pid=? AND key=?",
                (uid, pid, key),
            ).fetchone()
            if old:
                if old[0] != fingerprint:
                    raise HTTPException(409, "幂等键冲突")
                return {"id": old[1]}
        if source:
            name, mode, data, summary, keep = source
            vid = revision(c, pid, mode, data, summary, keep)
        else:
            if not c.execute(
                "SELECT 1 FROM revisions WHERE pid=? AND id=? AND source!='legacy'", (pid, vid)
            ).fetchone():
                raise HTTPException(404, "没有可用快照")
            name = c.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()[0]
        rid = str(uuid.uuid4())
        try:
            workflow = load()
        except (ValueError, OSError) as exc:
            raise HTTPException(503, "请检查 backend/workflows/workflow.toml 配置") from exc
        config = json.dumps(
            {
                "timeout": c.execute("SELECT timeout FROM settings WHERE id=1").fetchone()[0],
                "ruleset": "0.5",
                "suite_digest": hashlib.sha256(CHECK.encode()).hexdigest(),
                "workflow": workflow,
                "runtimes": catalog(),
            }
        )
        c.execute(
            "INSERT INTO runs(id,name,revision_id,created_by,status,message,config) VALUES(?,?,?,?,'queued','等待执行',?)",
            (rid, name, vid, uid, config),
        )
        if key:
            c.execute(
                "INSERT INTO requests VALUES(?,?,?,?,?)", (uid, pid, key, fingerprint, rid)
            )
        event(c, rid, "queued", "等待执行")
        audit(c, uid, "run.create", rid)
        return {"id": rid}


@router.post("/api/v1/projects/{pid}/runs", status_code=202)
def submit(
    pid: str,
    body: Submission,
    idempotency_key: str = Header(min_length=1, max_length=128),
    user=Depends(current),
):
    """以项目内归档版本创建任务。"""
    return enqueue(pid, user, idempotency_key, body.model_dump_json(), body.revision_id)


@router.post("/api/v1/runs", status_code=202)
async def create(
    request: Request,
    mode: Literal["zip", "multi", "v1", "v2"],
    name: str = "",
    project_id: str = "",
    keep: bool = False,
    idempotency_key: str | None = Header(None, max_length=128),
    user=Depends(current),
):
    """兼容旧上传方式，先解析再排队，默认仅保留清单。"""
    pid = project_id or user["id"]
    with transaction() as c:
        access(c, pid, user, write=True)
    if mode == "zip":
        if not name.strip() or len(name) > 100 or not name.isprintable():
            raise HTTPException(422, "工程名无效")
        data = await read_zip(request)
    else:
        name = "多栈工程 · 示例" if mode == "multi" else f"用户中心 · {mode}"
        data = sample(mode)
        keep = False
    try:
        summary = await run_in_threadpool(inspect, data)
    except HTTPException as exc:
        summary = {"invalid": exc.detail, "digest": hashlib.sha256(data).hexdigest()}
        keep = False
    return enqueue(
        pid,
        user,
        idempotency_key,
        json.dumps([name, mode, keep, summary["digest"]]),
        source=(name, mode, data, summary, keep),
    )


def lookup(c, rid, user, write=False):
    """统一校验任务及子资源的项目归属。"""
    row = c.execute(
        "SELECT r.*,v.pid,v.commit_id,v.kept FROM runs r JOIN revisions v ON v.id=r.revision_id WHERE r.id=?",
        (rid,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "任务不存在")
    return row, access(c, row["pid"], user, write=write)


@router.post("/api/v1/runs/{rid}/stop")
def stop(rid: str, user=Depends(current)):
    """排队时立即取消，执行中先登记停止意图。"""
    with transaction(True) as c:
        row, _ = lookup(c, rid, user, True)
        if row["status"] == "queued":
            transition(c, row, "stopped", "stopped", "已取消")
        elif row["status"] == "running" and not row["stop_requested"]:
            c.execute("UPDATE runs SET stop_requested=1,version=version+1 WHERE id=?", (rid,))
            event(c, rid, "stopping", "等待回收")
        audit(c, user["id"], "run.stop", rid)
    return detail(rid, user)


@router.get("/api/v1/runs")
def history(user=Depends(current)):
    """列出最近五十次任务的概览。"""
    with closing(db()) as c:
        rows = c.execute(
            "SELECT r.id,r.name,r.status,r.created,r.summary,r.checks,p.name project,v.pid FROM runs r JOIN revisions v ON v.id=r.revision_id JOIN projects p ON p.id=v.pid JOIN members m ON m.pid=p.id WHERE m.uid=? ORDER BY r.rowid DESC LIMIT 50",
            (user["id"],),
        )
        return [overview(row) for row in rows]


@router.get("/api/v1/runs/{rid}")
def detail(rid: str, user=Depends(current)):
    """读取单次任务及其冻结的检查数据。"""
    with closing(db()) as c:
        row, role = lookup(c, rid, user)
        if not row:
            raise HTTPException(404, "任务不存在")
        result = dict(row)
        result["can_stop"] = role != "developer"
        for field in ("lease", "worker", "container"):
            result.pop(field)
        for key in ("summary", "checks"):
            result[key] = json.loads(result[key] or "null")
        return result


@router.get("/api/v1/runs/{rid}/events")
async def stream(rid: str, request: Request):
    """支持按最后事件编号重连。"""
    detail(rid, current(request))
    cursor = request.headers.get("last-event-id", "0")
    if not cursor.isdecimal() or len(cursor) > 18:
        raise HTTPException(400, "无效的事件序号")

    async def generate(seq):
        """顺序发送历史和新增事件，终态后发送结束标记。"""
        while True:
            with closing(db()) as c:
                try:
                    state = lookup(c, rid, current(request))[0]["status"]
                except HTTPException:
                    yield "event: revoked\ndata: {}\n\n"
                    return
                rows = c.execute(
                    "SELECT * FROM events WHERE run_id=? AND id>? ORDER BY id",
                    (rid, seq),
                ).fetchall()
            for row in rows:
                seq = row["id"]
                yield f"id: {seq}\ndata: {json.dumps(dict(row))}\n\n"
            if state not in ("running", "queued"):
                yield "event: done\ndata: {}\n\n"
                return
            await asyncio.sleep(0.35)

    return StreamingResponse(generate(int(cursor)), media_type="text/event-stream")


def overview(row):
    """只汇总已记录的待复核项，不计算漏洞等级。"""
    result = dict(row)
    summary = json.loads(result.pop("summary") or "null") or {}
    checks = json.loads(result.pop("checks") or "null") or {}
    manifests = summary.get("manifests", [])
    result["stacks"] = sorted(
        {m["language"] for m in manifests} or summary.get("languages", {})
    )
    result["files"] = summary.get("files", 0)
    result["pending"] = (
        len(summary.get("warnings", []))
        + sum(not item["ok"] for item in summary.get("policy", []))
        + sum(not value for value in checks.values())
    )
    result["source"] = summary.get("source", "unknown")
    return result
