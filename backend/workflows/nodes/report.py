import json


def run(ctx):
    """保存报告索引；业务快照由 Worker 在容器回收后提交。"""
    return {
        "summary_ref": ctx.row["revision_id"],
        "checks_ref": "regression" if "regression" in ctx.results else None,
    }


def materialize(ctx):
    """由不可变版本和已提交节点输出重建报告，避免重复存储源码清单。"""
    summary = json.loads(ctx.row["snapshot"])
    summary.update(
        source=ctx.row["source"],
        timeout=ctx.config["timeout"] if "regression" in ctx.results else None,
        matches=ctx.results["profile"]["matches"],
        workflow=ctx.results["collect"],
        skipped=ctx.results.get("skip", {}).get("reason"),
    )
    return summary, ctx.results.get("regression", {}).get("checks")
