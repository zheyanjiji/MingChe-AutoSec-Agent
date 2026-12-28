"""仅对固定合成数据执行容器回归。"""

import io
import json
import queue
import subprocess
import threading
import time
import zipfile

from .demo import CHECK, IMAGE, sample


def cleanup(name):
    """仅移除本任务标签对应容器，无法确认时保留阻断标记。"""
    if not name:
        return True
    try:
        ids = subprocess.check_output(
            ["docker", "ps", "-aq", "--filter", "label=chengming=" + name],
            stderr=subprocess.PIPE,
            timeout=6,
        ).split()
        for cid in ids:
            subprocess.run(
                ["docker", "rm", "-f", cid.decode()], capture_output=True, check=True, timeout=8
            )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def regression(mode, seconds, name, pulse):
    """使用不可变镜像 ID，轮询停止请求和容器资源。"""
    with zipfile.ZipFile(io.BytesIO(sample(mode))) as z:
        fixture = z.read("fields.json")
    image = (
        subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE],
            timeout=8,
            stderr=subprocess.PIPE,
        )
        .decode()
        .strip()
    )
    pulse("image", "镜像 " + image)
    cmd = [
        "docker",
        "run",
        "--name",
        name,
        "--label",
        "chengming=" + name,
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--memory=64m",
        "--cpus=0.5",
        "--pids-limit=16",
        "-i",
        image,
        "python",
        "-I",
        "-c",
        CHECK,
    ]
    done = threading.Event()
    samples = queue.Queue()

    def collect():
        """独立采集 Docker 指标，避免阻塞停止请求和进程心跳。"""
        while not done.wait(0.2):
            try:
                stats = subprocess.run(
                    ["docker", "stats", "--no-stream", "--format", "{{json .}}", name],
                    timeout=5,
                    capture_output=True,
                    text=True,
                )
                if stats.returncode == 0 and stats.stdout.strip():
                    record = json.loads(stats.stdout)
                    samples.put(
                        json.dumps(
                            {
                                k: record.get(k)
                                for k in (
                                    "CPUPerc",
                                    "MemUsage",
                                    "MemPerc",
                                    "NetIO",
                                    "BlockIO",
                                    "PIDs",
                                )
                            }
                        )
                    )
            except (ValueError, OSError, subprocess.TimeoutExpired):
                pass
            if done.wait(0.8):
                return

    deadline = time.monotonic() + seconds
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as proc:
        threading.Thread(target=collect, daemon=True).start()
        try:
            while True:
                try:
                    out, _ = proc.communicate(fixture, timeout=0.4)
                    if proc.returncode:
                        raise OSError()
                    return json.loads(out)
                except subprocess.TimeoutExpired:
                    fixture = None
                    pulse()
                    if time.monotonic() > deadline:
                        raise TimeoutError()
                    while not samples.empty():
                        pulse("metric", samples.get_nowait())
        finally:
            done.set()
            if proc.poll() is None:
                proc.kill()
