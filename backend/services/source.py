"""受信 HTTPS 来源与不可变版本。所有路径和命令选项由服务端控制。"""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException

from backend import db

from .inventory import LIMIT, inspect_zip


def repositories():
    """读取管理员配置的精确地址，拒绝凭证、查询参数和非 HTTPS 来源。"""
    allowed = []
    for url in os.getenv("CHENGMING_GIT_URLS", "").split(","):
        url = url.strip()
        if (
            re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?/[a-zA-Z0-9._/-]+", url)
            and urlsplit(url).hostname
        ):
            allowed.append(url)
    return allowed


def fetch(url, ref):
    """浅取指定分支或标签，按实际 commit 导出快照，不检出工作树。"""
    if (
        url not in repositories()
        or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,150}", ref)
        or ".." in ref
    ):
        raise HTTPException(422, "仓库或分支未获准")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_ALLOW_PROTOCOL="https",
    )
    with tempfile.TemporaryDirectory() as folder:

        def run(*args):
            """隔离个人 Git 配置、禁用重定向和交互式认证。"""
            return subprocess.run(
                ["git", "-c", "http.followRedirects=false", "-c", "credential.helper=", *args],
                cwd=folder,
                env=env,
                timeout=60,
                capture_output=True,
                check=True,
            ).stdout

        try:
            run("init", "-q")
            run("fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", url, ref)
            commit = run("rev-parse", "FETCH_HEAD^{commit}").decode().strip()
            files = run("ls-tree", "-rl", commit).splitlines()
            if (
                len(files) > 3000
                or sum(int(x.split()[3]) for x in files if x.split()[3].isdigit())
                > 80 * 1024**2
            ):
                raise HTTPException(413, "Git 快照超限")
            if any(x.startswith((b"120000", b"160000")) for x in files):
                raise HTTPException(422, "不接收链接和子模块")
            run("archive", "--format=zip", "-o", "snapshot.zip", commit)
            path = Path(folder) / "snapshot.zip"
            if path.stat().st_size > LIMIT:
                raise HTTPException(413, "Git 压缩包超限")
            return path.read_bytes(), commit
        except (OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(502, "无法取得仓库版本，请检查地址、分支和网络") from exc


def inspect(data):
    """统一 ZIP 与 Git 输入的错误边界。"""
    try:
        return inspect_zip(data)
    except (
        ValueError,
        zipfile.BadZipFile,
        EOFError,
        zlib.error,
        NotImplementedError,
        RuntimeError,
        OverflowError,
    ) as exc:
        raise HTTPException(422, "压缩包无效、超限或包含不允许的条目") from exc


def revision(c, pid, source, data, summary, keep=False, commit=None):
    """默认仅保留清单，显式勾选后才在隔离目录按项目去重存包。"""
    digest = summary["digest"]
    if keep:
        key = f"{pid}/{digest}.zip"
        path = db.DB.parent / "artifacts" / key
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise HTTPException(409, "已保存制品摘要不一致")
        c.execute(
            "INSERT OR IGNORE INTO artifacts VALUES(?,?,?,?)", (pid, digest, len(data), key)
        )
    vid = str(uuid4())
    c.execute(
        "INSERT INTO revisions(id,pid,source,digest,commit_id,snapshot,kept) VALUES(?,?,?,?,?,?,?)",
        (vid, pid, source, digest, commit, json.dumps(summary), int(keep)),
    )
    return vid
