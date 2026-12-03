"""最近 N 天的学习节奏：只从事件流数数，不做推断。

为什么只数事件：
- 数字必须能被事件表复算（评委/教师可以自己查），一旦掺进"推断出来的进步"，
  就成了第二个真相来源；
- 事件是时间的函数：同一段事件无论何时统计，结果相同（窗口右端取最后一条事件，
  不取 now，避免"今天多刷一次页面，昨天数字变了"）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

MAX_TREND_DAYS = 60
DEFAULT_TREND_DAYS = 14

_EVENT_FIELDS = {
    "HINT_SHOWN": "hints",
    "STEP_FAILED": "failed",
    "STEP_COMPLETED": "completed",
    "WORK_SUBMITTED": "submissions",
    "GATE_REJECTED": "rejected",
}


@dataclass(frozen=True)
class TrendPoint:
    day: str
    hints: int = 0
    failed: int = 0
    completed: int = 0
    submissions: int = 0
    rejected: int = 0


@dataclass(frozen=True)
class TrendTotals:
    hints: int = 0
    failed: int = 0
    completed: int = 0
    submissions: int = 0
    rejected: int = 0


@dataclass(frozen=True)
class Trend:
    turn_id: str
    days: int
    start_day: str
    end_day: str
    points: tuple[TrendPoint, ...] = field(default_factory=tuple)
    totals: TrendTotals = field(default_factory=TrendTotals)


def _parse_day(value: str) -> date | None:
    try:
        return datetime.fromisoformat(value).date()
    except (TypeError, ValueError):
        return None


def build_trend(
    rows: list[tuple[str, str]],
    *,
    turn_id: str,
    days: int = DEFAULT_TREND_DAYS,
    today: date | None = None,
) -> Trend:
    """rows 是 `(event_type, created_at)`；窗口右端取最后一条事件所在日。"""
    window = max(1, min(days, MAX_TREND_DAYS))
    parsed = [(kind, day) for kind, created_at in rows if (day := _parse_day(created_at))]

    fallback = today or date.today()
    end_day = max((day for _, day in parsed), default=fallback)
    start_day = end_day - timedelta(days=window - 1)

    buckets: dict[date, dict[str, int]] = {}
    for kind, day in parsed:
        if day < start_day or day > end_day:
            continue
        field_name = _EVENT_FIELDS.get(kind)
        if field_name is None:
            continue
        bucket = buckets.setdefault(day, {})
        bucket[field_name] = bucket.get(field_name, 0) + 1

    points: list[TrendPoint] = []
    totals = {"hints": 0, "failed": 0, "completed": 0, "submissions": 0, "rejected": 0}
    for offset in range(window):
        day = start_day + timedelta(days=offset)
        bucket = buckets.get(day, {})
        point = TrendPoint(
            day=day.isoformat(),
            hints=bucket.get("hints", 0),
            failed=bucket.get("failed", 0),
            completed=bucket.get("completed", 0),
            submissions=bucket.get("submissions", 0),
            rejected=bucket.get("rejected", 0),
        )
        points.append(point)
        for name in totals:
            totals[name] += getattr(point, name)

    return Trend(
        turn_id=turn_id,
        days=window,
        start_day=start_day.isoformat(),
        end_day=end_day.isoformat(),
        points=tuple(points),
        totals=TrendTotals(**totals),
    )
