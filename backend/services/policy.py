"""只检查包内可核对的依赖管理证据，缺失项交人工复核。"""

from pathlib import PurePosixPath

# 规则只观察清单同目录，工作区共享文件需人工确认。
EVIDENCE = {
    "package.json": (
        "锁文件",
        ["package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock"],
    ),
    "pyproject.toml": ("锁文件", ["uv.lock", "poetry.lock", "pdm.lock"]),
    "Cargo.toml": ("锁文件", ["Cargo.lock"]),
    "go.mod": ("校验清单", ["go.sum"]),
    "pom.xml": ("构建工具配置", [".mvn/wrapper/maven-wrapper.properties"]),
}


def assess(manifests, paths):
    """分别记录声明与配套文件存在性，避免把缺失证据标成漏洞。"""
    results = []
    for item in manifests:
        path = PurePosixPath(item["path"])
        if path.name == "requirements.txt":
            continue  # 单独的依赖列表不承担解释器版本声明职责。
        declared = item["runtime"].strip() not in ("", "未声明")
        results.append(
            dict(
                path=str(path),
                title="运行时版本声明",
                ok=declared,
                evidence=item["runtime"],
                advice="确认运行时约束或补充独立环境说明",
            )
        )
        label, candidates = EVIDENCE[path.name]
        found = [name for name in candidates if path.parent / name in paths]
        shared = [
            str(parent / name)
            for parent in path.parent.parents
            for name in candidates
            if parent / name in paths
        ]
        if not found and shared:
            label += "（共享配置待确认）"
        results.append(
            dict(
                path=str(path),
                title=label,
                ok=bool(found),
                evidence=", ".join(found or shared) or "同目录未见 " + " / ".join(candidates),
                advice="核对共享工作区或构建流程中的" + label,
            )
        )
    return results
