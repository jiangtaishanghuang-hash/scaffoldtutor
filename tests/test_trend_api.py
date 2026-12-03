"""P5：最近 N 天的学习节奏。

直接调用路由函数，验证：
- 只有事件流里的五类事件进桶，其它事件（如 PLAN_VALIDATED）不计数；
- 窗口右端取最后一条事件所在日，同一段事件两次统计完全相同；
- 空回合返回全零序列但长度等于 days；
- 越权与不存在同码 404，教师看本班。
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.progress import get_trend
from progress import trend as trend_module

TURN_ID = "turn-p5"
DAY = "2026-12-01"
NEXT_DAY = "2026-12-02"
CREATED_AT = f"{DAY}T09:00:00+00:00"

TEACHER = Principal(
    user_id="t-001",
    username="t-001",
    display_name="t-001",
    role=Role.TEACHER,
    class_id=None,
    class_name=None,
)

STUDENT = Principal(
    user_id="stu-001",
    username="stu-001",
    display_name="stu-001",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)

OTHER_STUDENT = Principal(
    user_id="stu-002",
    username="stu-002",
    display_name="stu-002",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "trend.db"))
    assert api_db.init_db() is True
    yield


def _seed() -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                ("cls-001", "一班", "t-001", CREATED_AT),
            )
            for user_id, role, username in (
                ("stu-001", "student", "stu001"),
                ("stu-002", "student", "stu002"),
                ("t-001", "teacher", "t001"),
            ):
                conn.execute(
                    "INSERT INTO accounts "
                    "(user_id, username, password_digest, role, class_id, display_name, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, username, "x" * 64, role, "cls-001", user_id, CREATED_AT),
                )
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, 'RUNNING', 1, ?, ?)",
                (TURN_ID, "stu-001", "二次函数", CREATED_AT, CREATED_AT),
            )
    finally:
        conn.close()


def _event(seq: int, event_type: str, day: str = DAY) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    f"ev-{seq}",
                    TURN_ID,
                    event_type,
                    json.dumps({"level": 1, "node_ref": "kp-2.1"}),
                    seq,
                    f"{day}T10:00:00+00:00",
                ),
            )
    finally:
        conn.close()


def test_trend_counts_only_evidence_events(db):
    _seed()
    _event(1, "HINT_SHOWN")
    _event(2, "HINT_SHOWN")
    _event(3, "STEP_FAILED")
    _event(4, "STEP_COMPLETED")
    _event(5, "PLAN_VALIDATED")  # 不计入

    view = get_trend(TURN_ID, days=7, principal=STUDENT)
    total = view.totals
    assert (total.hints, total.failed, total.completed) == (2, 1, 1)
    assert total.submissions == 0
    assert view.end_day == DAY  # 窗口右端取最后一条事件所在日
    assert len(view.points) == 7


def test_trend_buckets_by_day_and_zero_fills(db):
    _seed()
    _event(1, "HINT_SHOWN", DAY)
    _event(2, "STEP_COMPLETED", NEXT_DAY)

    view = get_trend(TURN_ID, days=3, principal=STUDENT)
    points = {point.day: point for point in view.points}
    assert view.end_day == NEXT_DAY
    assert points[DAY].hints == 1
    assert points[NEXT_DAY].completed == 1
    # 两端都零填充，序列长度等于 days
    assert len(view.points) == 3


def test_trend_is_deterministic(db):
    _seed()
    _event(1, "HINT_SHOWN")
    first = get_trend(TURN_ID, days=14, principal=STUDENT)
    second = get_trend(TURN_ID, days=14, principal=STUDENT)
    assert first == second


def test_trend_empty_turn_returns_zero_series(db):
    _seed()
    view = get_trend(TURN_ID, days=5, principal=STUDENT)
    assert len(view.points) == 5
    assert all(point.hints == 0 and point.completed == 0 for point in view.points)
    assert view.totals.hints == 0


def test_trend_days_are_clamped_by_backend(db):
    _seed()
    _event(1, "HINT_SHOWN")
    # 路由层已用 Query(ge=1, le=60) 拦住非法值，build_trend 仍兜底
    assert len(get_trend(TURN_ID, days=60, principal=STUDENT).points) == 60
    built = trend_module.build_trend(
        [("HINT_SHOWN", CREATED_AT)], turn_id=TURN_ID, days=999, today=date(2026, 12, 1)
    )
    assert built.days == trend_module.MAX_TREND_DAYS


def test_trend_access_is_scoped(db):
    _seed()
    get_trend(TURN_ID, days=7, principal=TEACHER)  # 教师看本班
    with pytest.raises(ApiError) as error:
        get_trend(TURN_ID, days=7, principal=OTHER_STUDENT)
    assert error.value.status_code == 404
    assert error.value.code == "TURN_NOT_FOUND"
