"""按每份清单匹配受信的本地镜像，不拉取或执行工程代码。"""

import json
import os
import re
import subprocess

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import Version

from .demo import IMAGE

DEFAULT = {
    "Python": {"3.12": IMAGE},
    "Node.js": {"22": "node:22-alpine"},
    "Java": {"21": "eclipse-temurin:21-jre"},
    "Go": {"1.22": "golang:1.22-alpine"},
    "Rust": {"1.80": "rust:1.80-alpine"},
}


def catalog():
    """运维可替换候选表，配置错误时明确拒绝。"""
    items = json.loads(os.getenv("CHENGMING_RUNTIMES", json.dumps(DEFAULT)))
    for lang, choices in items.items():
        if lang not in DEFAULT or len(choices) > 10:
            raise ValueError("运行时配置无效")
        for version, tag in choices.items():
            if not re.fullmatch(r"\d+(\.\d+){0,2}", version) or not re.fullmatch(
                r"[a-zA-Z0-9][a-zA-Z0-9._:/@-]{0,220}", tag
            ):
                raise ValueError("镜像配置无效")
    return items


def local_images():
    """一次读取 Docker 标签和不可变 ID，无 Docker 仍可使用清单模式。"""
    try:
        output = subprocess.check_output(
            [
                "docker",
                "image",
                "ls",
                "--no-trunc",
                "--format",
                "{{.Repository}}:{{.Tag}} {{.ID}}",
            ],
            timeout=4,
            stderr=subprocess.PIPE,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    result = {}
    for line in output.splitlines():
        tag, identifier = line.split()
        result[tag] = result[identifier] = identifier
    return result


def accepts(lang, rule, version):
    """支持常用范围，无法解析的表达式保留人工复核。"""
    if lang == "Python":
        return Version(version) in SpecifierSet(rule)
    if lang in ("Go", "Rust"):
        return Version(version) >= Version(rule)
    if lang == "Java":
        return Version(version).major == Version(rule.removeprefix("1.")).major
    if lang != "Node.js":
        return False
    for group in rule.split("||"):
        value = Version(version)
        if re.fullmatch(r"v?\d+(\.\d+){0,2}(\.[x*])?", group.strip()):
            prefix = re.sub(r"\.[x*]$", "", group.strip().lstrip("v"))
            if value.release[: len(prefix.split("."))] == Version(prefix).release:
                return True
        elif group.strip().startswith("^"):
            lower = Version(group.strip()[1:])
            if lower.major and lower <= value < Version(str(lower.major + 1)):
                return True
        elif group.strip() and value in SpecifierSet(re.sub(r"\s+", ",", group.strip())):
            return True
    return False


def match(manifests, items, images):
    """优先选择本地已有的最高兼容版本，同时展示未命中的原因。"""
    rows = []
    for m in manifests:
        lang, rule = m["language"], m["runtime"].strip()
        row = dict(path=m["path"], language=lang, rule=rule, status="没有兼容配置")
        rows.append(row)
        if rule in ("", "未声明", "未解析"):
            row["status"] = "未声明版本"
            continue
        try:
            for version, tag in sorted(
                items.get(lang, {}).items(), key=lambda x: Version(x[0]), reverse=True
            ):
                if not accepts(lang, rule, version):
                    continue
                identifier = (images or {}).get(tag)
                if identifier or "image" not in row:
                    row.update(
                        version=version,
                        image=tag,
                        image_id=identifier,
                        status="本地可用"
                        if identifier
                        else "Docker 不可用"
                        if images is None
                        else "本地缺少镜像",
                    )
                if identifier:
                    break
        except (ValueError, InvalidSpecifier):
            row["status"] = "版本约束待确认"
    return rows
