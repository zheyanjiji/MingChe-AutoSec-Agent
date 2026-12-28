from ..assistants import explain


def run(ctx):
    """归集数量及可选的本地说明，不能更改断言。"""
    checks = ctx.results.get("regression", {}).get("checks", {})
    return {
        "pending": ctx.results["baseline"]["pending"] + sum(not ok for ok in checks.values()),
        "notes": explain(ctx.results) if ctx.options["explanations"] else {},
    }
