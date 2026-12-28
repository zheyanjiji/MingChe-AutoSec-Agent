"""整图入口。添加节点时在这里注册并连接，业务逻辑放到 nodes 目录。"""

from .execution import bind
from .nodes import baseline, collect, inventory, profile, regression, report, skip
from .state import Context, State


def route(state: State) -> str:
    """只有获准的内置样例可以进入固定回归。"""
    return "regression" if state["perform_regression"] else "skip"


def build_graph(ctx: Context):
    """为当前任务组装独立图，避免跨任务共享上下文。"""
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(State)
    graph.add_node("inventory", bind(ctx, "inventory", inventory.run))
    graph.add_node("profile", bind(ctx, "profile", profile.run))
    graph.add_node("baseline", bind(ctx, "baseline", baseline.run))
    graph.add_node("regression", bind(ctx, "regression", regression.run))
    graph.add_node("skip", bind(ctx, "skip", skip.run))
    graph.add_node("collect", bind(ctx, "collect", collect.run))
    graph.add_node("report", bind(ctx, "report", report.run))

    graph.add_edge(START, "inventory")
    graph.add_edge("inventory", "profile")
    graph.add_edge("profile", "baseline")
    graph.add_conditional_edges("baseline", route, {"regression": "regression", "skip": "skip"})
    graph.add_edge("regression", "collect")
    graph.add_edge("skip", "collect")
    graph.add_edge("collect", "report")
    graph.add_edge("report", END)
    return graph.compile()


def execute(ctx: Context):
    """同一任务只选择一个执行器，返回统一业务结果。"""
    state: State = {
        "run_id": ctx.row["id"],
        "revision_id": ctx.row["revision_id"],
        "ruleset": ctx.config["ruleset"],
        "perform_regression": bool(ctx.container and ctx.options["enable_regression"]),
        "outputs": [],
    }
    if ctx.options["engine"] == "langgraph":
        build_graph(ctx).invoke(state, config={"configurable": {"thread_id": state["run_id"]}})
    else:
        from .sequential import execute_linear

        execute_linear(ctx, state)
    return report.materialize(ctx)
