"""E 组性能验收（tasks.md T6-11）：只测 T9 自身开销，不声称实测真实模型首字。"""

from __future__ import annotations

import time

from agents.schemas import ExampleOutput
from infra.model_http import ModelResponse
from lightweight.cache import ResultCache
from lightweight.routing import RoutingConfig, Router
from lightweight.runtime import LightweightRuntime, ModelCall
from lightweight.scope import build_scope
from lightweight.stages import StageCatalog, StageSpec
from lightweight.stream import LightweightStreamService, frames_for

STUDENT = build_scope(role="student", class_id="cls-001")
SAMPLES = 50


def _router() -> Router:
    catalog = StageCatalog([StageSpec(id="hint", title="提示生成", order=1)])
    config = RoutingConfig.from_mapping(
        {"tiers": {"small": "model-small"}, "routes": [{"stage": "hint", "tier": "small"}]}
    )
    return Router(catalog, config)


class _Client:
    def __init__(self, text: str = '{"summary": "第一条\\n第二条", "status": "ok"}') -> None:
        self.calls = 0
        self._text = text

    def complete(self, messages, **kwargs):  # noqa: ANN001
        self.calls += 1
        return ModelResponse(
            text=self._text, finish_reason="stop", model_id="small", elapsed_ms=1
        )


def _call(_decision) -> ModelCall:  # noqa: ANN001
    return ModelCall(
        text='{"summary": "结果", "status": "ok"}',
        error_code=None,
        input_tokens=12,
        output_tokens=8,
        first_byte_ms=1,
    )


def _percentile(samples: list[float], percentile: int) -> float:
    ordered = sorted(samples)
    index = min(len(ordered) - 1, max(0, round(percentile / 100 * (len(ordered) - 1))))
    return ordered[index]


def test_e1_uncached_first_frame_budget():
    runtime = LightweightRuntime(_router())
    samples: list[float] = []
    for _ in range(SAMPLES):
        started = time.perf_counter()
        runtime.execute(
            stage="hint",
            query="求二次函数最小值",
            scope=STUDENT,
            agent_id="lightweight",
            call=_call,
            parse=ExampleOutput.model_validate_json,
            validate=lambda output: None,
        )
        samples.append((time.perf_counter() - started) * 1000)

    assert _percentile(samples, 95) < 1500


def test_e2_cached_first_frame_budget():
    runtime = LightweightRuntime(_router(), cache=ResultCache())
    runtime.execute(
        stage="hint",
        query="求二次函数最小值",
        scope=STUDENT,
        agent_id="lightweight",
        call=lambda decision: ModelCall(
            text='{"summary": "结果", "status": "ok"}',
            error_code=None,
            input_tokens=12,
            output_tokens=8,
            first_byte_ms=1,
        ),
        parse=ExampleOutput.model_validate_json,
        validate=lambda output: None,
    )
    samples: list[float] = []
    for _ in range(SAMPLES):
        started = time.perf_counter()
        result = runtime.execute(
            stage="hint",
            query="求二次函数最小值",
            scope=STUDENT,
            agent_id="lightweight",
            call=_call,
            parse=ExampleOutput.model_validate_json,
            validate=lambda output: None,
        )
        samples.append((time.perf_counter() - started) * 1000)
        assert result.cache == "hit"

    assert _percentile(samples, 95) < 200


def test_e3_pure_function_micro_benchmark():
    router = _router()
    cache = ResultCache()
    cache.put("k" * 64, {"value": 1})
    started = time.perf_counter()
    for _ in range(10000):
        decision = router.resolve("hint")
        key = f"{decision.stage}:{decision.tier}:{decision.model_id}"
        cache.get("k" * 64)
        del key
    average_ms = (time.perf_counter() - started) * 1000 / 10000

    assert average_ms < 20


def test_e4_end_to_end_stream_stays_under_budget():
    runtime = LightweightRuntime(_router(), cache=ResultCache())
    service = LightweightStreamService(runtime, client=_Client())
    started = time.perf_counter()
    result = service.run(
        stage="hint",
        query="求二次函数最小值",
        scope=STUDENT,
        agent_id="lightweight",
        turn_id="turn-e4",
        schema=ExampleOutput,
    )
    frames = frames_for(result, chunk_max_chars=8)
    elapsed = time.perf_counter() - started

    assert [frame["type"] for frame in frames][-1] == "done"
    assert elapsed < 15
