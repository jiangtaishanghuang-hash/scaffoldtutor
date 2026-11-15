"""计划生成用的模型客户端（对外接口保持不变）。

6.2 之后这里只剩两层薄壳：

- `PlanModelClient` 协议（计划生成只依赖「一次请求 → 一段文本」）；
- `OpenAICompatHttpClient` 直接指向 `infra/model_http.py` 的唯一传输实现，
  与 `agents/model_transport.py` 共用同一套 HTTP 代码。

错误语义仍由调用方映射：
- 超时 → `TimeoutError`
- 其余不可用 → `ModelUnavailable`
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from infra.model_http import (
    ChatMessage,
    ModelResponse,
    ModelUnavailable,
    OpenAICompatHttpClient,
)

PLAN_MODEL_MAX_TOKENS = 2048


class PlanModelClient(Protocol):
    def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        timeout_s: float,
    ) -> ModelResponse: ...


__all__ = [
    "PLAN_MODEL_MAX_TOKENS",
    "ChatMessage",
    "ModelResponse",
    "ModelUnavailable",
    "OpenAICompatHttpClient",
    "PlanModelClient",
]
