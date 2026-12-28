"""从任务快照导出可独立阅读的离线报告。"""

import json
from html import escape
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from backend.db import audit, transaction
from backend.services.evidence import listing

from .auth import current
from .runs import detail, lookup

router = APIRouter(tags=["报告中心"])


@router.get("/api/v1/runs/{rid}/report")
def report(
    rid: str,
    format: Literal["md", "html"] = "md",
    snapshot: int | None = None,
    user=Depends(current),
):
    """按同一份任务快照生成两种格式，所有上传文本均作为数据处理。"""
    row = detail(rid, user)
    if row["status"] != "completed":
        raise HTTPException(409, "无完整报告")
    if snapshot is not None:
        with transaction() as c:
            saved = c.execute(
                "SELECT content FROM review_snapshots WHERE rid=? AND number=?", (rid, snapshot)
            ).fetchone()
            if not saved:
                raise HTTPException(404, "快照不存在")
            row = json.loads(saved[0])
    summary = row["summary"]
    title = "工程依赖基线报告"
    note = "仅核对声明与配套文件，未判定漏洞。T01 仅含允许字段，T02 包含显示名。"
    lines = [
        row["name"],
        row["created"] + " UTC",
        summary["digest"],
        *summary["warnings"],
    ]
    for item in summary.get("policy", []):
        state = "已记录" if item["ok"] else "待复核"
        lines.append(f"{state} · {item['path']} · {item['title']} · {item['evidence']}")
    for key, ok in (row["checks"] or {}).items():
        lines.append(key + (" 通过" if ok else " 未通过"))
    if "review" in row:
        review = row["review"]
        lines.append(
            f"复核快照 {snapshot} · 外部凭据已复核 {review['verified']} · 待核对 {review['pending']} · 排除误报 {review['excluded']}"
        )
        lines.append("以下记录来自外部导入，未进行自动漏洞验证。")
        for item in review["items"]:
            lines.append(
                f"{item['external_key']} · {item['origin']} · {item['path']}:{item['line']} · {item['status']}"
            )
    data = "\n".join(lines) + "\n\n" + json.dumps(row, ensure_ascii=False, indent=2)
    if format == "html":
        content = (
            f'<!doctype html><meta charset="utf-8"><title>{title}</title>'
            "<style>body{max-width:960px;margin:4% auto;font:16px/1.7 system-ui}"
            "pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>"
            f"<h1>{title}</h1><p>{note}</p><pre>{escape(data)}</pre>"
        )
    else:
        content = f"# {title}\n\n{note}\n\n" + "\n".join(
            "    " + line for line in data.splitlines()
        )
    return Response(
        content,
        media_type="text/html" if format == "html" else "text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{rid}.{format}"'},
    )


@router.get("/api/v1/runs/{rid}/snapshots")
def snapshots(rid: str, user=Depends(current)):
    """列出不可变复核快照，普通报告仍使用原评估数据。"""
    with transaction() as c:
        lookup(c, rid, user)
        return [
            dict(r)
            for r in c.execute(
                "SELECT number,created FROM review_snapshots WHERE rid=? ORDER BY number DESC",
                (rid,),
            )
        ]


@router.post("/api/v1/runs/{rid}/snapshots")
def freeze(rid: str, user=Depends(current)):
    """把复核状态、历史意见和补丁一次性冻结。"""
    with transaction(True) as c:
        task, _ = lookup(c, rid, user, True)
        if task["status"] != "completed":
            raise HTTPException(409, "任务未完成")
        row = detail(rid, user)
        row.pop("can_stop", None)
        row["review"] = listing(c, rid)
        row["comparison"] = compare(c, task, user)
        number = c.execute(
            "SELECT count(*)+1 FROM review_snapshots WHERE rid=?", (rid,)
        ).fetchone()[0]
        c.execute(
            "INSERT INTO review_snapshots(rid,number,content) VALUES(?,?,?)",
            (rid, number, json.dumps(row)),
        )
        audit(c, user["id"], "report.snapshot", rid)
    return {"number": number}


def compare(c, row, user):
    """按同项目、相同套件和实际镜像配对；没有断言时不推断修复。"""
    if not row["baseline_id"]:
        return None
    old, _ = lookup(c, row["baseline_id"], user)
    if row["pid"] != old["pid"]:
        raise HTTPException(404, "无可用基线")

    def environment(task):
        """检查实际运行镜像和规则口径。"""
        cfg = json.loads(task["config"] or "{}")
        image = c.execute(
            "SELECT message FROM events WHERE run_id=? AND stage='image' ORDER BY id DESC LIMIT 1",
            (task["id"],),
        ).fetchone()
        return [
            cfg.get("suite_digest"),
            cfg.get("ruleset"),
            cfg.get("timeout"),
            image[0] if image else None,
        ]

    env = environment(row)
    valid = bool(all(env)) and env == environment(old)
    a, b = [json.loads(t["checks"] or "null") or {} for t in (old, row)]
    results = []
    for key in sorted(a.keys() | b.keys()):
        status = "不可比较"
        if valid and key in a and key in b:
            status = (
                ("保持通过" if a[key] else "恢复通过")
                if b[key]
                else ("新增失败" if a[key] else "仍未通过")
            )
        results.append(dict(case_id=key, before=a.get(key), after=b.get(key), status=status))
    return dict(
        baseline_id=old["id"],
        name=old["name"],
        items=results,
        comparable=valid and bool(results) and a.keys() == b.keys(),
    )


@router.get("/api/v1/runs/{rid}/comparison")
def comparison(rid: str, user=Depends(current)):
    """查看历史对照。"""
    with transaction() as c:
        row, _ = lookup(c, rid, user)
        return compare(c, row, user)


@router.put("/api/v1/runs/{rid}/comparison/{baseline_id}")
def link(rid: str, baseline_id: str, user=Depends(current)):
    """允许完成后绑定同项目更早的任务，禁止循环和覆盖。"""
    with transaction(True) as c:
        row, _ = lookup(c, rid, user, True)
        old, _ = lookup(c, baseline_id, user)
        earlier = c.execute(
            "SELECT 1 FROM runs a,runs b WHERE a.id=? AND b.id=? AND a.rowid<b.rowid",
            (baseline_id, rid),
        ).fetchone()
        if (
            not earlier
            or row["pid"] != old["pid"]
            or row["status"] != "completed"
            or old["status"] != "completed"
            or row["baseline_id"] not in (None, baseline_id)
        ):
            raise HTTPException(409, "请选择同一项目中更早完成的基线，已绑定的基线不能替换")
        c.execute("UPDATE runs SET baseline_id=? WHERE id=?", (baseline_id, rid))
        audit(c, user["id"], "baseline.link", rid)
        return compare(c, lookup(c, rid, user)[0], user)
