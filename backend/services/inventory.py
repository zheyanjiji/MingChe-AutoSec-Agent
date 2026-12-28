"""在内存中校验压缩目录并读取声明，不解压工程。"""

import hashlib
import io
import json
import re
import stat
import tomllib
import zipfile
from collections import Counter
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET

from .policy import assess

LIMIT = 20 * 1024**2
LANG = {
    ".py": "Python",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
}
FRAMEWORKS = {
    "fastapi",
    "flask",
    "django",
    "vue",
    "react",
    "express",
    "spring-boot",
    "gin",
    "actix-web",
    "axum",
}


def declarations(path, raw):
    """按清单类型提取声明版本、直接依赖数量与常见框架。"""
    text = raw.decode("utf-8-sig")
    if path.name == "pyproject.toml":
        project = tomllib.loads(text).get("project", {})
        deps = project.get("dependencies", [])
        runtime = project.get("requires-python", "未声明")
        language = "Python"
    elif path.name == "requirements.txt":
        deps = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "-"))
        ]
        runtime, language = "未声明", "Python"
    elif path.name == "package.json":
        obj = json.loads(text)
        deps = list({**obj.get("dependencies", {}), **obj.get("devDependencies", {})})
        runtime, language = obj.get("engines", {}).get("node", "未声明"), "Node.js"
    elif path.name == "go.mod":
        versions = re.findall(r"(?m)^go\s+([\d.]+)", text)
        runtime, language = (versions or ["未声明"])[0], "Go"
        deps = re.findall(r"(?m)^\s*(?:require\s+)?\S+/([\w.-]+)\s+v\d", text)
    elif path.name == "Cargo.toml":
        project = tomllib.loads(text)
        language, runtime = (
            "Rust",
            project.get("package", {}).get("rust-version", "未声明"),
        )
        deps = list(project.get("dependencies", {}))
    else:
        # Maven 仅解析静态声明，拒绝带文档类型或实体的清单。
        if "<!" in text.replace("<!--", "") and re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):
            raise ValueError("不支持 XML 实体声明")
        root = ET.fromstring(text)
        language = "Java"
        runtime = (
            root.findtext("{*}properties/{*}java.version")
            or root.findtext("{*}properties/{*}maven.compiler.release")
            or "未声明"
        )
        deps = [node.text or "" for node in root.findall(".//{*}dependency/{*}artifactId")]
        deps = ["spring-boot" if dep.startswith("spring-boot") else dep for dep in deps]
    if not isinstance(deps, list) or not isinstance(runtime, str):
        raise ValueError("声明类型错误")
    names = {re.split(r"[^a-z0-9_-]", dep.strip().lower())[0] for dep in deps}
    return {
        "path": str(path),
        "language": language,
        "runtime": runtime[:80],
        "frameworks": sorted(names & FRAMEWORKS),
        "dependencies": len(deps),
    }


def inspect_zip(data):
    """限制路径、大小和文件类型，并将清单交给基线规则。"""
    if len(data) > LIMIT:
        raise ValueError("上传超过 20 MiB")
    paths = set()
    seen, languages, manifests, warnings = set(), Counter(), [], []
    total = count = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.infolist()) > 3000:
            raise ValueError("条目超过 3000")
        for entry in archive.infolist():
            name = entry.orig_filename
            path = PurePosixPath(name)
            key = str(path).casefold()
            if (
                not path.parts
                or path.is_absolute()
                or ".." in path.parts
                or any(c in name for c in "\\:")
                or not name.isprintable()
                or len(name) > 300
                or key in seen
                or stat.S_ISLNK(entry.external_attr >> 16)
                or entry.flag_bits & 1
                or entry.compress_type not in (0, 8)
            ):
                raise ValueError("路径、重复项或压缩方式不符合要求")
            seen.add(key)
            total += entry.file_size
            if total > 80 * 1024**2:
                raise ValueError("声明展开大小超过 80 MiB")
            if entry.is_dir():
                continue
            paths.add(path)
            count += 1
            if lang := LANG.get(path.suffix.lower()):
                languages[lang] += 1
            if path.name in (
                "requirements.txt",
                "pyproject.toml",
                "package.json",
                "pom.xml",
                "go.mod",
                "Cargo.toml",
            ):
                if entry.file_size > 256 * 1024:
                    warnings.append(f"{path} 超过清单上限，已跳过")
                    continue
                try:
                    manifests.append(declarations(path, archive.read(entry)))
                except (
                    ValueError,
                    AttributeError,
                    TypeError,
                    RecursionError,
                    ET.ParseError,
                ):
                    warnings.append(f"{path} 声明无法解析")
    if not count:
        raise ValueError("压缩包内没有文件")
    if not manifests:
        warnings.append("没有可用的依赖清单，无法确认运行环境")
    return dict(
        digest=hashlib.sha256(data).hexdigest(),
        files=count,
        languages=dict(languages),
        manifests=manifests,
        warnings=warnings,
        policy=assess(manifests, paths),
    )
