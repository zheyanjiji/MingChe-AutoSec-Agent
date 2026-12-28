"""本地运行配置接口。"""

from contextlib import closing

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.db import db, timeout
from backend.services.demo import IMAGE
from backend.services.inventory import LIMIT

router = APIRouter(tags=["运行环境"])


class Settings(BaseModel):
    """限制等待时间，避免误填无界超时。"""

    timeout: int = Field(ge=5, le=120, strict=True)


@router.get("/api/v1/settings")
def settings():
    """展示当前真实限制，固定隔离策略仅供读取。"""
    return dict(timeout=timeout(), image=IMAGE, limit=LIMIT, version="v0.3")


@router.put("/api/v1/settings")
def save(body: Settings, request: Request):
    """仅修改新样例任务使用的等待上限。"""
    if request.headers.get("x-workbench") != "local":
        raise HTTPException(403, "仅支持本地工作台请求")
    with closing(db()) as c, c:
        c.execute("UPDATE settings SET timeout=? WHERE id=1", (body.timeout,))
    return settings()
