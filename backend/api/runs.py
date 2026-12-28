"""创建任务、查询结果及订阅事件。"""

import asyncio
import json
import uuid
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import StreamingResponse

from backend.db import db, timeout, update
from backend.services.demo import sample
from backend.services.inventory import LIMIT
from backend.services.runner import process

router = APIRouter(tags=["评估任务"])


@router.post("/api/v1/runs", status_code=202)
async def create(
    request: Request,
    tasks: BackgroundTasks,
    mode: Literal["zip", "v1", "v2", "multi"],
    name: str = "",
):
    """按入口接收受限上传或固定样例，并冻结本次超时设置。"""
    if request.headers.get("x-workbench") != "local":
        raise HTTPException(403, "仅支持本地工作台请求")
    if mode == "zip":
        if not name.strip() or len(name) > 100 or not name.isprintable():
            raise HTTPException(422, "请提供有效工程名")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > LIMIT:
                raise HTTPException(413, "上传超过 20 MiB")
            data.extend(chunk)
        if not data:
            raise HTTPException(422, "请选择 ZIP 文件")
    else:
        name = "多栈工程 · 示例" if mode == "multi" else f"用户中心 · {mode}"
        data = sample(mode)
    rid = str(uuid.uuid4())
    with closing(db()) as c, c:
        c.execute("INSERT INTO runs(id,name) VALUES(?,?)", (rid, name))
        update(c, rid, "queued", "已接收，等待处理")
    tasks.add_task(process, rid, data, mode, timeout())
    return {"id": rid}


@router.get("/api/v1/runs")
def history():
    """列出最近五十次任务的概览。"""
    with closing(db()) as c:
        rows = c.execute(
            "SELECT id,name,status,created,summary,checks FROM runs ORDER BY rowid DESC LIMIT 50"
        )
        return [overview(row) for row in rows]


@router.get("/api/v1/runs/{rid}")
def detail(rid: str):
    """读取单次任务及其冻结的检查数据。"""
    with closing(db()) as c:
        row = c.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
        if not row:
            raise HTTPException(404, "任务不存在")
        result = dict(row)
        for key in ("summary", "checks"):
            result[key] = json.loads(result[key] or "null")
        return result


@router.get("/api/v1/runs/{rid}/events")
async def stream(rid: str, request: Request):
    """支持按最后事件编号重连。"""
    detail(rid)
    cursor = request.headers.get("last-event-id", "0")
    if not cursor.isdecimal() or len(cursor) > 18:
        raise HTTPException(400, "无效的事件序号")

    async def generate(seq):
        """顺序发送历史和新增事件，终态后发送结束标记。"""
        while True:
            with closing(db()) as c:
                state = c.execute("SELECT status FROM runs WHERE id=?", (rid,)).fetchone()[0]
                rows = c.execute(
                    "SELECT * FROM events WHERE run_id=? AND id>? ORDER BY id",
                    (rid, seq),
                ).fetchall()
            for row in rows:
                seq = row["id"]
                yield f"id: {seq}\ndata: {json.dumps(dict(row))}\n\n"
            if state != "running":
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
