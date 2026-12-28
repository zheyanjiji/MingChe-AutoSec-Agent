"""项目、成员与工程版本接口。"""

from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backend.db import audit, transaction
from backend.services import source
from backend.services.inventory import LIMIT

from .auth import access, current

router = APIRouter(prefix="/api/v1/projects", tags=["项目与版本"])


class Project(BaseModel):
    """项目名称。"""

    name: str = Field(min_length=1, max_length=80)


class Membership(BaseModel):
    """项目所有人按用户名授权。"""

    role: Literal["auditor", "developer", "remove"]


@router.get("")
def projects(user=Depends(current)):
    """仅列当前用户参与的项目。"""
    with transaction() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT p.*,m.role FROM projects p JOIN members m ON p.id=m.pid WHERE uid=? ORDER BY p.rowid DESC",
                (user["id"],),
            )
        ]


@router.post("", status_code=201)
def add(body: Project, user=Depends(current)):
    """审计员可建项目，系统管理员创建后也需通过项目成员身份操作。"""
    if user["role"] == "developer":
        raise HTTPException(403, "研发账号不可创建项目")
    if not body.name.strip():
        raise HTTPException(422, "名称不能为空")
    pid = str(uuid4())
    with transaction(True) as c:
        c.execute(
            "INSERT INTO projects(id,name,owner) VALUES(?,?,?)",
            (pid, body.name.strip(), user["id"]),
        )
        c.execute("INSERT INTO members VALUES(?,?,'owner')", (pid, user["id"]))
        audit(c, user["id"], "project.create", pid)
    return {"id": pid}


@router.get("/{pid}/members")
def members(pid: str, user=Depends(current)):
    """项目所有人查看成员。"""
    with transaction() as c:
        access(c, pid, user, owner=True)
        return [
            dict(r)
            for r in c.execute(
                "SELECT name,m.role FROM members m JOIN users u ON u.id=m.uid WHERE pid=?",
                (pid,),
            )
        ]


@router.put("/{pid}/members/{name}")
def grant(pid: str, name: str, body: Membership, user=Depends(current)):
    """按用户名修改成员角色，禁止移除项目所有人。"""
    with transaction(True) as c:
        access(c, pid, user, owner=True)
        row = c.execute(
            "SELECT id,role FROM users WHERE name=? AND disabled=0", (name,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "用户不存在")
        if row[0] == user["id"] or (row[1] == "developer" and body.role == "auditor"):
            raise HTTPException(409, "角色不兼容")
        c.execute("DELETE FROM members WHERE pid=? AND uid=?", (pid, row[0]))
        if body.role != "remove":
            c.execute("INSERT INTO members VALUES(?,?,?)", (pid, row[0], body.role))
        audit(c, user["id"], "member." + body.role, pid + ":" + row[0])
    return {"role": body.role}


async def read_zip(request):
    """流式读取并拦截超限请求。"""
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > LIMIT:
            raise HTTPException(413, "上传超过 20 MiB")
        data.extend(chunk)
    if not data:
        raise HTTPException(422, "请选择 ZIP 文件")
    return data


@router.post("/{pid}/revisions", status_code=201)
async def upload(
    pid: str,
    request: Request,
    keep: bool = False,
    url: str = "",
    ref: str = "main",
    user=Depends(current),
):
    """先核对成员，再解析受信 Git 或 ZIP，保存前再次授权。"""
    with transaction() as c:
        access(c, pid, user, write=True)
    data, commit = (
        await run_in_threadpool(source.fetch, url, ref)
        if url
        else (await read_zip(request), None)
    )
    summary = await run_in_threadpool(source.inspect, data)
    with transaction(True) as c:
        access(c, pid, user, write=True)
        vid = source.revision(c, pid, "git" if url else "zip", data, summary, keep, commit)
        audit(c, user["id"], "revision.create", vid)
    return dict(id=vid, commit_id=commit, summary=summary, kept=keep)


@router.get("/{pid}/revisions")
def revisions(pid: str, user=Depends(current)):
    """历史无快照任务可查但不可复跑。"""
    with transaction() as c:
        access(c, pid, user)
        return [
            dict(r)
            for r in c.execute(
                "SELECT id,digest,commit_id,source,created,kept FROM revisions WHERE pid=? ORDER BY rowid DESC",
                (pid,),
            )
        ]
