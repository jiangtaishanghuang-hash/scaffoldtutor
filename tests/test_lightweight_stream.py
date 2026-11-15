"""轻量化 SSE 帧生成与服务接线（FR-LW-31~40）。"""

from __future__ import annotations

from dataclasses import dataclass

from agents.schemas import ExampleOutput
from infra.model_http import ModelUnavailable, ModelResponse
from lightweight.cache import ResultCache
from lightweight.routing import RoutingConfig, Router
from lightweight.runtime import LightweightRuntime
from lightweight.scope import build_scope
from lightweight.stages import StageCatalog, StageSpec
from lightweight.stream import (
    MAX_CHUNK_CHARS,
    LightweightStreamService,
    chunk_texts,
    error_message,
    frames_for,
    schema_hint,
    timeout_frame,
)

STUDENT = build_scope(role="student", class_id="cls-001")


class FakeClient:
    def __init__(self, text: str = '{"summary": "第一条\\n第二条", "status": "ok"}') -> None:
        self.calls = 0
        self._text = text
        self.fail_with: Exception | None = None

    def complete(self, messages, **kwargs):  # noqa: ANN001
        self.calls += 1
        if self.fail_with is not None:
            raise self.fail_with
        return ModelResponse(
            text=self._text, finish_reason="stop", model_id="small", elapsed_ms=42
        )


def _service(client: FakeClient | None = None, cache: ResultCache | None = None):
    catalog = StageCatalog([StageSpec(id="hint", title="提示生成", order=1)])
    config = RoutingConfig.from_mapping(
        {"tiers": {"small": "model-small"}, "routes": [{"stage": "hint", "tier": "small"}]}
    )
    runtime = LightweightRuntime(Router(catalog, config), cache=cache)
    return LightweightStreamService(runtime, client=client or FakeClient())


@dataclass
class _Result:
    result: str
    error_code: str | None
    output: object | None


def test_chunk_texts_prefers_display_fields() -> None:
    assert chunk_texts({"display_text": "甲", "answer": "乙"}) == ["甲"]
    assert chunk_texts({"summary": "只有摘要"}) == ["只有摘要"]


def test_chunk_texts_falls_back_without_raw_json() -> None:
    output = {"a": 1, "b": [2, 3]}
    assert chunk_texts(output) == ["生成完成"]
    assert all("{" not in chunk for chunk in chunk_texts(output))


def test_chunk_texts_splits_lines_and_caps_length() -> None:
    chunks = chunk_texts({"text": "一\n二\n"})
    assert chunks == ["一", "二"]

    long = "x" * (MAX_CHUNK_CHARS * 2 + 5)
    parts = chunk_texts({"text": long})
    assert [len(part) for part in parts] == [MAX_CHUNK_CHARS, MAX_CHUNK_CHARS, 5]


def test_frames_for_success_is_sequential_with_single_done() -> None:
    frames = frames_for(_Result("passed", None, {"text": "a\nb\nc"}))

    assert [frame["type"] for frame in frames] == ["chunk", "chunk", "chunk", "done"]
    assert [frame["seq"] for frame in frames[:3]] == [1, 2, 3]
    assert frames[-1] == {"type": "done"}
    assert all("seq" not in frame for frame in frames[3:])


def test_frames_for_failure_emits_only_error() -> None:
    frames = frames_for(_Result("failed", "MODEL_TIMEOUT", None))

    assert frames == [
        {"type": "error", "code": "MODEL_TIMEOUT", "message": error_message("MODEL_TIMEOUT")}
    ]
    assert all(frame["type"] != "done" for frame in frames)


def test_timeout_frame_uses_stream_timeout_code() -> None:
    assert timeout_frame() == {
        "type": "error",
        "code": "STREAM_TIMEOUT",
        "message": "流式输出超时",
    }


def test_schema_hint_is_bounded_and_lists_fields() -> None:
    hint = schema_hint(ExampleOutput)

    assert "summary" in hint and "status" in hint
    assert "必填" in hint
    # 10 字段上界约 200 token；这里两个字段远低于上界。
    assert len(hint) <= len(ExampleOutput.model_fields) * 80


def test_service_runs_model_and_returns_chunks() -> None:
    client = FakeClient()
    service = _service(client)

    result = service.run(
        stage="hint",
        query="给我一个提示",
        scope=STUDENT,
        agent_id="hint_agent",
        turn_id="t-1",
        schema=ExampleOutput,
    )

    assert result.result == "passed"
    assert client.calls == 1
    assert chunk_texts(result.output) == ["第一条", "第二条"]
    assert result.record.first_byte_ms == 42


def test_service_maps_client_failures() -> None:
    timeout_client = FakeClient()
    timeout_client.fail_with = TimeoutError()

    result = _service(timeout_client).run(
        stage="hint",
        query="q",
        scope=STUDENT,
        agent_id="hint_agent",
        turn_id="t-1",
        schema=ExampleOutput,
    )

    assert (result.result, result.error_code) == ("failed", "MODEL_TIMEOUT")


def test_service_maps_unavailable_client() -> None:
    client = FakeClient()
    client.fail_with = ModelUnavailable("http_500")

    result = _service(client).run(
        stage="hint",
        query="q",
        scope=STUDENT,
        agent_id="hint_agent",
        turn_id="t-1",
        schema=ExampleOutput,
    )

    assert result.error_code == "MODEL_UNAVAILABLE"


def test_service_hits_cache_on_second_identical_request() -> None:
    client = FakeClient()
    service = _service(client, cache=ResultCache())

    first = service.run(
        stage="hint",
        query="同一个问题",
        scope=STUDENT,
        agent_id="hint_agent",
        turn_id="t-1",
        schema=ExampleOutput,
    )
    second = service.run(
        stage="hint",
        query="同一个问题",
        scope=STUDENT,
        agent_id="hint_agent",
        turn_id="t-1",
        schema=ExampleOutput,
    )

    assert first.result == second.result == "passed"
    assert client.calls == 1
    assert second.cache == "hit"
    assert second.record.model_calls == 0


def test_service_rejects_output_with_extra_field() -> None:
    client = FakeClient(text='{"summary": "s", "status": "ok", "extra": 1}')

    result = _service(client).run(
        stage="hint",
        query="q",
        scope=STUDENT,
        agent_id="hint_agent",
        turn_id="t-1",
        schema=ExampleOutput,
    )

    assert result.result == "failed"
    assert result.error_code == "OUTPUT_SCHEMA_INVALID"
