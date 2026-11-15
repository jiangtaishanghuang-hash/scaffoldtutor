"""把 `infra/model_http.py` 的唯一传输适配成 `ModelProto`（6.2 决策 A）。

`run_agent` 的三件套仍是 Prompt / Model / OutputParser，只是「Model」这一件
在 langchain 不可用时回退到这里：它只发一次请求、只返回原始文本，解析与强
校验仍由 `run_agent` 负责，因此 T6 的错误分类不受影响。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from agents.contracts import ErrorCode, ModelReply
from core.config import AgentModelConfig, ConfigError, load_agent_model_config
from infra.model_http import (
    ChatMessage,
    ModelUnavailable,
    OpenAICompatHttpClient,
)


class AgentModelTransport:
    """`ModelProto` 实现：一次请求 → 一段原始文本。"""

    def __init__(
        self,
        config: AgentModelConfig | None = None,
        *,
        client: Any | None = None,
    ) -> None:
        self._config = config
        self._client = client

    def _ensure_config(self) -> AgentModelConfig:
        if self._config is not None:
            return self._config
        try:
            self._config = load_agent_model_config()
        except ConfigError:
            from agents.unit import AgentFailure

            raise AgentFailure(ErrorCode.MODEL_UNAVAILABLE, "credentials") from None
        return self._config

    def invoke(
        self,
        messages: Sequence[ChatMessage | dict[str, str]],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        timeout_s: float,
    ) -> ModelReply:
        from agents.unit import AgentFailure

        config = self._ensure_config()
        client = self._client or OpenAICompatHttpClient(
            base_url=config.base_url,
            api_key=config.api_key,
        )
        try:
            response = client.complete(
                [ChatMessage(**item) if isinstance(item, dict) else item for item in messages],
                timeout_s=timeout_s,
                model_id=model or config.model_name,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except TimeoutError:
            raise AgentFailure(ErrorCode.MODEL_TIMEOUT, "http_timeout") from None
        except ModelUnavailable as exc:
            raise AgentFailure(ErrorCode.MODEL_UNAVAILABLE, exc.reason) from None

        return ModelReply(
            text=response.text,
            finish_reason=response.finish_reason,
            token_usage=None,
        )


__all__ = ["AgentModelTransport"]
