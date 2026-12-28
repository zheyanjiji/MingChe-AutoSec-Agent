"""从任务快照导出可独立阅读的离线报告。"""

import json
from html import escape
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from .auth import current
from .runs import detail

router = APIRouter(tags=["报告中心"])


@router.get("/api/v1/runs/{rid}/report")
def report(rid: str, format: Literal["md", "html"] = "md", user=Depends(current)):
    """按同一份任务快照生成两种格式，所有上传文本均作为数据处理。"""
    row = detail(rid, user)
    if row["status"] != "completed":
        raise HTTPException(409, "无完整报告")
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
