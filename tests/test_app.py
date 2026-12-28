import io
import os
import secrets
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import db as database
from backend import main as app
from backend import worker
from backend.api.auth import create_user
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
        self.pw = secrets.token_urlsafe()
        self.uid = create_user("test", self.pw, "admin")
        res = self.client.post(
            "/api/v1/sessions",
            headers={"X-Workbench": "local"},
            json={"name": "test", "password": self.pw},
        )
        self.client.headers["x-csrf-token"] = res.json()["csrf"]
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
        worker.once()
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
        with patch("backend.worker.regression", side_effect=AssertionError):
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
        with patch("backend.worker.regression", side_effect=OSError):
            row = self.client.get(self.create(mode="v1")).json()
            self.assertEqual(row["status"], "failed")
            self.assertIsNone(row["checks"])

    def test_api(self):
        """检查接口版本和请求边界。"""
        self.assertEqual(self.client.get("/openapi.json").json()["info"]["version"], "0.8.0")
        self.assertEqual(self.client.get(self.url + "/missing").status_code, 404)
        self.assertEqual(
            self.client.post(
                self.url + "?mode=v1", headers={"x-csrf-token": "bad"}
            ).status_code,
            403,
        )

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
        with patch("backend.worker.regression", side_effect=AssertionError):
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
        self.assertEqual(
            self.client.put(
                url, json={"timeout": 15}, headers={"x-csrf-token": "bad"}
            ).status_code,
            403,
        )
        self.client.put(url, json={"timeout": 15}, headers=headers)
        self.assertEqual(self.client.get(url).json()["timeout"], 15)

    def test_escape(self):
        """导出文件中不得把路径解释为页面标签。"""
        path = self.create(archive({"<b>/go.mod": "module example.org/a"}))
        self.assertIn("&lt;b&gt;", self.client.get(path + "/report?format=html").text)

    def test_queue(self):
        """重复请求及取消不会产生重复任务。"""
        h = {"Idempotency-Key": "test"}
        rid = self.client.post(self.url + "?mode=multi", headers=h).json()["id"]
        self.assertEqual(
            self.client.post(self.url + "?mode=multi", headers=h).json()["id"], rid
        )
        self.assertEqual(self.client.post(self.url + "?mode=v1", headers=h).status_code, 409)
        path = self.url + "/" + rid
        for _ in range(2):
            self.assertEqual(self.client.post(path + "/stop").json()["status"], "stopped")
        self.assertFalse(worker.once())

    def test_isolation(self):
        """双账号核对项目授权、撤权、会话失效与下载。"""
        create_user("dev", self.pw, "developer")
        path = self.create(mode="multi")
        fpath = path + "/findings"
        self.client.post(
            fpath,
            json={
                "commit": True,
                "records": [
                    dict(
                        schema_version=1,
                        revision_digest=self.client.get(path).json()["summary"]["digest"],
                        external_key="sample",
                        path="api/pyproject.toml",
                        line=1,
                        category="note",
                        origin="test",
                        attachment="example",
                    )
                ],
            },
        ).raise_for_status()
        fid = self.client.get(fpath).json()["items"][0]["id"]
        route = fpath + "/" + fid
        member = "/api/v1/projects/" + self.uid + "/members/dev"
        with TestClient(app.app, base_url="http://localhost") as other:
            self.assertEqual(other.get(path).status_code, 401)
            other.headers["x-csrf-token"] = other.post(
                "/api/v1/sessions",
                headers={"X-Workbench": "local"},
                json={"name": "dev", "password": self.pw},
            ).json()["csrf"]
            for suffix in ("", "/events", "/report"):
                self.assertEqual(other.get(path + suffix).status_code, 404)
            self.client.put(member, json={"role": "developer"})
            self.assertEqual(other.get(path).status_code, 200)
            self.assertEqual(other.post(path + "/stop").status_code, 403)
            self.assertEqual(other.get(route + "/attachment").status_code, 200)
            self.assertEqual(
                other.post(
                    route + "/reviews",
                    json={"version": 0, "decision": "disputed", "reason": "check"},
                ).status_code,
                403,
            )
            self.client.put(member, json={"role": "remove"})
            for end in ("/attachment", "/snippet"):
                self.assertEqual(other.get(route + end).status_code, 404)
            self.assertEqual(other.get(path).status_code, 404)
            other.delete("/api/v1/sessions/current")
            self.assertEqual(other.get("/api/v1/me").status_code, 401)

    def test_versions(self):
        """制品去重、跨项目拒绝、同版本再次运行。"""
        url = "/api/v1/projects"
        vid_path = url + "/" + self.uid + "/revisions"
        data = archive({"app.py": ""})
        for _ in range(2):
            vid = self.client.post(vid_path + "?keep=true", content=data).json()["id"]
        with database.transaction() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0], 1)
        pid = self.client.post(url, json={"name": "second"}).json()["id"]
        for project, status in ((pid, 404), (self.uid, 202)):
            res = self.client.post(
                url + "/" + project + "/runs",
                headers={"Idempotency-Key": "x"},
                json={"revision_id": vid},
            )
            self.assertEqual(res.status_code, status)
        self.assertTrue(worker.claim())
        self.assertFalse(worker.claim())
        database.migrate()
        with database.transaction(True) as c:
            c.execute("UPDATE runs SET lease=0")
        self.assertFalse(worker.once())
        self.assertEqual(self.client.get(self.url).json()[0]["status"], "failed")

    def test_stop_active(self):
        """模拟容器运行中收到停止请求，验证回收先于终态。"""
        rid = self.client.post(self.url + "?mode=v1").json()["id"]

        def interrupt(mode, seconds, name, pulse):
            """执行器心跳检查停止意图。"""
            self.client.post(self.url + "/" + rid + "/stop")
            pulse()

        with (
            patch("backend.worker.regression", side_effect=interrupt),
            patch("backend.worker.cleanup", return_value=True) as clean,
        ):
            worker.once()
            clean.assert_called_once()
        self.assertEqual(self.client.get(self.url + "/" + rid).json()["status"], "stopped")

    def test_runtimes(self):
        """五栈约束、缺镜像、未知约束和监控接口。"""
        from backend.services.runtimes import DEFAULT, match

        rows = [
            dict(path=k, language=k, runtime=v)
            for k, v in zip(DEFAULT, [">=3.10,<3.13", "^22.0.0", "21", "1.21", "1.78"])
        ]
        images = {
            tag: "sha256:fixture" for choices in DEFAULT.values() for tag in choices.values()
        }
        self.assertTrue(all(r.get("image_id") for r in match(rows, DEFAULT, images)))
        self.assertEqual(match(rows, DEFAULT, {})[0]["status"], "本地缺少镜像")
        self.assertEqual(match(rows, DEFAULT, None)[0]["status"], "Docker 不可用")
        rows[0]["runtime"] = ">=3.13"
        self.assertNotIn("image", match(rows, DEFAULT, images)[0])
        self.assertGreater(self.client.get("/api/v1/resources").json()["api"]["rss"], 0)

    @unittest.skipUnless(os.getenv("TEST_RECOVERY"), "真实 Docker 故障演练")
    def test_recovery(self):
        """仅在测试子进程延长合成检查，真实执行、终止并等待租约自然过期。"""
        import json
        import subprocess
        import sys
        import time

        from backend.services.runner import cleanup

        for kind in ("stop", "timeout", "crash"):
            seconds = 8 if kind == "timeout" else 100
            self.client.put("/api/v1/settings", json={"timeout": seconds})
            rid = self.client.post(self.url + "?mode=v1").json()["id"]
            path = self.url + "/" + rid
            code = "from backend.services import runner;from backend import worker;runner.CHECK='import time;time.sleep(90);'+runner.CHECK;worker.once()"
            proc = subprocess.Popen(
                [sys.executable, "-c", code],
                env=dict(os.environ, CHENGMING_DB=str(database.DB)),
            )
            name = None
            try:
                for _ in range(100):
                    with database.transaction() as c:
                        name = c.execute(
                            "SELECT container FROM runs WHERE id=?", (rid,)
                        ).fetchone()[0]
                        sample = c.execute(
                            "SELECT message FROM events WHERE run_id=? AND stage='metric'",
                            (rid,),
                        ).fetchone()
                    if sample or proc.poll() is not None:
                        break
                    time.sleep(0.2)
                self.assertTrue(sample, kind)
                self.assertIn("%", json.loads(sample[0])["CPUPerc"])
                start = time.monotonic()
                if kind == "stop":
                    self.client.post(path + "/stop").raise_for_status()
                if kind == "crash":
                    proc.kill()
                    proc.wait(5)
                    database.migrate()
                    self.assertFalse(worker.once())
                    for _ in range(100):
                        time.sleep(0.5)
                        worker.once()
                        if self.client.get(path).json()["status"] == "failed":
                            break
                proc.wait(20)
                row = self.client.get(path).json()
                self.assertEqual(row["status"], "stopped" if kind == "stop" else "failed")
                if kind == "timeout":
                    self.assertIn("超时", row["message"])
                self.assertEqual(row["cleanup"], 0)
                self.assertFalse(
                    subprocess.check_output(
                        ["docker", "ps", "-aq", "--filter", "label=chengming=" + name]
                    ).strip()
                )
                print(kind, round(time.monotonic() - start, 2), sample[0], flush=True)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                cleanup(name)
        self.assertEqual(
            self.client.get(self.create(mode="multi")).json()["status"], "completed"
        )

    def test_graph_resume(self):
        """模拟清单与环境节点提交后进程消失，恢复时不重写旧节点。"""
        from backend.workflows import graph
        from backend.workflows.state import Context

        rid = self.client.post(self.url + "?mode=multi").json()["id"]
        row, token, name = worker.claim()
        import json

        ctx = Context(row, token, name, json.loads(row["config"]), lambda: None, None)
        flow = graph.build_graph(ctx)
        initial = {
            "run_id": rid,
            "revision_id": row["revision_id"],
            "perform_regression": False,
            "ruleset": "0.5",
            "outputs": [],
        }
        flow.invoke(initial, interrupt_before=["baseline"])
        with database.transaction(True) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM workflow_steps").fetchone()[0], 2)
            c.execute("UPDATE runs SET lease=0")
        with patch("backend.workflows.nodes.profile.run", side_effect=AssertionError):
            worker.once()
        result = self.client.get(self.url + "/" + rid).json()
        self.assertEqual((result["status"], result["resumes"]), ("completed", 1))
        with database.transaction() as c:
            self.assertEqual(
                c.execute("SELECT COUNT(*) FROM workflow_steps WHERE status='done'").fetchone()[
                    0
                ],
                6,
            )
            self.assertEqual(
                c.execute("SELECT COUNT(*) FROM events WHERE stage='node.start'").fetchone()[0],
                6,
            )

    def test_workflow_options(self):
        """加载临时 TOML，验证已排队任务不受后续编辑影响。"""
        from backend.workflows import config

        path = database.DB.parent / "workflow.toml"
        text = config.FILE.read_text(encoding="utf8")
        with patch.object(config, "FILE", path):
            path.write_text(
                text.replace('engine = "langgraph"', 'engine = "sequential"').replace(
                    "enable_regression = true", "enable_regression = false"
                ),
                encoding="utf8",
            )
            rid = self.client.post(self.url + "?mode=v1").json()["id"]
            path.write_text("engine=1", encoding="utf8")
            self.assertEqual(self.client.post(self.url + "?mode=multi").status_code, 503)
            with patch("backend.worker.regression") as fn:
                worker.once()
                fn.assert_not_called()
            result = self.client.get(self.url + "/" + rid).json()
            self.assertEqual(result["status"], "completed")
            self.assertIn("关闭", result["summary"]["skipped"])
            path.write_text(
                text.replace('engine = "langgraph"', 'engine = "sequential"'), encoding="utf8"
            )
            old = self.client.get(self.create(mode="multi")).json()
            path.write_text(text, encoding="utf8")
            new = self.client.get(self.create(mode="multi")).json()
            self.assertEqual(old["summary"], new["summary"])

    def test_workflow_retry(self):
        """只读节点暂时出错可以重试，节点输出仍只落库一次。"""
        from backend.workflows.nodes import baseline

        action = baseline.run

        def flaky(ctx):
            """首次报错后恢复。"""
            if not hasattr(flaky, "seen"):
                flaky.seen = True
                raise OSError()
            return action(ctx)

        with patch.object(baseline, "run", flaky):
            path = self.create(mode="multi")
        self.assertEqual(self.client.get(path).json()["status"], "completed")
        with database.transaction() as c:
            self.assertEqual(
                c.execute(
                    "SELECT attempt FROM workflow_steps WHERE node='baseline'"
                ).fetchone()[0],
                2,
            )

    def test_review_flow(self):
        """核对导入、跨文件定位、复核并发、脱敏、历史和人工差异。"""

        data = archive({"中文.py": "# 示例\r\ncount=1\r\n", "b.py": "token=secret"})
        rid = self.client.post(
            self.url + "?mode=zip&name=sample&keep=true", content=data
        ).json()["id"]
        worker.once()
        path = self.url + "/" + rid
        url = path + "/findings"
        digest = self.client.get(path).json()["summary"]["digest"]
        record = dict(
            schema_version=1,
            revision_digest=digest,
            external_key="F1",
            origin="review",
            category="test",
            path="中文.py",
            line=2,
            trace=[{"path": "b.py", "line": 1}],
            expected="ok",
            observed="ok",
            attachment="token=abc",
        )
        batch = dict(
            records=[
                record,
                record,
                dict(record, path="../a"),
                dict(record, line=99),
                dict(record, revision_digest="1" * 64),
            ]
        )
        result = self.client.post(url, json=batch).json()
        self.assertIn("重复", result[1])
        self.assertIn("字段错误", result[2])
        self.assertIn("行号", result[3])
        self.assertIn("摘要", result[4])
        self.assertFalse(self.client.get(url).json()["items"])
        for _ in range(2):
            self.client.post(url, json=dict(batch, commit=True)).raise_for_status()
        items = self.client.get(url).json()["items"]
        self.assertEqual(len(items), 1)
        finding = url + "/" + items[0]["id"]
        self.assertNotIn("abc", self.client.get(finding + "/attachment").text)
        self.assertNotIn("secret", self.client.get(finding + "/snippet?step=1").text)
        review = dict(version=0, decision="verified", reason="matched")
        self.client.post(finding + "/reviews", json=review).raise_for_status()
        self.assertEqual(self.client.post(finding + "/reviews", json=review).status_code, 409)
        self.client.post(path + "/snapshots").raise_for_status()
        before = self.client.get(path + "/report?snapshot=1").content
        self.assertIn(b"Verified", before)
        self.client.post(
            finding + "/reviews", json=dict(review, version=1, decision="false_positive")
        ).raise_for_status()
        self.assertEqual(self.client.get(url).json()["excluded"], 1)
        self.assertEqual(self.client.get(path + "/report?snapshot=1").content, before)
        edit = dict(original="count=1", replacement="count=2")
        self.assertEqual(
            self.client.post(finding + "/patches", json=dict(edit, original="old")).status_code,
            409,
        )
        result = self.client.post(finding + "/patches", json=edit)
        self.assertEqual(result.status_code, 200, result.text)
        patch_url = finding + "/patches/" + result.json()["id"]
        self.assertIn("+count=2", self.client.get(patch_url).text)
        self.assertEqual(
            self.client.post(
                patch_url + "/decisions", json=dict(decision="adopted", reason="ok")
            ).status_code,
            409,
        )
        with patch.dict(os.environ, {"CHENGMING_MODEL": ""}):
            self.assertEqual(
                self.client.post(finding + "/patches", json=dict(edit, model=True)).status_code,
                503,
            )

    def test_external_only(self):
        """无源码时只保留外部引用，禁止读取和改写。"""
        path = self.create(archive({"a.py": "x"}))
        record = dict(
            schema_version=1,
            revision_digest=self.client.get(path).json()["summary"]["digest"],
            external_key="A",
            origin="external",
            category="test",
            path="a.py",
            line=1,
        )
        url = path + "/findings"
        self.client.post(url, json=dict(records=[record], commit=True)).raise_for_status()
        f = self.client.get(url).json()["items"][0]
        self.assertFalse(f["located"])
        self.assertEqual(self.client.get(url + "/" + f["id"] + "/snippet").status_code, 409)

    @unittest.skipUnless(os.getenv("TEST_DOCKER"), "需要 Docker")
    def test_patch_and_retest(self):
        """验证真实样例的修订差异、采纳和版本对照。"""
        v1 = self.create(mode="v1")
        v2 = self.create(mode="v2")
        digest = self.client.get(v1).json()["summary"]["digest"]
        record = dict(
            schema_version=1,
            revision_digest=digest,
            external_key="F01",
            origin="demo",
            category="字段",
            path="fields.json",
            line=1,
        )
        self.client.post(
            v1 + "/findings", json=dict(records=[record], commit=True)
        ).raise_for_status()
        fid = self.client.get(v1 + "/findings").json()["items"][0]["id"]
        path = v1 + "/findings/" + fid + "/patches"
        result = self.client.post(
            path,
            json=dict(
                original='["display_name", "internal_label"]', replacement='["display_name"]'
            ),
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.client.post(
            path + "/" + result.json()["id"] + "/decisions",
            json=dict(decision="adopted", reason="ok"),
        ).raise_for_status()
        comparison = self.client.put(v2 + "/comparison/" + v1.split("/")[-1]).json()
        self.assertTrue(comparison["comparable"])
        self.assertEqual(comparison["items"][0]["status"], "恢复通过")

    def test_model_limits(self):
        """模型超时或响应引入额外字段时拒绝结果。"""
        from fastapi import HTTPException

        from backend.services.patching import suggest

        with (
            patch.dict(os.environ, {"CHENGMING_MODEL": "test"}),
            patch("backend.services.patching.http.client.HTTPConnection") as model,
        ):
            conn = model.return_value
            conn.getresponse.return_value.status = 200
            conn.getresponse.return_value.read.return_value = b'{"response":"{}"}'
            with self.assertRaises(HTTPException):
                suggest("x", "replace")
            conn.request.side_effect = TimeoutError()
            with self.assertRaises(HTTPException):
                suggest("x", "replace")
