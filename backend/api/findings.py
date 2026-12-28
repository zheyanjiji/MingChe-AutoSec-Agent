"""任务内的审计预检、导入、复核与证据读取。"""

import json
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, ValidationError

from backend.db import audit, transaction
from backend.services.evidence import Location, Record, lines_at, listing, mask, source_zip

from .auth import current
from .runs import lookup

router = APIRouter(prefix="/api/v1/runs/{rid}/findings", tags=["审计复核"])


class Batch(BaseModel):
    """默认仅预检；提交时只保存有效记录。"""

    records: list[dict] = Field(min_length=1, max_length=100)
    commit: bool = False


class Review(BaseModel):
    """客户端必须携带所见版本号。"""

    version: int = Field(ge=0)
    decision: Literal["verified", "disputed", "false_positive", "pending"]
    reason: str = Field(min_length=1, max_length=500)


def resolve(c, rid, fid, user, write=False):
    """同时校验项目权限、任务及记录归属。"""
    row, _ = lookup(c, rid, user, write)
    f = c.execute(
        "SELECT * FROM findings JOIN evidence ON findings.id=evidence.fid WHERE id=? AND rid=?",
        (fid, rid),
    ).fetchone()
    if not f:
        raise HTTPException(404, "找不到记录")
    return row, f


@router.get("")
def records(rid: str, user=Depends(current)):
    """查询记录、证据和指向该记录的整改事项。"""
    with transaction() as c:
        lookup(c, rid, user)
        return listing(c, rid)


@router.post("")
def ingest(rid: str, body: Batch, user=Depends(current)):
    """逐条验证并报告结果，外部引用无法定位时保留明确标记。"""
    with transaction(body.commit) as c:
        row, _ = lookup(c, rid, user, True)
        if row["status"] != "completed":
            raise HTTPException(409, "仅支持已完成任务")
        archive = source_zip(row)
        results = []
        seen = {}
        try:
            for i, raw in enumerate(body.records, 1):
                try:
                    record = Record.model_validate(raw)
                    if record.revision_digest != json.loads(row["summary"])["digest"]:
                        raise ValueError("版本摘要不符")
                    if archive:
                        for loc in [record, *record.trace]:
                            lines_at(archive, loc)
                    data = record.model_dump(exclude={"expected", "observed", "attachment"})
                    data["located"] = bool(archive)
                    for key in ("origin", "category"):
                        data[key] = mask(data[key])
                    encoded = json.dumps(data, sort_keys=True)
                    proof = tuple(
                        mask(t) for t in (record.expected, record.observed, record.attachment)
                    )
                    key = record.external_key
                    old = c.execute(
                        "SELECT record,expected,observed,attachment FROM findings JOIN evidence ON id=fid WHERE rid=? AND external_key=?",
                        (rid, key),
                    ).fetchone()
                    previous = tuple(old) if old else seen.get(key)
                    if previous and previous != (encoded, *proof):
                        raise ValueError("同一编号内容冲突")
                    seen[key] = (encoded, *proof)
                    if body.commit and not previous:
                        fid = str(uuid4())
                        c.execute(
                            "INSERT INTO findings(id,rid,external_key,record) VALUES(?,?,?,?)",
                            (fid, rid, key, encoded),
                        )
                        c.execute("INSERT INTO evidence VALUES(?,?,?,?)", (fid, *proof))
                        audit(c, user["id"], "finding.import", fid)
                    message = (
                        "重复，已忽略" if previous else "已导入" if body.commit else "预检通过"
                    )
                    if not archive:
                        message += "（仅外部引用，未校验行号）"
                except ValidationError as exc:
                    message = "字段错误：" + str(exc.errors()[0]["loc"])
                except ValueError as exc:
                    message = str(exc)
                results.append(f"{i}. {message}")
        finally:
            if archive:
                archive.close()
    return results


@router.get("/{fid}/snippet")
def snippet(rid: str, fid: str, step: int = 0, user=Depends(current)):
    """只返回记录所引用位置的上下三行。"""
    with transaction() as c:
        row, f = resolve(c, rid, fid, user)
        data = json.loads(f["record"])
        locations = [data, *data["trace"]]
        if not 0 <= step < len(locations):
            raise HTTPException(404, "无此轨迹")
        loc = Location(path=locations[step]["path"], line=locations[step]["line"])
        archive = source_zip(row)
        if not archive:
            raise HTTPException(409, "未保留源码")
        with archive:
            lines = lines_at(archive, loc)
        return [
            dict(number=i, text=mask(lines[i - 1].rstrip("\\r\\n"))[:500])
            for i in range(max(1, loc.line - 3), min(len(lines), loc.line + 3) + 1)
        ]


@router.get("/{fid}/attachment")
def attachment(rid: str, fid: str, user=Depends(current)):
    """附件仅提供脱敏纯文本。"""
    with transaction() as c:
        _, f = resolve(c, rid, fid, user)
        if not f["attachment"]:
            raise HTTPException(404, "没有附件")
        return Response(
            f["attachment"],
            media_type="text/plain",
            headers={"Content-Disposition": "attachment; filename=evidence.txt"},
        )


@router.post("/{fid}/reviews")
def review(rid: str, fid: str, body: Review, user=Depends(current)):
    """比对版本并追加复核；有效外部凭据须有匹配的预期与实测。"""
    with transaction(True) as c:
        _, f = resolve(c, rid, fid, user, True)
        if f["version"] != body.version:
            raise HTTPException(409, "记录已变化，请刷新")
        if not body.reason.strip():
            raise HTTPException(422, "请填写复核理由")
        if body.decision == "verified" and (
            not f["expected"].strip()
            or f["expected"] != f["observed"]
            or "[已脱敏]" in f["expected"]
        ):
            raise HTTPException(422, "预期与实测不匹配或无法核对")
        c.execute("UPDATE findings SET version=version+1 WHERE id=?", (fid,))
        c.execute(
            "INSERT INTO reviews(fid,version,uid,decision,reason) VALUES(?,?,?,?,?)",
            (fid, body.version + 1, user["id"], body.decision, mask(body.reason)),
        )
        audit(c, user["id"], "review." + body.decision, fid)
    return {"version": body.version + 1}
