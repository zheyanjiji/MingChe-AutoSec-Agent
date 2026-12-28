"""按任务版本校验已有审计记录；仅访问压缩包内声明的文本位置。"""

import hashlib
import io
import json
import re
import zipfile
from pathlib import PurePosixPath
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend import db

from .demo import sample

SECRET = re.compile(
    r"(?i)(password|passwd|secret|authorization|api[_-]?key|token|private key|bearer\s+|://[^/ ]+:[^/ ]+@)"
)


def mask(text):
    """对常见凭据行整体遮盖；上传方仍需事先脱敏。"""
    return "\n".join("[已脱敏]" if SECRET.search(line) else line for line in text.split("\n"))


class Location(BaseModel):
    """只允许普通相对路径，一行从 1 开始。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(min_length=1, max_length=300)
    line: int = Field(ge=1, le=1000000)

    @field_validator("path")
    @classmethod
    def validate_path(cls, path):
        """拒绝绝对路径、别名、隐藏目录和凭据文件。"""
        p = PurePosixPath(path)
        if (
            not p.parts
            or p.is_absolute()
            or str(p) != path
            or not path.isprintable()
            or "\\" in path
            or ":" in path
            or any(s.startswith(".") for s in p.parts)
            or p.suffix.lower() in (".pem", ".key", ".p12", ".pfx")
        ):
            raise ValueError("路径不允许")
        return path


class Record(Location):
    """已有位置与轨迹，不接受调用方指定审核状态。"""

    schema_version: Literal[1]
    external_key: str = Field(pattern=r"^[\w.-]{1,64}$")
    revision_digest: str = Field(pattern="^[a-f0-9]{64}$")
    category: str = Field(min_length=1, max_length=100)
    origin: str = Field(min_length=1, max_length=160)
    trace: list[Location] = Field(default_factory=list, max_length=24)
    expected: str = Field(default="", max_length=1000)
    observed: str = Field(default="", max_length=1000)
    attachment: str = Field(default="", max_length=12000)


def sha(data):
    """使用与版本相同的字节摘要口径。"""
    return hashlib.sha256(data).hexdigest()


def source_zip(row):
    """原包缺失或被替换时拒绝读取；不从任意磁盘路径读取源码。"""
    summary = json.loads(row["summary"])
    digest = summary["digest"]
    try:
        if row["kept"]:
            raw = (db.DB.parent / "artifacts" / row["pid"] / (digest + ".zip")).read_bytes()
        elif summary.get("source") in ("multi", "v1", "v2"):
            raw = sample(summary["source"])
        else:
            return None
        if sha(raw) != digest:
            raise HTTPException(409, "版本摘要不一致")
        return zipfile.ZipFile(io.BytesIO(raw))
    except (OSError, zipfile.BadZipFile) as exc:
        raise HTTPException(409, "快照不可用") from exc


def lines_at(archive, loc):
    """只读限长 UTF-8 文本，保留换行以便后续生成补丁。"""
    try:
        entry = archive.getinfo(loc.path)
        if entry.file_size > 512 * 1024:
            raise ValueError("文件超过 512 KiB")
        text = archive.read(entry).decode("utf-8")
        if "\x00" in text or "PRIVATE KEY-----" in text:
            raise ValueError("不支持此文件")
        lines = text.splitlines(keepends=True)
        if loc.line > len(lines):
            raise ValueError("行号超出文件范围")
        return lines
    except (KeyError, UnicodeError, zipfile.BadZipFile) as exc:
        raise ValueError("文件不存在或无法读取") from exc


def listing(c, rid):
    """归集外部记录与复核历史，不将回归结果升级为已验证。"""
    items = []
    for row in c.execute(
        "SELECT f.*,e.expected,e.observed,length(e.attachment)>0 has_attachment FROM findings f JOIN evidence e ON f.id=e.fid WHERE rid=? ORDER BY f.rowid",
        (rid,),
    ):
        item = dict(row)
        item.update(json.loads(item.pop("record")))
        item["reviews"] = [
            dict(r)
            for r in c.execute(
                "SELECT r.*,u.name FROM reviews r JOIN users u ON u.id=r.uid WHERE fid=? ORDER BY version",
                (row["id"],),
            )
        ]
        status = item["reviews"][-1]["decision"] if item["reviews"] else "pending"
        item["status"] = status
        item["verification"] = "Verified" if status == "verified" else "Unverified"
        item["patches"] = []
        for patch in c.execute(
            "SELECT * FROM patches WHERE fid=? ORDER BY rowid", (row["id"],)
        ):
            decisions = [
                dict(d)
                for d in c.execute(
                    "SELECT d.*,u.name FROM decisions d JOIN users u ON u.id=d.uid WHERE patch_id=? ORDER BY d.id",
                    (patch["id"],),
                )
            ]
            item["patches"].append(dict(patch, decisions=decisions))
        items.append(item)
    excluded = sum(i["status"] == "false_positive" for i in items)
    verified = sum(i["status"] == "verified" for i in items)
    return dict(
        items=items,
        excluded=excluded,
        verified=verified,
        pending=len(items) - excluded - verified,
    )
