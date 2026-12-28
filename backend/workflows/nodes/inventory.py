import json


def run(ctx):
    """从已授权版本获取清单，不重新拉取仓库。"""
    data = json.loads(ctx.row["snapshot"])
    if not data or "invalid" in data:
        raise ValueError("清单无效")
    return {"files": data["files"], "digest": data["digest"]}
