"""6.2 决策 A：模型 HTTP 传输只留一套，agents 与 plan 共用。

这些用例钉住三件事：
- 计划生成与 Agent 拿到的是同一个传输实现（不是两套客户端）；
- 传输层只做「一次请求 → 一段文本」，错误按各自契约映射；
- langchain 不可用时 `run_agent` 的默认工厂回退到该传输。
"""

from __future__ import annotations

import pytest

from agents.contracts import AgentManifest, ErrorCode, ModelReply
from agents.model_transport import AgentModelTransport
from agents.unit import AgentFailure, _default_model_factory
from core.config import AgentModelConfig
from infra.model_http import (
    DEFAULT_MODEL_MAX_TOKENS,
    ChatMessage,
    ModelResponse,
    ModelUnavailable,
    OpenAICompatHttpClient,
)

CONFIG = AgentModelConfig(api_key="k", base_url="http://model.local", model_name="gpt-x")


class RecordingClient:
    def __init__(self, *, raises: Exception | None = None, text: str = "hello") -> None:
        self.calls: list[dict[str, object]] = []
        self._raises = raises
        self._text = text

    def complete(self, messages, **kwargs) -> ModelResponse:
        self.calls.append({"messages": list(messages), **kwargs})
        if self._raises is not None:
            raise self._raises
        return ModelResponse(
            text=self._text, finish_reason="stop", model_id="gpt-x", elapsed_ms=1
        )


def test_transport_forwards_manifest_parameters() -> None:
    client = RecordingClient()
    transport = AgentModelTransport(CONFIG, client=client)

    reply = transport.invoke(
        [{"role": "user", "content": "hi"}],
        model="gpt-x",
        temperature=0.2,
        max_tokens=800,
        timeout_s=6,
    )

    assert reply == ModelReply(text="hello", finish_reason="stop", token_usage=None)
    call = client.calls[0]
    assert call["model_id"] == "gpt-x"
    assert call["temperature"] == 0.2
    assert call["max_tokens"] == 800
    assert call["timeout_s"] == 6
    assert call["messages"] == [ChatMessage(role="user", content="hi")]


def test_transport_maps_timeout_to_model_timeout() -> None:
    transport = AgentModelTransport(CONFIG, client=RecordingClient(raises=TimeoutError()))

    with pytest.raises(AgentFailure) as excinfo:
        transport.invoke([], model="m", temperature=0, max_tokens=1, timeout_s=1)

    assert excinfo.value.code is ErrorCode.MODEL_TIMEOUT
    assert excinfo.value.location == "http_timeout"


def test_transport_maps_unavailable_reason() -> None:
    transport = AgentModelTransport(
        CONFIG, client=RecordingClient(raises=ModelUnavailable("http_500"))
    )

    with pytest.raises(AgentFailure) as excinfo:
        transport.invoke([], model="m", temperature=0, max_tokens=1, timeout_s=1)

    assert excinfo.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert excinfo.value.location == "http_500"


def test_transport_requires_credentials(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_MODEL_API_KEY", raising=False)
    monkeypatch.delenv("AGENT_MODEL_BASE_URL", raising=False)
    monkeypatch.delenv("AGENT_MODEL_NAME", raising=False)
    transport = AgentModelTransport()

    with pytest.raises(AgentFailure) as excinfo:
        transport.invoke([], model="m", temperature=0, max_tokens=1, timeout_s=1)

    assert excinfo.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert excinfo.value.location == "credentials"


def test_plan_and_agents_share_one_http_client() -> None:
    from plan import model_client

    assert model_client.OpenAICompatHttpClient is OpenAICompatHttpClient
    assert model_client.PLAN_MODEL_MAX_TOKENS == DEFAULT_MODEL_MAX_TOKENS


def test_default_agent_model_factory_falls_back_to_shared_transport(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_MODEL_API_KEY", "k")
    monkeypatch.setenv("AGENT_MODEL_BASE_URL", "http://model.local")
    monkeypatch.setenv("AGENT_MODEL_NAME", "gpt-x")
    manifest = AgentManifest(
        agent_id="a1",
        model="gpt-x",
        temperature=0.2,
        timeout_s=6,
        budget_tokens=800,
        output_schema="ExampleOutput",
        prompt="prompt",
    )

    model = _default_model_factory(manifest)

    assert isinstance(model, AgentModelTransport)
