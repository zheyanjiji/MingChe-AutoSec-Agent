"""四个可独立替换的解释函数。当前只使用本地规则。"""


def environment(data):
    """说明本地镜像的匹配程度。"""
    rows = data["profile"]["matches"]
    return (
        f"已匹配 {sum(bool(m.get('image_id')) for m in rows)} / {len(rows)} 份声明"
        if rows
        else "未进行镜像匹配"
    )


def records(data):
    """概括规则数量。"""
    return f"基线检查 {data['baseline']['count']} 项"


def verification(data):
    """解释跳过原因或固定套件结果。"""
    if "skip" in data:
        return data["skip"]["reason"]
    results = data["regression"]["checks"]
    return f"回归通过 {sum(results.values())} / {len(results)} 项"


def priority(data):
    """提供复核顺序建议，不生成风险评级。"""
    if not all(data.get("regression", {}).get("checks", {}).values()):
        return "优先核对未通过的回归项"
    return "请核对清单依据" if data["baseline"]["pending"] else "暂无基线待复核项"


def explain(data):
    """说明错误时单项降级，不阻塞评估。"""
    import copy

    notes = {}
    for fn in (environment, records, verification, priority):
        try:
            text = fn(copy.deepcopy(data))
            if not isinstance(text, str) or not text.strip() or len(text) > 300:
                raise ValueError()
        except Exception:
            text = "说明不可用，请查看原始记录"
        notes[fn.__name__] = text
    return notes
