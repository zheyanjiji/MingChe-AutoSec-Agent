import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import db as database
from backend import main as app
from backend.services.inventory import inspect_zip


def archive(files):
    """创建仅驻留内存的测试包。"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for path, text in files.items():
            z.writestr(path, text)
    return buffer.getvalue()


class Tests(unittest.TestCase):
    def setUp(self):
        """每个用例隔离数据库和服务生命周期。"""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = patch.object(database, "DB", Path(folder.name) / "test.db")
        db.start()
        self.addCleanup(db.stop)
        self.client = self.enterContext(TestClient(app.app, base_url="http://localhost"))
        self.url = "/api/v1/runs"

    def create(self, data=b"", mode="zip"):
        """提交样例或压缩包并返回任务地址。"""
        res = self.client.post(
            self.url,
            params={"mode": mode, "name": "工程"},
            content=data,
            headers={"X-Workbench": "local"},
        )
        self.assertEqual(res.status_code, 202, res.text)
        return self.url + "/" + res.json()["id"]

    def test_inventory(self):
        """验证多模块信息与原始上传隔离。"""
        data = archive(
            {
                "子目录/pyproject.toml": '[project]\nrequires-python=">=3.12"\ndependencies=["FastAPI>=0.1"]',
                "web/package.json": '{"dependencies":{"vue":"3"}}',
                "入口.py": "raise Exception()",
            }
        )
        with patch("backend.services.runner.regression", side_effect=AssertionError):
            path = self.create(data)
        row = self.client.get(path).json()
        self.assertIsNone(row["checks"])
        s = row["summary"]
        self.assertEqual(s["languages"], {"Python": 1})
        self.assertEqual([m["frameworks"] for m in s["manifests"]], [["fastapi"], ["vue"]])
        self.assertEqual(s["manifests"][0]["runtime"], ">=3.12")
        self.assertIn(s["digest"], self.client.get(path + "/report").text)
        self.assertEqual(self.client.get(self.url).json()[0]["id"], row["id"])

    def test_invalid(self):
        """拒绝空包、损坏包、重复路径与越界路径。"""
        for data in [
            b"bad",
            archive({}),
            archive({"../a": ""}),
            archive({"A": "", "a": ""}),
        ]:
            path = self.create(data)
            self.assertEqual(self.client.get(path).json()["status"], "failed")
            self.assertEqual(self.client.get(path + "/report").status_code, 409)

    def test_warning(self):
        """格式异常必须留下提示。"""
        self.assertTrue(inspect_zip(archive({"package.json": "{"}))["warnings"])

    def test_stream_resume(self):
        """断线重连后不重复消费旧事件。"""
        path = self.create(archive({"a.py": ""})) + "/events"
        stream = self.client.get(path).text
        self.assertIn("event: done", stream)
        self.assertIn("id: 1\n", stream)
        second = self.client.get(path, headers={"Last-Event-ID": "1"}).text
        self.assertNotIn("id: 1\n", second)
        self.assertIn("id: 2\n", second)

    def test_docker_failure(self):
        """容器异常不能记成检查通过。"""
        with patch("backend.services.runner.regression", side_effect=OSError):
            row = self.client.get(self.create(mode="v1")).json()
            self.assertEqual(row["status"], "failed")
            self.assertIsNone(row["checks"])

    def test_api(self):
        """检查接口版本和请求边界。"""
        self.assertEqual(self.client.get("/openapi.json").json()["info"]["version"], "0.3.0")
        self.assertEqual(self.client.get(self.url + "/missing").status_code, 404)
        self.assertEqual(self.client.post(self.url + "?mode=v1").status_code, 403)

    @unittest.skipUnless(os.getenv("TEST_DOCKER"), "optional Docker integration")
    def test_docker(self):
        """验证两版合成用例与报告下载。"""
        for v in ["v1", "v2"]:
            path = self.create(mode=v)
            row = self.client.get(path).json()
            self.assertEqual(row["checks"], {"T01": v == "v2", "T02": True})
            self.assertEqual(self.client.get(path + "/report").status_code, 200)

    def test_multi(self):
        """核对五类清单与四条待复核记录。"""
        with patch("backend.services.runner.regression", side_effect=AssertionError):
            path = self.create(mode="multi")
        row = self.client.get(path).json()
        self.assertEqual(len(row["summary"]["policy"]), 10)
        item = self.client.get(self.url).json()[0]
        self.assertEqual(set(item["stacks"]), {"Python", "Node.js", "Java", "Go", "Rust"})
        self.assertEqual(item["pending"], 4)
        self.assertIn(
            row["summary"]["digest"], self.client.get(path + "/report?format=html").text
        )

    def test_settings(self):
        """验证超时范围、请求头与持久化。"""
        url = "/api/v1/settings"
        headers = {"X-Workbench": "local"}
        self.assertEqual(
            self.client.put(url, json={"timeout": 0}, headers=headers).status_code, 422
        )
        self.assertEqual(self.client.put(url, json={"timeout": 15}).status_code, 403)
        self.client.put(url, json={"timeout": 15}, headers=headers)
        self.assertEqual(self.client.get(url).json()["timeout"], 15)

    def test_escape(self):
        """导出文件中不得把路径解释为页面标签。"""
        path = self.create(archive({"<b>/go.mod": "module example.org/a"}))
        self.assertIn("&lt;b&gt;", self.client.get(path + "/report?format=html").text)
