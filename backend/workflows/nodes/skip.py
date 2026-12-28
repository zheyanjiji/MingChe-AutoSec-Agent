def run(ctx):
    """区分没有许可套件和配置主动关闭。"""
    return {
        "reason": "配置已关闭回归"
        if not ctx.options["enable_regression"]
        else "基线核对，未执行上传代码"
    }
