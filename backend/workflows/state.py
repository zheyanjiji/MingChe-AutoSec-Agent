"""图中只传递引用和分支标志，运行时资源不写入图状态。"""

from dataclasses import dataclass, field
from typing import Callable, TypedDict


class State(TypedDict):
    run_id: str
    revision_id: str
    ruleset: str
    perform_regression: bool
    outputs: list[str]


@dataclass
class Context:
    row: object
    token: str
    container: str | None
    config: dict
    pulse: Callable
    regression: Callable
    results: dict = field(default_factory=dict)

    @property
    def options(self):
        """已冻结的工作流选项。"""
        return self.config["workflow"]
