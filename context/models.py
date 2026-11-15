"""T8 上下文条目与装配快照的数据契约。

本模块只定义不可变数据结构，不做 IO，不引用 agents 包。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ContextKind(StrEnum):
    """三类上下文：常驻、单次、派生。"""

    RESIDENT = "resident"
    SINGLE_TURN = "single_turn"
    DERIVED = "derived"


class DropReason(StrEnum):
    """条目未进入最终 messages 的原因。"""

    BUDGET_EXCEEDED = "budget_exceeded"
    SUMMARIZED = "summarized"


class ContextItem(BaseModel):
    """打包的最小单位：带稳定标识、类别、角色、优先级与来源。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: str = Field(min_length=1, max_length=128)
    kind: ContextKind
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)
    priority: int = Field(default=50, ge=0, le=100)
    droppable: bool = True
    source: str | None = None
    tokens: int | None = Field(default=None, ge=0)
    summarized_from: tuple[str, ...] = ()

    @field_validator("item_id", "content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class SnapshotItem(BaseModel):
    """快照中的单条记录：不含全文，只保留限长预览。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: str
    kind: ContextKind
    role: str
    tokens: int = Field(ge=0)
    included: bool
    drop_reason: DropReason | None = None
    content_preview: str = Field(max_length=80)
    summarized_from: tuple[str, ...] = ()


class ContextSnapshot(BaseModel):
    """一次装配的可核对记录。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: str
    budget_tokens: int = Field(ge=0)
    fixed_tokens: int = Field(ge=0)
    used_tokens: int = Field(ge=0)
    items: tuple[SnapshotItem, ...]
    dropped: tuple[str, ...]
    assembly_digest: str
    summary_failed: bool = False


class ContextAssembly(BaseModel):
    """完整装配结果：消息、被裁标识与快照。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    messages: list[dict[str, str]]
    dropped: list[str]
    snapshot: ContextSnapshot


__all__ = [
    "ContextAssembly",
    "ContextItem",
    "ContextKind",
    "ContextSnapshot",
    "DropReason",
    "SnapshotItem",
]