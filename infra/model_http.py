"""模型 HTTP 传输：全系统唯一的「一次对话 → 一段文本」出口。

6.2 决策 A 的落点：`agents` 与 `plan` 不再各写一套 HTTP 客户端，二者都通过
这里拿到原始文本，各自保留自己的错误分类与解析逻辑：

- `agents/model_transport.AgentModelTransport` 把它适配成 `ModelProto`，
  失败映射为 `AgentFailure(MODEL_TIMEOUT | MODEL_UNAVAILABLE)`；
- `plan/model_client.OpenAICompatHttpClient` 直接就是它的别名（薄适配器），
  失败映射为 `TimeoutError | ModelUnavailable`，T6 的
  `PLAN_OUTPUT_UNSTRUCTURED` / `PLAN_CONTRACT_VIOLATED` 分类完全不变。

本模块只做传输：不解析业务结构、不重试、不拼提示词。
"""

from __future__ import annotations

import json
import os
import socket
import time
from collections.abc import Sequence
from dataclasses import dataclass
from urllib import error as urllib_error
from urllib import request as urllib_request

DEFAULT_MODEL_MAX_TOKENS = 2048


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: str
    content: str


@dataclass(frozen=True, slots=True)
class ModelResponse:
    text: str
    finish_reason: str | None
    model_id: str
    elapsed_ms: int


class ModelUnavailable(Exception):
    """配置缺失、HTTP 错误或响应畸形：调用方应视为「模型不可用」。"""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class OpenAICompatHttpClient:
    """OpenAI 兼容 `/chat/completions` 的最小客户端。"""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model_id: str | None = None,
        max_tokens: int = DEFAULT_MODEL_MAX_TOKENS,
        temperature: float = 0.0,
    ) -> None:
        self._base_url = base_url
        self._api_key = api_key
        self._model_id = model_id
        self._max_tokens = max_tokens
        self._temperature = temperature

    @property
    def configured(self) -> bool:
        """只检查配置是否存在，不发网络请求。"""
        base_url = (
            self._base_url or os.environ.get("PLAN_MODEL_BASE_URL", "")
        ).strip()
        api_key = (self._api_key or os.environ.get("PLAN_MODEL_API_KEY", "")).strip()
        return bool(base_url and api_key)

    def complete(
        self,
        messages: Sequence[ChatMessage | dict[str, str]],
        *,
        timeout_s: float,
        model_id: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ModelResponse:
        base_url = (self._base_url or os.environ.get("PLAN_MODEL_BASE_URL", "")).rstrip("/")
        api_key = self._api_key or os.environ.get("PLAN_MODEL_API_KEY", "")
        model_id = model_id or self._model_id or os.environ.get("PLAN_MODEL_ID", "unset")

        if not base_url or not api_key:
            raise ModelUnavailable("config_missing")

        body = {
            "model": model_id,
            "messages": [_as_dict(message) for message in messages],
            "temperature": self._temperature if temperature is None else temperature,
            "stream": False,
            "max_tokens": self._max_tokens if max_tokens is None else max_tokens,
        }
        payload = json.dumps(body).encode("utf-8")
        request = urllib_request.Request(
            f"{base_url}/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )

        started = time.monotonic()
        try:
            with urllib_request.urlopen(request, timeout=timeout_s) as response:
                raw = response.read().decode("utf-8")
        except (TimeoutError, socket.timeout) as exc:
            raise TimeoutError("model call timed out") from exc
        except urllib_error.HTTPError as exc:
            raise ModelUnavailable(f"http_{exc.code}") from exc
        except (urllib_error.URLError, OSError) as exc:
            raise ModelUnavailable("connection_failed") from exc

        elapsed_ms = int((time.monotonic() - started) * 1000)
        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            text = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelUnavailable("malformed_response") from exc

        if not isinstance(text, str):
            raise ModelUnavailable("malformed_response")

        return ModelResponse(
            text=text,
            finish_reason=finish_reason,
            model_id=str(data.get("model") or model_id),
            elapsed_ms=elapsed_ms,
        )


def _as_dict(message: ChatMessage | dict[str, str]) -> dict[str, str]:
    if isinstance(message, ChatMessage):
        return {"role": message.role, "content": message.content}
    return {"role": str(message["role"]), "content": str(message["content"])}


__all__ = [
    "ChatMessage",
    "DEFAULT_MODEL_MAX_TOKENS",
    "ModelResponse",
    "ModelUnavailable",
    "OpenAICompatHttpClient",
]
