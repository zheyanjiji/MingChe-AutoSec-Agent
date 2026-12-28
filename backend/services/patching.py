"""受限单行修订。生成统一差异，在一次性文件中校验，不运行上传代码。"""

import difflib
import http.client
import json
import os
import subprocess
import tempfile
from pathlib import Path

from fastapi import HTTPException

from .evidence import Location, lines_at, mask, sha, source_zip


def suggest(line, goal):
    """仅向本机 Ollama 发送脱敏后的单行和目标，不携带文件路径。"""
    model = os.getenv("CHENGMING_MODEL")
    if not model:
        raise HTTPException(503, "未配置本地模型，仍可人工修改")
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=30)
    try:
        data = dict(
            model=model,
            stream=False,
            format={
                "type": "object",
                "required": ["replacement"],
                "additionalProperties": False,
                "properties": {"replacement": {"type": "string", "maxLength": 1000}},
            },
            keep_alive=0,
            options={"num_predict": 300, "temperature": 0},
            prompt="按目标修订单行，仅返回 JSON 对象，唯一字段 replacement 是修订后的完整一行。"
            + json.dumps(dict(line=mask(line), goal=mask(goal)), ensure_ascii=False),
        )
        conn.request(
            "POST", "/api/generate", json.dumps(data), {"Content-Type": "application/json"}
        )
        resp = conn.getresponse()
        if resp.status != 200:
            raise ValueError()
        result = json.loads(json.loads(resp.read(32768))["response"])
        if (
            not isinstance(result, dict)
            or set(result) != {"replacement"}
            or not isinstance(result["replacement"], str)
        ):
            raise ValueError()
        return result["replacement"]
    except (http.client.HTTPException, OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(503, "模型不可用或输出无效，请重试或改用人工修订") from exc
    finally:
        conn.close()


def build(row, record, body):
    """只修改记录所在行，差异和检查结果由程序生成。"""
    loc = Location(path=record["path"], line=record["line"])
    archive = source_zip(row)
    if not archive:
        raise HTTPException(409, "没有可校验的源码快照")
    with archive:
        lines = lines_at(archive, loc)
    original = lines[loc.line - 1]
    line = original.rstrip("\r\n")
    if line != body.original or len(line) > 500 or mask(line) != line:
        raise HTTPException(409, "原行过期、过长或已脱敏")
    new = suggest(line, body.goal) if body.model else body.replacement
    if (
        not new
        or len(new) > 1000
        or new.splitlines() != [new]
        or "\x00" in new
        or new == line
        or mask(new) != new
    ):
        raise HTTPException(422, "请提供不同且不含凭据的单行修订")
    updated = lines.copy()
    updated[loc.line - 1] = new + original[len(line) :]
    before = "".join(lines).encode()
    after = "".join(updated).encode()

    # 文件名限制在记录声明内；临时校验只使用固定文件名。
    def diff(path):
        """生成可处理末行无换行符的统一差异。"""
        parts = difflib.unified_diff(lines, updated, "a/" + path, "b/" + path, n=3)
        return "".join(
            x if x.endswith("\n") else x + "\n\\ No newline at end of file\n" for x in parts
        )

    patch = diff(loc.path)
    if len(patch) > 16000 or any(mask(v) != v for v in patch.splitlines()):
        raise HTTPException(422, "上下文过长或含敏感字段")
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / "file"
        target.write_bytes(before)
        try:
            for options in (["--check"], []):
                subprocess.run(
                    ["git", "-c", "apply.whitespace=nowarn", "apply", *options, "-"],
                    cwd=temp,
                    input=diff("file").encode(),
                    capture_output=True,
                    timeout=5,
                    check=True,
                )
        except (OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(422, "副本应用失败，请检查 Git 和修订上下文") from exc
        if target.read_bytes() != after:
            raise HTTPException(409, "修订结果不一致")
    status = "skipped"
    if loc.path == "fields.json" and json.loads(row["summary"])["source"] in ("v1", "v2"):
        try:
            status = "pass" if json.loads(after) == ["display_name"] else "fail"
        except ValueError:
            status = "fail"
    return dict(
        diff=patch, digest=sha(patch.encode()), result_digest=sha(after), regression=status
    )
