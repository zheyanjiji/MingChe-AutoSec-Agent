"""本地运行配置接口。"""

from contextlib import closing

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.db import audit, db, timeout
from backend.services.demo import IMAGE
from backend.services.inventory import LIMIT
from backend.services.monitor import monitor
from backend.services.runtimes import catalog
from backend.services.source import repositories

from .auth import current

router = APIRouter(tags=["运行环境"])


class Settings(BaseModel):
    """限制等待时间，避免误填无界超时。"""

    timeout: int = Field(ge=5, le=120, strict=True)


@router.get("/api/v1/settings")
def settings(user=Depends(current)):
    """展示当前真实限制，固定隔离策略仅供读取。"""
    return dict(
        runtimes=catalog(),
        timeout=timeout(),
        image=IMAGE,
        limit=LIMIT,
        version="v0.5",
        repositories=repositories(),
    )


@router.put("/api/v1/settings")
def save(body: Settings, user=Depends(current)):
    """仅修改新样例任务使用的等待上限。"""
    if user["role"] != "admin":
        raise HTTPException(403, "仅管理员可修改配置")
    with closing(db()) as c, c:
        c.execute("UPDATE settings SET timeout=? WHERE id=1", (body.timeout,))
        audit(c, user["id"], "settings.update", "timeout")
    return settings(user)


@router.get("/api/v1/resources")
def resources(user=Depends(current)):
    """当前 API 进程资源及工作盘容量。"""
    import shutil

    from backend import db as store

    usage = shutil.disk_usage(store.DB.parent)
    return dict(api=monitor.sample(), free=usage.free, total=usage.total)
