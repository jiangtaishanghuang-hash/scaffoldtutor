"""T9 运行编排：路由 + 缓存 + 单次调用 + 记录。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lightweight.cache import ResultCache
from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.negative_cache import DEFAULT_ALLOWLIST, NegativeCache, NegativeCacheConfig
from lightweight.records import JsonlRecorder
from lightweight.routing import RoutingConfig, Router
from lightweight.runtime import LightweightRuntime, ModelCall
from lightweight.scope import build_scope
from lightweight.stages import StageCatalog, StageSpec

STUDENT = build_scope(role="student", class_id="cls-001")
OTHER = build_scope(role="student", class_id="cls-002")
QUERY = "帮我看看这道二次函数题"


class StubModel:
    def __init__(self, replies: list[ModelCall] | None = None) -> None:
        self.calls = 0
        self._replies = replies or []

    def __call__(self, decision) -> ModelCall:  # noqa: ANN001
        self.calls += 1
        if self._replies:
            return self._replies.pop(0)
        return ModelCall(
            text=json.dumps({"answer": f"ok-{self.calls}"}),
            input_tokens=10,
            output_tokens=5,
            first_byte_ms=120,
        )


def _router() -> Router:
    catalog = StageCatalog(
        [
            StageSpec(id="plan", title="计划生成", order=1),
            StageSpec(id="hint", title="提示生成", order=2),
        ]
    )
    config = RoutingConfig.from_mapping(
        {
            "tiers": {"small": "model-small", "large": "model-large"},
            "routes": [
                {"stage": "plan", "tier": "large"},
                {"stage": "hint", "tier": "small"},
            ],
        }
    )
    return Router(catalog, config)


def _runtime(
    *,
    cache: ResultCache | None = None,
    records_path: Path | None = None,
) -> tuple[LightweightRuntime, JsonlRecorder | None]:
    recorder = JsonlRecorder(records_path) if records_path is not None else None
    return (
        LightweightRuntime(_router(), cache=cache, recorder=recorder),
        recorder,
    )


def _parse(text: str) -> object:
    return json.loads(text)


def _validate(value: object) -> object:
    if not isinstance(value, dict) or "answer" not in value:
        raise ValueError("bad schema")
    return value


def _execute(
    runtime: LightweightRuntime,
    model: StubModel,
    *,
    stage: object = "plan",
    scope=STUDENT,  # noqa: ANN001
    query: str = QUERY,
    validate=_validate,  # noqa: ANN001
):
    return runtime.execute(
        stage=stage,
        query=query,
        scope=scope,
        agent_id="plan_generator",
        call=model,
        parse=_parse,
        validate=validate,
        turn_id="t-1",
    )


def test_first_call_is_miss_and_calls_model_once(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(), records_path=tmp_path / "lw.jsonl")
    model = StubModel()

    result = _execute(runtime, model)

    assert model.calls == 1
    assert result.cache == "miss"
    assert result.result == "passed"
    assert result.output == {"answer": "ok-1"}
    assert result.record.model_calls == 1
    assert result.record.tier == "large"
    assert result.record.model_id == "model-large"
    assert result.record.input_tokens == 10
    assert result.record.first_byte_ms == 120
    assert len(result.record.stage_source_digest) == 64


def test_second_call_hits_cache_with_zero_model_calls(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(), records_path=tmp_path / "lw.jsonl")
    model = StubModel()

    _execute(runtime, model)
    again = _execute(runtime, model)

    assert model.calls == 1
    assert again.cache == "hit"
    assert again.output == {"answer": "ok-1"}
    assert again.record.model_calls == 0
    assert again.record.input_tokens is None
    assert again.record.output_tokens is None


def test_different_stage_or_scope_does_not_hit(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(), records_path=tmp_path / "lw.jsonl")
    model = StubModel()

    _execute(runtime, model)
    assert _execute(runtime, model, stage="hint").cache == "miss"
    assert _execute(runtime, model, scope=OTHER).cache == "miss"
    assert model.calls == 3


def test_query_normalization_shares_cache_entry(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(), records_path=tmp_path / "lw.jsonl")
    model = StubModel()

    _execute(runtime, model)
    spaced = _execute(runtime, model, query=f"  {QUERY.upper()} ")

    assert spaced.cache == "hit"
    assert model.calls == 1


def test_model_failure_is_not_cached(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(), records_path=tmp_path / "lw.jsonl")
    model = StubModel([ModelCall(error_code="MODEL_TIMEOUT"), ModelCall(error_code="MODEL_TIMEOUT")])

    first = _execute(runtime, model)
    second = _execute(runtime, model)

    assert (first.result, first.error_code) == ("failed", "MODEL_TIMEOUT")
    assert second.cache == "miss"
    assert model.calls == 2
    assert second.record.error_code == "MODEL_TIMEOUT"


def test_schema_failure_reports_controlled_error(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(), records_path=tmp_path / "lw.jsonl")
    model = StubModel([ModelCall(text=json.dumps({"nope": 1}))])

    result = _execute(runtime, model)

    assert result.result == "failed"
    assert result.error_code == "OUTPUT_SCHEMA_INVALID"
    assert result.record.error_code == "OUTPUT_SCHEMA_INVALID"


def test_tampered_entry_is_treated_as_miss(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(), records_path=tmp_path / "lw.jsonl")
    model = StubModel()

    _execute(runtime, model)
    # 直接往缓存里塞一个违反目标 schema 的条目，模拟被篡改。
    cache = runtime._cache  # noqa: SLF001
    assert cache is not None
    key = next(iter(cache._entries))  # noqa: SLF001
    cache._entries[key] = (cache._entries[key][0], {"value": "not-a-dict"})  # noqa: SLF001

    retried = _execute(runtime, model)

    assert retried.cache == "miss"
    assert model.calls == 2


def test_disabled_cache_never_short_circuits(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(enabled=False))
    model = StubModel()

    first = _execute(runtime, model)
    second = _execute(runtime, model)

    assert (first.cache, second.cache) == ("disabled", "disabled")
    assert model.calls == 2


def test_no_cache_object_reports_disabled() -> None:
    runtime, _ = _runtime(cache=None)
    model = StubModel()

    result = _execute(runtime, model)

    assert result.cache == "disabled"
    assert result.record.model_calls == 1


def test_zero_ttl_reports_skipped() -> None:
    runtime, _ = _runtime(cache=ResultCache(ttl_seconds=0))
    model = StubModel()

    first = _execute(runtime, model)
    second = _execute(runtime, model)

    assert (first.cache, second.cache) == ("skipped", "skipped")
    assert model.calls == 2


def test_invalid_stage_rejects_before_any_model_call() -> None:
    runtime, _ = _runtime(cache=ResultCache())
    model = StubModel()

    with pytest.raises(LightweightError) as excinfo:
        _execute(runtime, model, stage="unknown")

    assert excinfo.value.code is LightweightErrorCode.ROUTE_STAGE_INVALID
    assert model.calls == 0


def test_missing_route_rejects_before_any_model_call() -> None:
    catalog = StageCatalog([StageSpec(id="plan", title="计划生成", order=1)])
    config = RoutingConfig.from_mapping(
        {"tiers": {"large": "model-large"}, "routes": []}
    )
    runtime = LightweightRuntime(Router(catalog, config))
    model = StubModel()

    with pytest.raises(LightweightError) as excinfo:
        _execute(runtime, model, stage="plan")

    assert excinfo.value.code is LightweightErrorCode.ROUTE_CONFIG_INVALID
    assert model.calls == 0


def test_record_is_appended_without_query_text(tmp_path: Path) -> None:
    path = tmp_path / "lw.jsonl"
    runtime, _ = _runtime(cache=ResultCache(), records_path=path)
    model = StubModel()

    _execute(runtime, model)

    line = path.read_text(encoding="utf-8").strip()
    body = json.loads(line)
    assert body["stage"] == "plan"
    assert body["cache"] == "miss"
    assert body["model_calls"] == 1
    assert len(body["stage_source_digest"]) == 64
    assert QUERY not in line
    assert "answer" not in line


def test_scope_digest_is_used_as_isolation_dimension(tmp_path: Path) -> None:
    runtime, _ = _runtime(cache=ResultCache(), records_path=tmp_path / "lw.jsonl")
    model = StubModel()

    _execute(runtime, model, scope=STUDENT)
    hit_same = _execute(runtime, model, scope=STUDENT)
    miss_other = _execute(runtime, model, scope=OTHER)

    assert hit_same.cache == "hit"
    assert miss_other.cache == "miss"
    assert model.calls == 2


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _negative_runtime(
    *,
    allowlist: frozenset[str] | None = None,
    clock: _Clock | None = None,
) -> tuple[LightweightRuntime, NegativeCache]:
    config = NegativeCacheConfig(
        enabled=True,
        error_allowlist=allowlist or DEFAULT_ALLOWLIST,
    )
    cache = NegativeCache(config, clock=clock or _Clock())
    return LightweightRuntime(_router(), cache=ResultCache(), negative_cache=cache), cache


def test_negative_hit_skips_model_with_same_error_code() -> None:
    runtime, negative = _negative_runtime()
    model = StubModel([ModelCall(error_code="MODEL_TIMEOUT"), ModelCall(error_code="MODEL_TIMEOUT")])

    first = _execute(runtime, model)
    second = _execute(runtime, model)

    assert first.result == "failed" and first.record.negative_cache == "write"
    assert second.cache == "negative_hit"
    assert second.result == "failed"
    assert second.error_code == "MODEL_TIMEOUT"
    assert second.record.error_code == "MODEL_TIMEOUT"
    assert second.record.model_calls == 0
    assert second.record.negative_cache == "hit"
    assert model.calls == 1
    assert negative.stats()["neg_hits"] == 1


def test_negative_cache_is_isolated_by_scope() -> None:
    runtime, _ = _negative_runtime()
    model = StubModel([ModelCall(error_code="MODEL_TIMEOUT")] * 3)

    _execute(runtime, model, scope=STUDENT)
    other = _execute(runtime, model, scope=OTHER)

    assert other.cache == "miss"
    assert model.calls == 2


def test_disabled_negative_cache_keeps_calling_model() -> None:
    runtime = LightweightRuntime(_router(), cache=ResultCache())
    model = StubModel([ModelCall(error_code="MODEL_TIMEOUT")] * 2)

    first = _execute(runtime, model)
    second = _execute(runtime, model)

    assert (first.record.negative_cache, second.record.negative_cache) == ("off", "off")
    assert model.calls == 2


def test_forbidden_error_code_is_not_written() -> None:
    runtime, negative = _negative_runtime(allowlist=frozenset({"MODEL_TIMEOUT"}))
    model = StubModel([ModelCall(error_code="STREAM_TIMEOUT")] * 2)

    first = _execute(runtime, model)
    second = _execute(runtime, model)

    assert first.record.negative_cache == "skipped"
    assert second.cache == "miss"
    assert model.calls == 2
    assert negative.stats()["neg_writes"] == 0


def test_negative_entry_expires_to_miss() -> None:
    clock = _Clock()
    runtime, _ = _negative_runtime(clock=clock)
    model = StubModel([ModelCall(error_code="MODEL_TIMEOUT")] * 2)

    _execute(runtime, model)
    clock.now += 31
    after_expiry = _execute(runtime, model)

    assert after_expiry.cache == "miss"
    assert model.calls == 2
