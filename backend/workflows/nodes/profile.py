import json

from backend.services.runtimes import catalog, local_images, match


def run(ctx):
    """按任务中的候选表进行匹配，缺少镜像仍可生成基线报告。"""
    manifests = json.loads(ctx.row["snapshot"])["manifests"]
    if not ctx.options["match_images"]:
        return {"matches": [], "disabled": True}
    images = local_images() if manifests else None
    return {"matches": match(manifests, ctx.config.get("runtimes") or catalog(), images)}
