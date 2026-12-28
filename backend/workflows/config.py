"""校验独立的工作流配置，避免拼写错误静默生效。"""

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

FILE = Path(__file__).with_name("workflow.toml")


class Options(BaseModel):
    """配置结构与取值限制，实际取值只在 TOML 中维护。"""

    model_config = ConfigDict(strict=True, extra="forbid")
    engine: Literal["langgraph", "sequential"]
    enable_regression: bool
    match_images: bool
    retries: int = Field(ge=0, le=3)
    resume_limit: int = Field(ge=0, le=3)
    explanations: bool
    labels: dict[str, str]

    @field_validator("labels")
    @classmethod
    def check_labels(cls, value):
        """确保所有节点都有简短、非空的显示名。"""
        if set(value) != {
            "inventory",
            "profile",
            "baseline",
            "regression",
            "skip",
            "collect",
            "report",
        } or any(not s.strip() or len(s) > 60 for s in value.values()):
            raise ValueError("请核对 labels 的节点标识和名称")
        return value


def load():
    """创建任务时读取一次，支持 Windows UTF-8 BOM。"""
    return Options.model_validate(
        tomllib.loads(FILE.read_text(encoding="utf-8-sig"))
    ).model_dump()
