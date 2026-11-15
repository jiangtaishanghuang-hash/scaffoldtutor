"""前后对比表：只由轻量化记录复算，不手工填数。

口径（对齐 spec §6.5 / FR-LW-43）：
- 两列必须来自同批输入与同一测量口径；样本量 < 20 时首字指标标注为不足；
- `delta = after - baseline`，同时保留原始值；
- 没有实测数据的指标写 `None`，渲染层显示"未实测"，不估算、不补全。
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lightweight.records import LightweightRecord

FIRST_BYTE_MIN_SAMPLES = 20


@dataclass(frozen=True, slots=True)
class Metric:
    name: str
    baseline: float | None
    after: float | None

    @property
    def delta(self) -> float | None:
        if self.baseline is None or self.after is None:
            return None
        return self.after - self.baseline

    @property
    def measured(self) -> bool:
        return self.baseline is not None and self.after is not None


@dataclass(frozen=True, slots=True)
class CompareTable:
    metrics: tuple[Metric, ...]
    baseline_samples: int
    after_samples: int
    baseline_note: str
    environment: str
    first_byte_enough_samples: bool

    def by_name(self, name: str) -> Metric:
        for metric in self.metrics:
            if metric.name == name:
                return metric
        raise KeyError(name)


def _percentile(values: Sequence[int], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = ratio * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _mean(values: Sequence[int]) -> float | None:
    return sum(values) / len(values) if values else None


def _model_calls(records: Sequence[LightweightRecord]) -> int:
    return sum(item.model_calls for item in records)


def _neg_hits(records: Sequence[LightweightRecord]) -> float | None:
    return float(sum(1 for item in records if item.negative_cache == "hit")) if records else None


def _neg_writes(records: Sequence[LightweightRecord]) -> float | None:
    return float(sum(1 for item in records if item.negative_cache == "write")) if records else None


def _neg_hit_rate(records: Sequence[LightweightRecord]) -> float | None:
    if not records:
        return None
    hits = sum(1 for item in records if item.negative_cache == "hit")
    return hits / len(records)


def _hit_rate(records: Sequence[LightweightRecord]) -> float | None:
    hits = sum(1 for item in records if item.cache == "hit")
    misses = sum(1 for item in records if item.cache == "miss")
    total = hits + misses
    return hits / total if total else None


def _failure_rate(records: Sequence[LightweightRecord]) -> float | None:
    # 分母只算真正调用模型的记录：命中缓存的记录必然是 passed，算进去会把
    # "缓存命中率高"伪装成"结构化失败率低"。全是命中时没有模型样本，返回 None。
    calls = [item for item in records if item.cache not in {"hit", "negative_hit"}]
    if not calls:
        return None
    failed = sum(1 for item in calls if item.result == "failed")
    return failed / len(calls)


def _metric(
    name: str,
    baseline_fn,
    after_fn,
    baseline: Sequence[LightweightRecord],
    after: Sequence[LightweightRecord],
) -> Metric:
    return Metric(name=name, baseline=baseline_fn(baseline), after=after_fn(after))


def build_comparison(
    baseline: Sequence[LightweightRecord],
    after: Sequence[LightweightRecord],
    *,
    baseline_note: str,
    environment: str,
) -> CompareTable:
    first_bytes = [
        item.first_byte_ms
        for batch in (baseline, after)
        for item in batch
        if item.first_byte_ms is not None
    ]
    metrics = (
        _metric(
            "requests",
            lambda rows: float(len(rows)) if rows else None,
            lambda rows: float(len(rows)) if rows else None,
            baseline,
            after,
        ),
        _metric(
            "model_calls",
            lambda rows: float(_model_calls(rows)) if rows else None,
            lambda rows: float(_model_calls(rows)) if rows else None,
            baseline,
            after,
        ),
        _metric("hit_rate", _hit_rate, _hit_rate, baseline, after),
        _metric("neg_cache_hits", _neg_hits, _neg_hits, baseline, after),
        _metric("neg_cache_writes", _neg_writes, _neg_writes, baseline, after),
        _metric("neg_hit_rate", _neg_hit_rate, _neg_hit_rate, baseline, after),
        _metric(
            "avg_input_tokens",
            lambda rows: _mean(
                [item.input_tokens for item in rows if item.input_tokens is not None]
            ),
            lambda rows: _mean(
                [item.input_tokens for item in rows if item.input_tokens is not None]
            ),
            baseline,
            after,
        ),
        _metric(
            "avg_output_tokens",
            lambda rows: _mean(
                [
                    item.output_tokens
                    for item in rows
                    if item.output_tokens is not None
                ]
            ),
            lambda rows: _mean(
                [
                    item.output_tokens
                    for item in rows
                    if item.output_tokens is not None
                ]
            ),
            baseline,
            after,
        ),
        _metric(
            "first_byte_p50",
            lambda rows: _percentile(
                [item.first_byte_ms for item in rows if item.first_byte_ms is not None],
                0.5,
            ),
            lambda rows: _percentile(
                [item.first_byte_ms for item in rows if item.first_byte_ms is not None],
                0.5,
            ),
            baseline,
            after,
        ),
        _metric(
            "first_byte_p95",
            lambda rows: _percentile(
                [item.first_byte_ms for item in rows if item.first_byte_ms is not None],
                0.95,
            ),
            lambda rows: _percentile(
                [item.first_byte_ms for item in rows if item.first_byte_ms is not None],
                0.95,
            ),
            baseline,
            after,
        ),
        _metric(
            "duration_p95",
            lambda rows: _percentile([item.duration_ms for item in rows], 0.95),
            lambda rows: _percentile([item.duration_ms for item in rows], 0.95),
            baseline,
            after,
        ),
        _metric(
            "structured_failure_rate",
            _failure_rate,
            _failure_rate,
            baseline,
            after,
        ),
    )
    return CompareTable(
        metrics=metrics,
        baseline_samples=len(baseline),
        after_samples=len(after),
        baseline_note=baseline_note,
        environment=environment,
        first_byte_enough_samples=len(first_bytes) >= FIRST_BYTE_MIN_SAMPLES,
    )


def render_markdown(table: CompareTable) -> str:
    def cell(value: float | None) -> str:
        return "未实测" if value is None else f"{value:.4g}"

    lines = [
        "| 指标 | 基线 | 启用后 | delta |",
        "|---|---|---|---|",
    ]
    for metric in table.metrics:
        lines.append(
            f"| {metric.name} | {cell(metric.baseline)} | "
            f"{cell(metric.after)} | {cell(metric.delta)} |"
        )
    lines.append("")
    lines.append(
        f"基线样本 {table.baseline_samples} / 启用后样本 {table.after_samples}；"
        f"基线说明：{table.baseline_note}；环境：{table.environment}"
    )
    if not table.first_byte_enough_samples:
        lines.append(
            f"> 首字指标样本不足 {FIRST_BYTE_MIN_SAMPLES} 条，不能用于验收判定。"
        )
    return "\n".join(lines)


__all__ = [
    "FIRST_BYTE_MIN_SAMPLES",
    "load_records",
    "main",
    "CompareTable",
    "Metric",
    "build_comparison",
    "render_markdown",
]


def load_records(path: str | Path) -> list[LightweightRecord]:
    """从 JSONL 读回记录；坏行直接报错，不静默跳过（对比表不能有隐性缺样本）。"""
    records: list[LightweightRecord] = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(LightweightRecord(**json.loads(line)))
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise SystemExit(f"{path}:{number}: invalid lightweight record: {exc}") from exc
    return records


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="从轻量化 JSONL 记录生成前后对比表（FR-LW-42/45）"
    )
    parser.add_argument("baseline", help="基线记录（启用轻量化前同批请求）")
    parser.add_argument("after", help="启用后记录")
    parser.add_argument("--baseline-note", required=True, help="基线来源说明")
    parser.add_argument("--environment", required=True, help="测量环境说明")
    args = parser.parse_args(argv)

    table = build_comparison(
        load_records(args.baseline),
        load_records(args.after),
        baseline_note=args.baseline_note,
        environment=args.environment,
    )
    print(render_markdown(table))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
