"""使用临时数据库和本机 Edge 验证前端主流程。"""

import secrets
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend import db as database
from backend import main as app
from backend.api.auth import create_user
from backend.services.demo import sample
from backend.worker import once


def verify(url, password):
    """从首次体验进入工作台，检查报告、配置、上传和回归。"""
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(url)
        page.locator("#username").fill("test")
        page.locator("#password").fill(password)
        page.locator("#login").click()
        page.get_by_text("项目管理", exact=True).first.click()
        page.get_by_placeholder("新项目名称").fill("测试项目")
        page.get_by_text("创建项目").click()
        expect(page.locator("select").first).to_contain_text("测试项目")
        page.get_by_text("项目概览", exact=True).first.click()
        page.locator("#sample").click()
        expect(page.locator("#facts .rule")).to_have_count(10)
        expect(page.get_by_text("资源监控", exact=True)).to_be_visible()
        expect(page.get_by_text("运行时镜像匹配", exact=True)).to_be_visible()
        expect(page.get_by_text("Worker · 任务末次采样")).to_be_visible()
        expect(page.locator("#log")).to_contain_text("langgraph")
        expect(page.locator("#log")).to_contain_text("ms")
        page.get_by_text("只看待复核").click()
        expect(page.locator("#facts .rule")).to_have_count(4)
        page.get_by_text("预览报告").click()
        expect(page.locator("#facts .rule")).to_have_count(10)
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
            if version == "v1":
                page.get_by_text("导入审计 JSON", exact=True).click()
                page.get_by_text("预检", exact=True).click()
                expect(page.locator(".audit")).to_contain_text("预检通过")
                page.get_by_text("导入有效记录", exact=True).click()
                page.get_by_placeholder("复核理由").fill("需要核对字段")
                page.get_by_label("复核结论").select_option("disputed")
                page.get_by_text("提交复核", exact=True).click()
                expect(page.locator(".audit")).to_contain_text("复核版本 1")
                page.get_by_text("生成单行修订补丁").click()
                page.get_by_placeholder("填写修订后的完整一行").fill('["display_name"]')
                page.get_by_text("生成并校验 Diff").click()
                expect(page.locator(".audit")).to_contain_text("副本可应用")
                page.get_by_placeholder("采纳或退回理由").fill("固定检查通过")
                page.get_by_text("登记采纳").click()
                expect(page.locator(".audit")).to_contain_text("已采纳")
                page.get_by_text("保存复核快照").click()
                with page.expect_download() as snap:
                    page.get_by_text("下载 MD", exact=True).click()
                assert "固定检查通过" in snap.value.path().read_text(encoding="utf8")
            else:
                page.get_by_label("复测基线").select_option(index=1)
                page.get_by_text("确认绑定", exact=False).click()
                expect(page.get_by_text("恢复通过", exact=True)).to_be_visible()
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
            password = secrets.token_urlsafe()
            create_user("test", password, "admin")
            done = threading.Event()

            def consume():
                """浏览器测试使用隔离队列。"""
                while not done.wait(0.1):
                    once()

            consumer = threading.Thread(target=consume, daemon=True)
            consumer.start()
            try:
                verify(f"http://127.0.0.1:{sock.getsockname()[1]}", password)
            finally:
                done.set()
                consumer.join(40)
        finally:
            server.should_exit = True
            thread.join(10)
