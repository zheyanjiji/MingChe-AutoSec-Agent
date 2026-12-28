def run(ctx):
    """只调用内置合成套件，不接受用户提供的执行命令。"""
    if ctx.row["source"] not in ("v1", "v2") or not ctx.container:
        raise ValueError("回归来源无效")
    return {
        "checks": ctx.regression(
            ctx.row["source"], ctx.config["timeout"], ctx.container, ctx.pulse
        )
    }
