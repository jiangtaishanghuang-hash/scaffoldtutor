"""生成尝试记录（JSONL）与合法率复算。"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_LOG_PATH = "logs/plan_attempts.jsonl"
SCHEMA_VERSION = 1


class AttemptRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = SCHEMA_VERSION
    task_id: str
    turn_id: str
    attempt_no: int = Field(ge=1, le=2)
    model_id: str
    duration_ms: int = Field(ge=0)
    result: str
    error_code: str | None = None
    secondary_code: str | None = None
    location: str | None = None
    plan_id: str | None = None
    plan_version: int | None = None
    goal_fingerprint: str
    goal_chars: int = Field(ge=0)
    whitelist_size: int = Field(ge=0)
    node_count: int | None = None
    dependency_count: int | None = None

    @model_validator(mode="after")
    def _check(self) -> "AttemptRecord":
        if self.result not in {"passed", "failed"}:
            raise ValueError("result must be passed or failed")
        if self.result == "failed" and not self.error_code:
            raise ValueError("failed attempt requires error_code")
        if self.result == "passed" and not self.plan_id:
            raise ValueError("passed attempt requires plan_id")
        return self


@dataclass(frozen=True, slots=True)
class ValidityStats:
    tasks: int
    valid_tasks: int
    first_pass_tasks: int
    retry_tasks: int
    failed_tasks: int
    rate: float
    records_complete: bool


class AttemptRecorder(Protocol):
    def record(self, record: AttemptRecord) -> bool: ...


class JsonlAttemptRecorder:
    def __init__(self, path: str | Path | None = None) -> None:
        configured = path or os.environ.get("PLAN_ATTEMPT_LOG", DEFAULT_LOG_PATH)
        self.path = Path(configured)

    def record(self, record: AttemptRecord) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(record.model_dump(), ensure_ascii=False) + "\n"
                )
                handle.flush()
            return True
        except OSError as exc:
            logging.error(
                "plan attempt log write failed: %s", type(exc).__name__
            )
            return False


def read_records(path: str | Path) -> list[AttemptRecord]:
    file_path = Path(path)
    if not file_path.exists():
        return []

    records: list[AttemptRecord] = []
    with file_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                records.append(AttemptRecord.model_validate(json.loads(stripped)))
            except (ValueError, json.JSONDecodeError):
                continue
    return records


def compute_validity_rate(records: Sequence[AttemptRecord]) -> ValidityStats:
    grouped: dict[str, list[AttemptRecord]] = {}
    for record in records:
        grouped.setdefault(record.task_id, []).append(record)

    tasks = len(grouped)
    valid_tasks = 0
    first_pass_tasks = 0
    retry_tasks = 0
    records_complete = True

    for items in grouped.values():
        if any(item.result == "passed" for item in items):
            valid_tasks += 1
        if any(
            item.attempt_no == 1 and item.result == "passed" for item in items
        ):
            first_pass_tasks += 1
        if any(item.attempt_no == 2 for item in items):
            retry_tasks += 1

        attempt_numbers = sorted(item.attempt_no for item in items)
        if len(attempt_numbers) != len(set(attempt_numbers)):
            records_complete = False
            continue
        first = next(
            (item for item in items if item.attempt_no == 1),
            None,
        )
        if first is None:
            records_complete = False
        elif first.result == "failed" and 2 not in attempt_numbers:
            records_complete = False

    failed_tasks = tasks - valid_tasks
    rate = valid_tasks / tasks if tasks else 0.0

    return ValidityStats(
        tasks=tasks,
        valid_tasks=valid_tasks,
        first_pass_tasks=first_pass_tasks,
        retry_tasks=retry_tasks,
        failed_tasks=failed_tasks,
        rate=rate,
        records_complete=records_complete,
    )