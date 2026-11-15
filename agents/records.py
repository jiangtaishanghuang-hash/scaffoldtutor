"""调用记录（JSONL）与失败率复算；配置类错误不进分母。"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from agents.contracts import (
    AgentCallRecord,
    ErrorCode,
    FailureRateStats,
    counts_toward_failure_rate,
)

DEFAULT_RECORDS_PATH = Path("logs/agent_calls.jsonl")


def append_record(
    record: AgentCallRecord, path: str | Path = DEFAULT_RECORDS_PATH
) -> bool:
    """追加一条记录；写入失败不影响调用结论，仅返回 False。"""
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(record.model_dump_json() + "\n")
            handle.flush()
    except OSError:
        return False
    return True


def read_records(path: str | Path) -> tuple[list[AgentCallRecord], bool]:
    """读取记录；坏行跳过并标记记录不完整，不推算补全。"""
    target = Path(path)
    if not target.is_file():
        return [], True

    records: list[AgentCallRecord] = []
    complete = True
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return [], False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            records.append(AgentCallRecord.model_validate_json(stripped))
        except ValueError:
            complete = False
    return records, complete


def compute_failure_rate(
    records: Sequence[AgentCallRecord], *, complete: bool = True
) -> FailureRateStats:
    """失败率 = 失败数 / 计入统计的调用数；无样本时为 0.0。

    complete 由调用方按读取结果传入，本函数不假定记录完整。
    """
    total_calls = len(records)
    config_errors = sum(1 for item in records if not item.counts_toward_failure_rate)
    counted = [item for item in records if item.counts_toward_failure_rate]
    failures = sum(1 for item in counted if item.result == "failed")
    successes = sum(1 for item in counted if item.result == "passed")
    model_calls = len(counted)

    by_error_code: dict[str, int] = {}
    for item in counted:
        if item.result == "failed" and item.error_code:
            by_error_code[item.error_code] = by_error_code.get(item.error_code, 0) + 1

    return FailureRateStats(
        total_calls=total_calls,
        model_calls=model_calls,
        successes=successes,
        failures=failures,
        failure_rate=(failures / model_calls) if model_calls else 0.0,
        by_error_code=by_error_code,
        config_errors=config_errors,
        records_complete=complete,
    )


def compute_failure_rate_from_file(path: str | Path = DEFAULT_RECORDS_PATH) -> FailureRateStats:
    records, complete = read_records(path)
    return compute_failure_rate(records, complete=complete)


def make_record(
    *,
    agent_id: str = "agent",
    model: str = "model",
    duration_ms: int = 0,
    result: str,
    error_code: ErrorCode | str | None = None,
    finish_reason: str | None = None,
    token_usage: dict[str, int] | None = None,
) -> AgentCallRecord:
    code = str(error_code) if error_code is not None else None
    counted = counts_toward_failure_rate(
        ErrorCode(code) if code is not None else None
    )
    return AgentCallRecord(
        agent_id=agent_id,
        model=model,
        duration_ms=duration_ms,
        result=result,  # type: ignore[arg-type]
        error_code=code,
        finish_reason=finish_reason,
        token_usage=token_usage,
        counts_toward_failure_rate=counted if result == "failed" else True,
    )


__all__ = [
    "DEFAULT_RECORDS_PATH",
    "append_record",
    "compute_failure_rate",
    "compute_failure_rate_from_file",
    "make_record",
    "read_records",
]