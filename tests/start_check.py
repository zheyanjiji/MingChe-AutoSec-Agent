"""使用临时账号、临时端口和独立进程验证启动。"""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from backend import db
from backend.api.auth import create_user


def main():
    """运行真实 API，任务入队后才启动独立执行器。"""
    with tempfile.TemporaryDirectory() as folder:
        db.DB = Path(folder) / "smoke.db"
        db.migrate()
        pw = secrets.token_urlsafe()
        create_user("smoke", pw, "admin")
        env = dict(os.environ, CHENGMING_DB=str(db.DB))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        children = []
        try:
            children.append(
                subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", "backend.main:app", "--port", str(port)],
                    env=env,
                )
            )
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
                for _ in range(100):
                    try:
                        client.get("/").raise_for_status()
                        break
                    except httpx.ConnectError:
                        time.sleep(0.1)
                login = client.post(
                    "/api/v1/sessions",
                    headers={"X-Workbench": "local"},
                    json={"name": "smoke", "password": pw},
                ).raise_for_status()
                rid = (
                    client.post(
                        "/api/v1/runs?mode=multi",
                        headers={"X-CSRF-Token": login.json()["csrf"]},
                    )
                    .raise_for_status()
                    .json()["id"]
                )
                path = "/api/v1/runs/" + rid
                assert client.get(path).json()["status"] == "queued"
                children.append(
                    subprocess.Popen([sys.executable, "-m", "backend.worker"], env=env)
                )
                for _ in range(100):
                    if client.get(path).json()["status"] == "completed":
                        break
                    time.sleep(0.15)
                client.get(path + "/report").raise_for_status()
                print("Start check OK")
        finally:
            for proc in children:
                proc.terminate()
                proc.wait()


if __name__ == "__main__":
    main()
