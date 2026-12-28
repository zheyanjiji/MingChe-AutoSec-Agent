"""组合 API 与构建后的 Vue 静态站点。"""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api import auth, findings, patches, projects, reports, runs, settings
from .db import ROOT, startup

app = FastAPI(title="澄明 · 工程评估", version="0.8.0", lifespan=startup)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
for module in (runs, settings, reports, auth, projects, findings, patches):
    app.include_router(module.router)

# 开发期可独立启动 API，由 Vite 转发请求。
dist = ROOT / "frontend/dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
