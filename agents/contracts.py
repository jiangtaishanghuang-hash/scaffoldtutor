"""T7 AgentUnit 的数据契约与稳定错误码。

本模块只定义数据结构，不做 IO、不引用模型 SDK。
"""

from __future__ import annotations

from enum import StrEnum
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


@dataclass(frozen=True, slots=True)
class ModelReply:
    """一次模型请求的原始返回：只承载文本，不承载业务结构。

    `run_agent` 用它做解析与强校验；计划生成只取 `text`（6.2 决策 A）。
    """

    text: str
    finish_reason: str | None = None
    token_usage: dict[str, int] | None = None



class ErrorCode(StrEnum):
    """稳定错误码：失败必须归入其中之一，禁止笼统的「调用失败」。"""

    MANIFEST_INVALID = "MANIFEST_INVALID"
    MANIFEST_DUPLICATE = "MANIFEST_DUPLICATE"
    OUTPUT_SCHEMA_UNKNOWN = "OUTPUT_SCHEMA_UNKNOWN"
    AGENT_NOT_FOUND = "AGENT_NOT_FOUND"
    INPUT_INVALID = "INPUT_INVALID"
    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    OUTPUT_UNSTRUCTURED = "OUTPUT_UNSTRUCTURED"
    OUTPUT_SCHEMA_INVALID = "OUTPUT_SCHEMA_INVALID"
    AGENT_EXECUTION_FAILED = "AGENT_EXECUTION_FAILED"


CONFIG_ERROR_CODES: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.MANIFEST_INVALID,
        ErrorCode.MANIFEST_DUPLICATE,
        ErrorCode.OUTPUT_SCHEMA_UNKNOWN,
        ErrorCode.AGENT_NOT_FOUND,
    }
)

AGENT_ERROR_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.MANIFEST_INVALID: "Agent 配置非法",
    ErrorCode.MANIFEST_DUPLICATE: "Agent 配置重复",
    ErrorCode.OUTPUT_SCHEMA_UNKNOWN: "输出结构未注册",
    ErrorCode.AGENT_NOT_FOUND: "Agent 不存在",
    ErrorCode.INPUT_INVALID: "输入不合法",
    ErrorCode.MODEL_TIMEOUT: "模型调用超时",
    ErrorCode.MODEL_UNAVAILABLE: "模型不可用",
    ErrorCode.OUTPUT_UNSTRUCTURED: "模型输出不是结构化结果",
    ErrorCode.OUTPUT_SCHEMA_INVALID: "模型输出不满足结构约束",
    ErrorCode.AGENT_EXECUTION_FAILED: "Agent 执行失败",
}


def counts_toward_failure_rate(code: ErrorCode | None) -> bool:
    """配置类错误不进失败率分母，其余错误计入。"""
    return code is not None and code not in CONFIG_ERROR_CODES


def _require_non_blank(value: str) -> str:
    if not value or not value.strip():
        raise ValueError("must not be blank")
    return value


class AgentError(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: ErrorCode
    message: str
    secondary_code: str | None = None
    location: str | None = None

    @classmethod
    def of(
        cls,
        code: ErrorCode,
        *,
        secondary_code: str | None = None,
        location: str | None = None,
    ) -> "AgentError":
        return cls(
            code=code,
            message=AGENT_ERROR_MESSAGES[code],
            secondary_code=secondary_code,
            location=location,
        )


class AgentManifest(BaseModel):
    """Agent 的唯一配置来源：模型、温度、超时、预算、输出结构与提示。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: str
    model: str
    temperature: float = Field(ge=0, le=2)
    timeout_s: float = Field(gt=0, le=7)
    # 单次调用的输出上限（透传为模型 max_tokens），不是上下文预算。
    budget_tokens: int = Field(gt=0)
    # 上下文预算：由 MessageAssembler 消费。T7 只声明不裁剪，T8 的
    # ContextManager 才按它截断并回报 dropped。
    context_budget_tokens: int = Field(default=4000, gt=0, le=8000)
    output_schema: str
    prompt: str
    description: str | None = None

    @field_validator("agent_id", "model", "output_schema", "prompt")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        return _require_non_blank(value)


class AgentRequest(BaseModel):
    """调用信封。payload 的类型校验刻意留在 run_agent 内，以便失败仍能
    归入 INPUT_INVALID 并留下审计记录，而不是在构造请求时抛异常。"""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    agent_id: str
    payload: Any

    @field_validator("agent_id")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        return _require_non_blank(value)


class AgentUsage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str
    duration_ms: int = Field(ge=0)
    finish_reason: str | None = None
    token_usage: dict[str, int] | None = None
    # 被上下文预算裁掉的条目标识；T7 恒为空，T8 由 ContextManager 填充。
    dropped: list[str] = Field(default_factory=list)


class AgentOutcome(BaseModel):
    """一次 Agent 调用的结论：成功必带结果，失败必带错误码且无部分结果。"""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    ok: bool
    agent_id: str
    result: Any = None
    error: AgentError | None = None
    usage: AgentUsage | None = None
    record_persisted: bool = False

    @model_validator(mode="after")
    def _invariants(self) -> "AgentOutcome":
        if self.ok != (self.error is None):
            raise ValueError("ok must equal (error is None)")
        if self.ok and not isinstance(self.result, BaseModel):
            raise ValueError("successful outcome requires a pydantic result")
        if not self.ok and self.result is not None:
            raise ValueError("failed outcome must not carry a result")
        return self

    @classmethod
    def success(
        cls,
        agent_id: str,
        result: BaseModel,
        usage: AgentUsage,
        record_persisted: bool,
    ) -> "AgentOutcome":
        return cls(
            ok=True,
            agent_id=agent_id,
            result=result,
            error=None,
            usage=usage,
            record_persisted=record_persisted,
        )

    @classmethod
    def failure(
        cls,
        agent_id: str,
        error: AgentError,
        usage: AgentUsage | None = None,
        record_persisted: bool = False,
    ) -> "AgentOutcome":
        return cls(
            ok=False,
            agent_id=agent_id,
            result=None,
            error=error,
            usage=usage,
            record_persisted=record_persisted,
        )


class AgentCallRecord(BaseModel):
    """一次 Agent 调用的审计记录，字段为白名单，不含 Prompt 与原始响应。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: str
    model: str
    duration_ms: int = Field(ge=0)
    result: Literal["passed", "failed"]
    error_code: str | None = None
    finish_reason: str | None = None
    token_usage: dict[str, int] | None = None
    dropped: list[str] = Field(default_factory=list)
    counts_toward_failure_rate: bool = True

    @model_validator(mode="after")
    def _check(self) -> "AgentCallRecord":
        if self.result == "failed" and not self.error_code:
            raise ValueError("failed record requires error_code")
        if self.result == "passed" and self.error_code is not None:
            raise ValueError("passed record must not carry error_code")
        return self


class FailureRateStats(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_calls: int = Field(ge=0)
    model_calls: int = Field(ge=0)
    successes: int = Field(ge=0)
    failures: int = Field(ge=0)
    failure_rate: float = Field(ge=0, le=1)
    by_error_code: dict[str, int] = Field(default_factory=dict)
    config_errors: int = Field(ge=0)
    records_complete: bool = True


__all__ = [
    "AGENT_ERROR_MESSAGES",
    "CONFIG_ERROR_CODES",
    "AgentCallRecord",
    "AgentError",
    "AgentManifest",
    "AgentOutcome",
    "AgentRequest",
    "AgentUsage",
    "ErrorCode",
    "FailureRateStats",
    "counts_toward_failure_rate",
]