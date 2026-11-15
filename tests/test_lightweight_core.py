"""轻量化核心用例：键构成、隔离、TTL/容量、记录与复算。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lightweight.cache import ResultCache, make_key, normalize_query
from lightweight.errors import LightweightError, LightweightErrorCode
from lightweight.records import (
    AggregateStats,
    JsonlRecorder,
    LightweightRecord,
    aggregate,
)
from lightweight.scope import build_scope, scope_digest

STAGE = "plan_generation"
QUERY = "牛顿第二定律"
MODEL = "small-model"
PROMPT_VERSION = "p1"


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _scope(role: str = "student", class_id: str = "cls-c1"):
    return build_scope(role=role, class_id=class_id)


def _key(**overrides: object) -> str:
    params: dict[str, object] = {
        "stage": STAGE,
        "query": QUERY,
        "scope_digest": scope_digest(_scope()),
        "model": MODEL,
        "prompt_version": PROMPT_VERSION,
    }
    params.update(overrides)
    return make_key(**params)  # type: ignore[arg-type]


# --- 键与规范化 -------------------------------------------------------------


def test_normalize_query_collapses_and_casefolds() -> None:
    assert normalize_query("  A   b ") == "a b"
    assert normalize_query("A  b") == normalize_query(" a B ")


def test_same_inputs_same_key() -> None:
    assert _key() == _key()


def test_different_stage_means_different_key() -> None:
    assert _key() != _key(stage="hint_generation")


def test_different_scope_means_different_key() -> None:
    other = scope_digest(build_scope(role="student", class_id="cls-c2"))
    assert _key() != _key(scope_digest=other)


def test_different_model_or_prompt_version_means_different_key() -> None:
    assert _key() != _key(model="big-model")
    assert _key() != _key(prompt_version="p2")


def test_query_is_not_present_in_key() -> None:
    key = _key()
    assert QUERY not in key
    assert len(key) == 64


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("stage", ""),
        ("model", "   "),
        ("prompt_version", ""),
    ],
)
def test_blank_dimensions_reject_key(field: str, value: str) -> None:
    with pytest.raises(LightweightError) as excinfo:
        _key(**{field: value})
    assert excinfo.value.code is LightweightErrorCode.CACHE_KEY_INVALID


# --- 隔离维度 ---------------------------------------------------------------


def test_scope_requires_known_role() -> None:
    with pytest.raises(LightweightError) as excinfo:
        build_scope(role="admin", class_id="cls-c1")
    assert excinfo.value.code is LightweightErrorCode.CACHE_KEY_INVALID


def test_scope_requires_class_id() -> None:
    with pytest.raises(LightweightError) as excinfo:
        build_scope(role="student", class_id="  ")
    assert excinfo.value.code is LightweightErrorCode.CACHE_KEY_INVALID


def test_scope_digest_is_stable_and_class_sensitive() -> None:
    first = scope_digest(_scope())
    second = scope_digest(_scope())
    other = scope_digest(_scope(class_id="cls-c2"))
    assert first == second
    assert first != other


# --- 缓存 -------------------------------------------------------------------


def test_hit_returns_payload_and_counts() -> None:
    clock = FakeClock()
    cache = ResultCache(clock=clock)
    key = _key()

    assert cache.get(key) is None
    assert cache.put(key, {"plan_id": "pl-1"}) is True
    assert cache.get(key) == {"plan_id": "pl-1"}

    stats = cache.stats()
    assert (stats.hits, stats.misses) == (1, 1)
    assert stats.hit_rate == pytest.approx(0.5)


def test_expired_entry_is_not_returned() -> None:
    clock = FakeClock()
    cache = ResultCache(ttl_seconds=10.0, clock=clock)
    key = _key()
    cache.put(key, {"plan_id": "pl-1"})

    clock.advance(11.0)

    assert cache.get(key) is None
    assert cache.stats().expired == 1


def test_zero_ttl_disables_cache() -> None:
    clock = FakeClock()
    cache = ResultCache(ttl_seconds=0.0, clock=clock)
    key = _key()
    assert cache.put(key, {"plan_id": "pl-1"}) is False
    assert cache.get(key) is None


def test_disabled_cache_is_bypassed() -> None:
    cache = ResultCache(enabled=False)
    key = _key()
    assert cache.put(key, {"plan_id": "pl-1"}) is False
    assert cache.get(key) is None
    assert cache.stats().hits == 0


def test_capacity_evicts_oldest_first() -> None:
    cache = ResultCache(max_entries=1)
    first = _key()
    second = _key(stage="hint_generation")

    cache.put(first, {"v": 1})
    cache.put(second, {"v": 2})

    assert cache.get(first) is None
    assert cache.get(second) == {"v": 2}
    assert cache.stats().evicted == 1


def test_empty_payload_is_rejected() -> None:
    cache = ResultCache()
    with pytest.raises(LightweightError) as excinfo:
        cache.put(_key(), {})
    assert excinfo.value.code is LightweightErrorCode.CACHE_ENTRY_INVALID


def test_payload_is_copied_not_aliased() -> None:
    cache = ResultCache()
    key = _key()
    payload = {"v": 1}
    cache.put(key, payload)
    payload["v"] = 2
    assert cache.get(key) == {"v": 1}


# --- 记录 -------------------------------------------------------------------


def _record(**overrides: object) -> LightweightRecord:
    params: dict[str, object] = {
        "request_id": "req-1",
        "turn_id": "t-1",
        "stage": STAGE,
        "agent_id": "plan_generator",
        "tier": "small",
        "model_id": MODEL,
        "cache": "miss",
        "result": "passed",
    }
    params.update(overrides)
    cache = params["cache"]
    params.setdefault("model_calls", 0 if cache in {"hit", "negative_hit"} else 1)
    return LightweightRecord(**params)  # type: ignore[arg-type]


def test_record_rejects_unknown_cache_state() -> None:
    with pytest.raises(ValueError):
        _record(cache="stale")


def test_failed_record_requires_error_code() -> None:
    with pytest.raises(ValueError):
        _record(result="failed")


def test_record_round_trip_without_sensitive_fields(tmp_path: Path) -> None:
    path = tmp_path / "lw.jsonl"
    recorder = JsonlRecorder(path)
    assert recorder.record(_record(cache="hit", input_tokens=10, output_tokens=5))

    line = path.read_text(encoding="utf-8").strip()
    body = json.loads(line)

    assert body["cache"] == "hit"
    assert body["schema_version"] == 1
    # 字段白名单：不允许出现 Prompt / messages / 原始响应 / 密钥这类键，
    # 也不允许明文 query 落盘；"prompt_fallback" 是模式取值，不算敏感字段。
    for forbidden in ("prompt", "messages", "raw_response", "api_key"):
        assert forbidden not in body
    assert QUERY not in line


def test_aggregate_recomputes_hit_rate() -> None:
    records = [
        _record(cache="hit"),
        _record(cache="hit"),
        _record(cache="miss"),
        _record(cache="miss"),
        _record(cache="disabled"),
    ]

    stats = aggregate(records)

    assert isinstance(stats, AggregateStats)
    assert stats.requests == 5
    assert (stats.cache_hits, stats.cache_misses) == (2, 2)
    assert stats.hit_rate == pytest.approx(0.5)
    # 命中不产生模型调用
    assert stats.model_calls == 3


def test_aggregate_empty_is_zero() -> None:
    stats = aggregate([])
    assert stats.requests == 0
    assert stats.hit_rate == 0.0


# --- 前后对比表 -------------------------------------------------------------


def _batch(cache: str, tokens: int, first_byte: int, result: str = "passed"):
    return _record(
        cache=cache,
        input_tokens=tokens,
        output_tokens=tokens // 2,
        first_byte_ms=first_byte,
        duration_ms=first_byte * 2,
        result=result,
        error_code=None if result == "passed" else "STREAM_TIMEOUT",
    )


def test_comparison_computes_delta_and_rates() -> None:
    from lightweight.report import build_comparison

    baseline = [_batch("miss", 100, 1200), _batch("miss", 100, 1400)]
    after = [_batch("hit", 50, 80), _batch("miss", 50, 100)]

    table = build_comparison(
        baseline,
        after,
        baseline_note="同批 12 条回放用例（改动前）",
        environment="stub",
    )

    assert table.baseline_samples == 2
    assert table.after_samples == 2
    assert table.by_name("requests").delta == 0
    assert table.by_name("model_calls").baseline == 2
    assert table.by_name("model_calls").after == 1
    assert table.by_name("hit_rate").after == pytest.approx(0.5)
    assert table.by_name("avg_input_tokens").delta == pytest.approx(-50)
    assert table.by_name("first_byte_p50").after == pytest.approx(90)
    assert table.first_byte_enough_samples is False


def test_comparison_marks_missing_metrics_as_unmeasured() -> None:
    from lightweight.report import build_comparison, render_markdown

    table = build_comparison(
        [_record(cache="miss")],
        [_record(cache="hit")],
        baseline_note="空样本",
        environment="stub",
    )

    metric = table.by_name("first_byte_p50")
    assert metric.baseline is None
    assert metric.delta is None
    assert metric.measured is False
    assert "未实测" in render_markdown(table)


def test_comparison_render_is_deterministic() -> None:
    from lightweight.report import build_comparison, render_markdown

    args = (
        [_batch("miss", 100, 1200)],
        [_batch("hit", 40, 90)],
    )
    first = render_markdown(
        build_comparison(*args, baseline_note="n", environment="stub")
    )
    second = render_markdown(
        build_comparison(*args, baseline_note="n", environment="stub")
    )
    assert first == second


# --- 审查修正后的回归点 -----------------------------------------------------


def test_cache_returns_deep_copy_so_callers_cannot_corrupt_entry() -> None:
    cache = ResultCache()
    key = _key()
    cache.put(key, {"plan": {"steps": [1, 2]}})

    got = cache.get(key)
    assert got is not None
    got["plan"]["steps"].append(3)  # type: ignore[index]

    again = cache.get(key)
    assert again == {"plan": {"steps": [1, 2]}}


def test_stats_excludes_expired_entries_not_yet_collected() -> None:
    clock = FakeClock()
    cache = ResultCache(ttl_seconds=10.0, clock=clock)
    cache.put(_key(), {"plan_id": "pl-1"})
    assert cache.stats().entries == 1

    clock.advance(11.0)

    # 没有 get 过，条目还在物理表里，但统计不能把它算成"在册"。
    assert cache.stats().entries == 0


def test_scope_rejects_non_collection_kb_scope() -> None:
    with pytest.raises(LightweightError) as excinfo:
        build_scope(role="student", class_id="cls-c1", kb_scope="kb-1")

    assert excinfo.value.code is LightweightErrorCode.CACHE_KEY_INVALID
    assert "kb_scope" in excinfo.value.detail


def test_scope_digest_is_full_sha256() -> None:
    digest = scope_digest(_scope())
    assert len(digest) == 64
    int(digest, 16)  # 必须是合法 hex


def test_failure_rate_ignores_cache_hits() -> None:
    from lightweight.report import build_comparison

    after = [
        _batch("hit", 10, 80),
        _batch("hit", 10, 80),
        _batch("miss", 10, 80, result="failed"),
        _batch("miss", 10, 80),
    ]

    table = build_comparison(
        [_batch("miss", 10, 80)],
        after,
        baseline_note="n",
        environment="stub",
    )

    # 命中恒为 passed，分母必须只算 2 次真实调用 → 1/2，而不是 1/4。
    assert table.by_name("structured_failure_rate").after == pytest.approx(0.5)


def test_failure_rate_is_unmeasured_when_everything_hits() -> None:
    from lightweight.report import build_comparison

    table = build_comparison(
        [_batch("hit", 10, 80)],
        [_batch("hit", 10, 80)],
        baseline_note="n",
        environment="stub",
    )

    assert table.by_name("structured_failure_rate").after is None



def test_negative_cache_metrics_recompute_from_records() -> None:
    from lightweight.report import build_comparison

    after = [
        _record(cache="negative_hit", result="failed", error_code="MODEL_TIMEOUT",
                negative_cache="hit", model_calls=0),
        _record(cache="negative_hit", result="failed", error_code="MODEL_TIMEOUT",
                negative_cache="hit", model_calls=0),
        _record(cache="negative_hit", result="failed", error_code="MODEL_TIMEOUT",
                negative_cache="hit", model_calls=0),
        _record(cache="miss", negative_cache="write", model_calls=1),
    ] + [_batch("miss", 10, 50) for _ in range(6)]

    table = build_comparison(
        [_batch("miss", 10, 50)],
        after,
        baseline_note="n",
        environment="stub",
    )

    assert table.by_name("neg_cache_hits").after == 3.0
    assert table.by_name("neg_cache_writes").after == 1.0
    assert table.by_name("neg_hit_rate").after == pytest.approx(0.3)


def test_report_cli_loads_jsonl_and_renders(tmp_path, capsys) -> None:
    from lightweight.report import main

    baseline_path = tmp_path / "baseline.jsonl"
    after_path = tmp_path / "after.jsonl"
    baseline_path.write_text(
        "\n".join(_batch("miss", 10, 50).as_json() for _ in range(2)) + "\n",
        encoding="utf-8",
    )
    after_path.write_text(
        "\n".join(
            [
                _batch("hit", 10, 50).as_json(),
                _batch("miss", 10, 50).as_json(),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    code = main(
        [
            str(baseline_path),
            str(after_path),
            "--baseline-note",
            "同批 2 条回放",
            "--environment",
            "stub",
        ]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "| hit_rate |" in out
    assert "neg_hit_rate" in out
    assert "基线样本 2 / 启用后样本 2" in out


def test_report_cli_rejects_bad_record(tmp_path) -> None:
    from lightweight.report import load_records

    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"stage": ""}\n', encoding="utf-8")

    with pytest.raises(SystemExit):
        load_records(bad)
