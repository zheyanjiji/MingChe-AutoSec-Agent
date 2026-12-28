"""无需载入 LangGraph 的对照执行器。"""

from .execution import bind
from .nodes import baseline, collect, inventory, profile, regression, report, skip


def execute_linear(ctx, state):
    """与整图共用业务节点和持久化规则。"""
    branch = regression if state["perform_regression"] else skip
    for module in (inventory, profile, baseline, branch, collect, report):
        name = module.__name__.split(".")[-1]
        state.update(bind(ctx, name, module.run)(state))
