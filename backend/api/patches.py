"""版本绑定的补丁和人工决定。"""

import json
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from backend.db import audit, transaction
from backend.services.evidence import mask
from backend.services.patching import build

from .auth import current
from .findings import resolve

router = APIRouter(prefix="/api/v1/runs/{rid}/findings/{fid}/patches", tags=["整改"])


class Change(BaseModel):
    """单行原文和建议来源。"""

    original: str = Field(max_length=500)
    replacement: str = Field(default="", max_length=1000)
    model: bool = False
    goal: str = Field(default="", max_length=500)


class Choice(BaseModel):
    """仅登记选择，不直接写源仓库。"""

    decision: Literal["adopted", "rejected"]
    reason: str = Field(min_length=1, max_length=500)


@router.post("")
def create(rid: str, fid: str, body: Change, user=Depends(current)):
    """生成补丁前后均检查权限，避免模型调用持有写锁。"""
    with transaction() as c:
        row, f = resolve(c, rid, fid, user, True)
    record = json.loads(f["record"])
    result = build(row, record, body)
    pid = str(uuid4())
    with transaction(True) as c:
        resolve(c, rid, fid, user, True)
        c.execute(
            "INSERT INTO patches(id,fid,uid,origin,base,digest,diff,applicable,regression,result_digest) VALUES(?,?,?,?,?,?,?,1,?,?)",
            (
                pid,
                fid,
                user["id"],
                "local" if body.model else "manual",
                record["revision_digest"],
                result["digest"],
                result["diff"],
                result["regression"],
                result["result_digest"],
            ),
        )
        audit(c, user["id"], "patch.create", pid)
    return {"id": pid}


def get_patch(c, rid, fid, pid, user, write=False):
    """拒绝跨任务拼接补丁地址。"""
    resolve(c, rid, fid, user, write)
    patch = c.execute("SELECT * FROM patches WHERE id=? AND fid=?", (pid, fid)).fetchone()
    if not patch:
        raise HTTPException(404, "未找到补丁")
    return patch


@router.get("/{pid}")
def download(rid: str, fid: str, pid: str, user=Depends(current)):
    """下载已校验差异。"""
    with transaction() as c:
        patch = get_patch(c, rid, fid, pid, user)
        return Response(
            patch["diff"],
            media_type="text/plain",
            headers={"Content-Disposition": f"attachment; filename={pid}.patch"},
        )


@router.post("/{pid}/decisions")
def decide(rid: str, fid: str, pid: str, body: Choice, user=Depends(current)):
    """固定回归未通过或未执行时不能确认采纳。"""
    with transaction(True) as c:
        patch = get_patch(c, rid, fid, pid, user, True)
        if body.decision == "adopted" and (
            not patch["applicable"] or patch["regression"] != "pass"
        ):
            raise HTTPException(409, "缺少通过的回归结果")
        if not body.reason.strip():
            raise HTTPException(422, "请填写理由")
        c.execute(
            "INSERT INTO decisions(patch_id,uid,decision,reason) VALUES(?,?,?,?)",
            (pid, user["id"], body.decision, mask(body.reason)),
        )
        audit(c, user["id"], "patch." + body.decision, pid)
    return {"decision": body.decision}
