"""使用临时数据库和本机 Edge 验证前端主流程。"""

import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend import db as database
from backend import main as app
from backend.services.demo import sample


def verify(url):
    """从首次体验进入工作台，检查报告、配置、上传和回归。"""
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(url)
        page.locator("#sample").click()
        expect(page.locator(".rule")).to_have_count(10)
        page.get_by_text("只看待复核").click()
        expect(page.locator(".rule")).to_have_count(4)
        page.get_by_text("预览报告").click()
        expect(page.locator(".rule")).to_have_count(10)
        page.get_by_text("报告中心", exact=True).first.click()
        expect(page.locator("#list tr")).to_have_count(1)
        page.get_by_text("环境配置", exact=True).first.click()
        page.locator('input[type="number"]').fill("20")
        page.get_by_text("保存配置").click()
        expect(page.get_by_role("status")).to_contain_text("已保存")
        page.get_by_text("项目概览", exact=True).first.click()
        page.locator("#new").click()
        page.locator("#file").set_input_files(
            {
                "name": "用户中心.zip",
                "mimeType": "application/zip",
                "buffer": sample("v1"),
            }
        )
        page.locator("#submit").click()
        expect(page.locator("#facts")).to_contain_text("fastapi")
        expect(page.locator("#log")).to_contain_text("未执行上传代码")
        with page.expect_download() as download:
            page.locator("#download").click()
        assert "用户中心.zip" in download.value.path().read_text(encoding="utf-8")
        for version, outcome in [("v1", "未通过"), ("v2", "通过")]:
            page.get_by_text("返回项目概览").click()
            page.locator("#new").click()
            page.get_by_text("回归基线" if version == "v1" else "修订版", exact=True).click()
            page.locator("#submit").click()
            expect(page.locator("#title")).to_contain_text(version)
            expect(page.locator("#facts")).to_contain_text(
                "T01 仅含允许字段 · " + outcome, timeout=35000
            )
        page.reload()
        expect(page.locator("#title")).to_contain_text("v2")
        page.get_by_text("返回项目概览").click()
        page.locator("#list tr").filter(has_text="用户中心.zip").get_by_text("工作台").click()
        expect(page.locator("#title")).to_contain_text("用户中心.zip")
        assert not errors, errors
        browser.close()
        print("Browser OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        database.DB = Path(folder) / "ui.db"
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app.app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            verify(f"http://127.0.0.1:{sock.getsockname()[1]}")
        finally:
            server.should_exit = True
            thread.join(10)
