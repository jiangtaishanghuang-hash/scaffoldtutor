"""P3 续：调整历史对比（只解释"这次判断和上一次差在哪"）。

验证：
- 默认比最新两版；也可以显式指定版本；
- 动作变了、或动作没变但理由变了，都算变化；
- 只有一版时给 ADJUSTMENT_NOT_FOUND，而不是编一个"无变化"；
- 纯函数幂等、越权与不存在同码 404。
"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.path_adjustments import diff_adjustments, propose_adjustment

CREATED_AT = "2026-01-01T00:00:00+00:00"
TURN_ID = "turn-diff"

TEACHER = Principal(
    user_id="t-001",
    username="t-001",
    display_name="t-001",
    role=Role.TEACHER,
    class_id=None,
    class_name=None,
)

OTHER_TEACHER = Principal(
    user_id="t-999",
    username="t-999",
    display_name="t-999",
    role=Role.TEACHER,
    class_id=None,
    class_name=None,
)

PLAN_PAYLOAD = {
    "plan_id": "plan-diff",
    "plan_version": 1,
    "nodes": [
        {"node_id": "n1", "node_ref": "kp-2.1", "title": "二次函数基础与图像"},
        {"node_id": "n2", "node_ref": "kp-2.2", "title": "顶点、对称轴与最值"},
        {"node_id": "n3", "node_ref": "kp-2.3", "title": "二次函数应用题"},
    ],
    "dependencies": [
        {"from_node": "n1", "to_node": "n2"},
        {"from_node": "n2", "to_node": "n3"},
    ],
}


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "pathdiff.db"))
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
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, 'PLAN_VALIDATED', ?, 1, ?)",
                ("ev-plan", TURN_ID, json.dumps(PLAN_PAYLOAD, ensure_ascii=False), CREATED_AT),
            )
            for index, (node_ref, status) in enumerate(
                (("kp-2.1", "DONE"), ("kp-2.2", "RUNNING"), ("kp-2.3", "PENDING")),
                start=1,
            ):
                conn.execute(
                    "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (f"st-{index}", TURN_ID, node_ref, status, index, CREATED_AT),
                )
    finally:
        conn.close()


def _append_event(seq: int, event_type: str, payload: dict[str, object]) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO events (event_id, turn_id, type, payload, seq, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (f"ev-{seq}", TURN_ID, event_type, json.dumps(payload), seq, CREATED_AT),
            )
    finally:
        conn.close()


def _two_versions() -> tuple[int, int]:
    """v1：正常前进；给 kp-2.2 记 3 次提示后 v2：kp-2.2 改判 review。"""
    first = propose_adjustment(TURN_ID, principal=TEACHER)
    for index in range(3):
        _append_event(10 + index, "HINT_SHOWN", {"level": 1, "node_ref": "kp-2.2"})
    second = propose_adjustment(TURN_ID, principal=TEACHER)
    assert first.version == 1
    assert second.version == 2
    return first.version, second.version


def test_default_compares_latest_two_versions(db):
    _seed()
    from_version, to_version = _two_versions()

    result = diff_adjustments(TURN_ID, principal=TEACHER)

    assert result.from_version == from_version
    assert result.to_version == to_version
    assert result.changed_count == 1
    change = result.changes[0]
    assert change.node_ref == "kp-2.2"
    assert change.change == "changed"
    assert change.from_action == "continue"
    assert change.to_action == "review"


def test_level_changes_report_evidence_drift(db):
    """证据变了（3 次提示）时，除了动作改了，还要指出"判定依据"从哪变到哪。"""
    _seed()
    _two_versions()

    result = diff_adjustments(TURN_ID, principal=TEACHER)

    drift = {item.node_ref: item for item in result.level_changes}
    assert "kp-2.2" in drift
    assert (drift["kp-2.2"].from_level, drift["kp-2.2"].to_level) == (
        "in_progress",
        "needs_review",
    )


def test_diff_levels_is_pure_and_handles_missing_sides():
    from pathplan.diff import diff_levels

    old = {"kp-2.1": "mastered", "kp-2.2": "in_progress", "kp-2.3": "unknown"}
    new = {"kp-2.2": "needs_review", "kp-2.3": "unknown", "kp-2.4": "not_started"}

    first = diff_levels(old, new)
    second = diff_levels(old, new)

    assert first == second
    assert [(item.node_ref, item.from_level, item.to_level) for item in first] == [
        ("kp-2.1", "mastered", None),
        ("kp-2.2", "in_progress", "needs_review"),
        ("kp-2.4", None, "not_started"),
    ]


def test_explicit_versions_are_respected(db):
    _seed()
    _two_versions()

    result = diff_adjustments(TURN_ID, from_version=1, to_version=2, principal=TEACHER)

    assert (result.from_version, result.to_version) == (1, 2)
    assert [change.node_ref for change in result.changes] == ["kp-2.2"]


def test_reason_change_alone_counts_as_change():
    """动作没变、理由变了也算变化——理由本身是判断的一部分。"""
    from pathplan.diff import diff_actions
    from pathplan.models import PathActionItem

    old = (PathActionItem("kp-2.2", "顶点", "review", "needs_review", "有失败"),)
    new = (PathActionItem("kp-2.2", "顶点", "review", "needs_review", "提示用完了"),)

    result = diff_actions(old, new, from_version=1, to_version=2)

    assert [(change.node_ref, change.change) for change in result.changes] == [
        ("kp-2.2", "changed")
    ]
    assert result.changes[0].from_reason == "有失败"
    assert result.changes[0].to_reason == "提示用完了"


def test_single_version_reports_not_found(db):
    _seed()
    propose_adjustment(TURN_ID, principal=TEACHER)

    with pytest.raises(ApiError) as excinfo:
        diff_adjustments(TURN_ID, principal=TEACHER)

    assert excinfo.value.status_code == 404
    assert excinfo.value.code == "ADJUSTMENT_NOT_FOUND"


def test_unknown_version_reports_not_found(db):
    _seed()
    _two_versions()

    with pytest.raises(ApiError) as excinfo:
        diff_adjustments(TURN_ID, from_version=7, to_version=2, principal=TEACHER)

    assert excinfo.value.code == "ADJUSTMENT_NOT_FOUND"


def test_other_teacher_cannot_compare(db):
    _seed()
    _two_versions()

    with pytest.raises(ApiError) as excinfo:
        diff_adjustments(TURN_ID, principal=OTHER_TEACHER)

    assert excinfo.value.status_code == 404
    assert excinfo.value.code == "TURN_NOT_FOUND"


def test_compare_is_pure_and_repeatable(db):
    _seed()
    _two_versions()

    first = diff_adjustments(TURN_ID, principal=TEACHER)
    second = diff_adjustments(TURN_ID, principal=TEACHER)

    # 只读：两次结果完全一致，且不产生新事件
    assert first == second
    conn = api_db.get_connection()
    try:
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM events WHERE turn_id = ?", (TURN_ID,)
        ).fetchone()["n"]
    finally:
        conn.close()
    assert count == 4  # 计划 + 3 次提示，比较本身不写事件


def test_diff_actions_is_pure_function():
    from pathplan.diff import diff_actions
    from pathplan.models import PathActionItem

    old = (
        PathActionItem("kp-2.1", "基础", "skip", "mastered", "已掌握"),
        PathActionItem("kp-2.2", "顶点", "continue", "in_progress", "正在学"),
    )
    new = (
        PathActionItem("kp-2.1", "基础", "skip", "mastered", "已掌握"),
        PathActionItem("kp-2.2", "顶点", "review", "needs_review", "有失败"),
        PathActionItem("kp-2.3", "应用", "assess", "insufficient", "证据不足"),
    )

    result = diff_actions(old, new, from_version=1, to_version=2)

    assert [(change.node_ref, change.change) for change in result.changes] == [
        ("kp-2.2", "changed"),
        ("kp-2.3", "added"),
    ]
