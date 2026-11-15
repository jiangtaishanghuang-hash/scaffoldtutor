"""轻量化流式输出（FR-LW-31~40）：帧生成与运行编排适配。

只做三件事：把一次 `LightweightRuntime.execute` 的结果转成 SSE 帧；把结构化
结果里的展示文本切成分片（不直出原始 JSON）；把模型 HTTP 客户端包装成
`ModelCall`。断点续传按 FR-LW-40 明确不做。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel

from infra.model_http import ChatMessage, ModelResponse, ModelUnavailable
from lightweight.runtime import LightweightRuntime, ModelCall, RuntimeResult
from lightweight.scope import Scope

STREAM_TIMEOUT_SECONDS = 15.0
MAX_CHUNK_CHARS = 200
DISPLAY_FIELDS = ("display_text", "answer", "text", "message", "summary")

_ERROR_MESSAGES = {
    "MODEL_TIMEOUT": "模型调用超时",
    "MODEL_UNAVAILABLE": "模型暂不可用",
    "OUTPUT_SCHEMA_INVALID": "输出结构不合法",
    "OUTPUT_UNSTRUCTURED": "输出无法解析",
    "AGENT_EXECUTION_FAILED": "生成失败",
    "STREAM_TIMEOUT": "流式输出超时",
    "CACHE_KEY_INVALID": "缓存键非法",
    "INTERNAL_ERROR": "生成失败",
}


def error_message(code: str) -> str:
    return _ERROR_MESSAGES.get(code, "生成失败")


def chunk_texts(output: object, *, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """从结构化结果里取展示文本并切片；取不到时给固定提示，绝不直出 JSON。"""
    text: str | None = None
    if isinstance(output, BaseModel):
        output = output.model_dump()
    if isinstance(output, dict):
        for field in DISPLAY_FIELDS:
            value = output.get(field)
            if isinstance(value, str) and value.strip():
                text = value
                break
    elif isinstance(output, str):
        text = output
    if text is None:
        return ["生成完成"]
    chunks = [part.strip() for part in text.splitlines() if part.strip()]
    if not chunks:
        chunks = [text.strip()]
    result: list[str] = []
    limit = max(1, max_chars)
    for chunk in chunks:
        while len(chunk) > limit:
            result.append(chunk[:limit])
            chunk = chunk[limit:]
        result.append(chunk)
    return result or ["生成完成"]


def frames_for(
    result: RuntimeResult, *, chunk_max_chars: int = MAX_CHUNK_CHARS
) -> list[dict[str, object]]:
    """成功：`chunk` 1..N + 唯一 `done`；失败：唯一 `error`，不发 `done`。

    返回帧字典而不是字节：编码属于 api 层（`api/sse_codec.py`），domain 不得反依赖。
    """
    if result.result != "passed":
        code = result.error_code or "INTERNAL_ERROR"
        return [{"type": "error", "code": code, "message": error_message(code)}]
    frames: list[dict[str, object]] = [
        {"type": "chunk", "seq": seq, "text": text}
        for seq, text in enumerate(
            chunk_texts(result.output, max_chars=chunk_max_chars), start=1
        )
    ]
    frames.append({"type": "done"})
    return frames


def timeout_frame() -> dict[str, object]:
    return {"type": "error", "code": "STREAM_TIMEOUT", "message": error_message("STREAM_TIMEOUT")}


def schema_hint(model: type[BaseModel]) -> str:
    """把 schema 压成一行字段声明，token 量与字段数线性相关（FR-LW-22/25）。"""
    fields = []
    for name, field in model.model_fields.items():
        annotation = getattr(field.annotation, "__name__", str(field.annotation))
        required = "必填" if field.is_required() else "可选"
        fields.append(f"{name}:{annotation}({required})")
    return "只输出 JSON 对象，字段：" + "，".join(fields)


class ModelClient(Protocol):
    """模型传输缝：只要求 `complete`，具体实现由 api 层注入（X1：不直连 SDK）。"""

    def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        timeout_s: float,
        model_id: str | None = None,
    ) -> ModelResponse: ...


class LightweightStreamService:
    """把运行时接到 HTTP 客户端上；模型调用与校验都留在这个缝里。"""

    def __init__(
        self,
        runtime: LightweightRuntime,
        client: ModelClient,
        *,
        timeout_seconds: float = STREAM_TIMEOUT_SECONDS,
        chunk_max_chars: int = MAX_CHUNK_CHARS,
    ) -> None:
        self._runtime = runtime
        self._client = client
        self._timeout_seconds = timeout_seconds
        self._chunk_max_chars = chunk_max_chars

    @property
    def timeout_seconds(self) -> float:
        return self._timeout_seconds

    @property
    def chunk_max_chars(self) -> int:
        return self._chunk_max_chars

    def model_call(self, decision, hint: str, query: str) -> ModelCall:  # noqa: ANN001
        messages: Sequence[ChatMessage] = (
            ChatMessage(role="system", content=hint),
            ChatMessage(role="user", content=query),
        )
        try:
            response = self._client.complete(
                messages,
                timeout_s=self._timeout_seconds,
                model_id=decision.model_id,
            )
        except TimeoutError:
            return ModelCall(error_code="MODEL_TIMEOUT")
        except ModelUnavailable:
            return ModelCall(error_code="MODEL_UNAVAILABLE")
        return ModelCall(text=response.text, first_byte_ms=response.elapsed_ms)

    def run(
        self,
        *,
        stage: str,
        query: str,
        scope: Scope,
        agent_id: str,
        turn_id: str,
        schema: type[BaseModel],
    ) -> RuntimeResult:
        hint = schema_hint(schema)

        def validate(value: object) -> object:
            return schema.model_validate(value).model_dump()

        return self._runtime.execute(
            stage=stage,
            query=query,
            scope=scope,
            agent_id=agent_id,
            call=lambda decision: self.model_call(decision, hint, query),
            parse=json.loads,
            validate=validate,
            turn_id=turn_id,
        )


__all__ = [
    "DISPLAY_FIELDS",
    "LightweightStreamService",
    "MAX_CHUNK_CHARS",
    "STREAM_TIMEOUT_SECONDS",
    "chunk_texts",
    "error_message",
    "frames_for",
    "schema_hint",
    "timeout_frame",
]
