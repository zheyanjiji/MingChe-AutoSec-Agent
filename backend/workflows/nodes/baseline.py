import json


def run(ctx):
    """归纳接入时已计算的基线，按冻结版本保留历史口径。"""
    data = json.loads(ctx.row["snapshot"])
    rules = data.get("policy", [])
    return {
        "count": len(rules),
        "pending": sum(not item["ok"] for item in rules) + len(data["warnings"]),
    }
