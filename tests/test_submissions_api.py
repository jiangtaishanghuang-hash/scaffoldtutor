"""M2：学生提交物进证据目录。

直接调用路由函数（不经过 HTTP），验证：
- 提交落库 + 同事务落 WORK_SUBMITTED 事件 + 回合状态不变；
- 越权与不存在同码；
- 证据目录把提交物排在最前（批改默认引用的就是它）。
"""

from __future__ import annotations

import json

import pytest

from api import db as api_db
from api.auth.models import Principal, Role
from api.errors import ApiError
from api.routes.submissions import create_submission, list_submissions
from api.schemas import SubmissionCreateRequest
from evaluations import evidence
from submissions.errors import SubmissionError
from submissions.service import list_for_student, record_submission

CREATED_AT = "2026-01-01T00:00:00+00:00"
TURN_ID = "turn-m2"

STUDENT = Principal(
    user_id="stu-001",
    username="stu-001",
    display_name="stu-001",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)

OTHER_STUDENT = Principal(
    user_id="stu-999",
    username="stu-999",
    display_name="stu-999",
    role=Role.STUDENT,
    class_id="cls-001",
    class_name="一班",
)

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


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "submissions.db"))
    assert api_db.init_db() is True
    yield


def _seed_turn(*, status: str = "READY", seq: int = 1, steps: int = 2) -> None:
    conn = api_db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO classes (class_id, name, teacher_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                ("cls-001", "一班", "t-001", CREATED_AT),
            )
            conn.execute(
                "INSERT INTO accounts "
                "(user_id, username, password_digest, role, class_id, display_name, created_at) "
                "VALUES (?, ?, ?, 'student', ?, ?, ?)",
                ("stu-001", "stu001", "x" * 64, "cls-001", "学生一", CREATED_AT),
            )
            conn.execute(
                "INSERT INTO accounts "
                "(user_id, username, password_digest, role, class_id, display_name, created_at) "
                "VALUES (?, ?, ?, 'teacher', ?, ?, ?)",
                ("t-001", "t001", "x" * 64, "cls-001", "教师一", CREATED_AT),
            )
            conn.execute(
                "INSERT INTO turns "
                "(turn_id, student_id, topic, status, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (TURN_ID, "stu-001", "二次函数", status, seq, CREATED_AT, CREATED_AT),
            )
            for order_no in range(1, steps + 1):
                conn.execute(
                    "INSERT INTO steps "
                    "(step_id, turn_id, node_ref, status, order_no, created_at) "
                    "VALUES (?, ?, ?, 'PENDING', ?, ?)",
                    (f"step-{order_no}", TURN_ID, f"kp-2.{order_no}", order_no, CREATED_AT),
                )
    finally:
        conn.close()


def _error_code(exc: ApiError) -> str:
    return str(exc.code)


def test_submission_lands_and_keeps_turn_status(db):
    _seed_turn()
    row = create_submission(
        TURN_ID,
        SubmissionCreateRequest(content="我先配方，再找顶点", node_ref="kp-2.1"),
        principal=STUDENT,
    )
    assert row.char_count == len("我先配方，再找顶点")
    assert row.node_ref == "kp-2.1"
    assert row.supersedes_id is None
    assert row.revision_no == 1

    conn = api_db.get_connection()
    try:
        status = conn.execute(
            "SELECT status FROM turns WHERE turn_id = ?", (TURN_ID,)
        ).fetchone()["status"]
        event = conn.execute(
            "SELECT type, payload FROM events WHERE turn_id = ? ORDER BY seq DESC LIMIT 1",
            (TURN_ID,),
        ).fetchone()
    finally:
        conn.close()
    assert status == "READY"
    assert event["type"] == "WORK_SUBMITTED"
    payload = json.loads(event["payload"])
    assert payload["submission_id"] == row.submission_id
    assert payload["char_count"] == row.char_count
    assert "content" not in payload  # 正文只留在 submissions 表


def test_submission_revision_api_links_and_numbers_revisions(db):
    _seed_turn()
    first = create_submission(
        TURN_ID,
        SubmissionCreateRequest(content="first revision"),
        principal=STUDENT,
    )
    second = create_submission(
        TURN_ID,
        SubmissionCreateRequest(
            content="second revision", supersedes_id=first.submission_id
        ),
        principal=STUDENT,
    )
    assert second.supersedes_id == first.submission_id
    assert second.revision_no == 2
    history = list_submissions(TURN_ID, principal=STUDENT)
    assert [(item.revision_no, item.supersedes_id) for item in history.items] == [
        (1, None),
        (2, first.submission_id),
    ]

    with pytest.raises(ApiError) as branch:
        create_submission(
            TURN_ID,
            SubmissionCreateRequest(
                content="branch from old revision",
                supersedes_id=first.submission_id,
            ),
            principal=STUDENT,
        )
    assert branch.value.status_code == 409


def test_revision_chain_is_linear_and_keeps_original_submission(db):
    _seed_turn()
    conn = api_db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        first = record_submission(
            conn,
            turn_id=TURN_ID,
            student_id=STUDENT.user_id,
            content="first draft",
        )
        second = record_submission(
            conn,
            turn_id=TURN_ID,
            student_id=STUDENT.user_id,
            content="revised draft",
            supersedes_id=first.submission_id,
        )
        conn.commit()

        history = list_for_student(
            conn, turn_id=TURN_ID, student_id=STUDENT.user_id
        )
        by_id = {item.submission_id: item for item in history}
        assert by_id[first.submission_id].content == "first draft"
        assert by_id[first.submission_id].supersedes_id is None
        assert by_id[first.submission_id].revision_no == 1
        assert by_id[second.submission_id].supersedes_id == first.submission_id
        assert by_id[second.submission_id].revision_no == 2

        with pytest.raises(SubmissionError) as branch:
            record_submission(
                conn,
                turn_id=TURN_ID,
                student_id=STUDENT.user_id,
                content="branch from old revision",
                supersedes_id=first.submission_id,
            )
        assert branch.value.status_code == 409
    finally:
        conn.close()


def test_submission_is_first_in_evidence_catalog(db):
    _seed_turn()
    create_submission(
        TURN_ID,
        SubmissionCreateRequest(content="顶点式 y=a(x-h)^2+k", node_ref="kp-2.2"),
        principal=STUDENT,
    )
    conn = api_db.get_connection()
    try:
        catalog = evidence.build_catalog(conn, TURN_ID)
    finally:
        conn.close()
    assert catalog[0].code == "E1"
    assert catalog[0].kind == "submission"
    assert "提交物" in catalog[0].label
    assert catalog[1].kind == "step"


def test_other_student_cannot_submit(db):
    _seed_turn()
    with pytest.raises(ApiError) as excinfo:
        create_submission(
            TURN_ID,
            SubmissionCreateRequest(content="别人的回合"),
            principal=OTHER_STUDENT,
        )
    assert _error_code(excinfo.value) == "TURN_NOT_FOUND"


def test_submission_rejects_draft_turn(db):
    _seed_turn(status="DRAFT")
    with pytest.raises(ApiError) as excinfo:
        create_submission(
            TURN_ID,
            SubmissionCreateRequest(content="计划还没生成"),
            principal=STUDENT,
        )
    assert _error_code(excinfo.value) == "TURN_NOT_READY"


def test_blank_content_rejected_by_schema():
    with pytest.raises(ValueError):
        SubmissionCreateRequest(content="   ")
    with pytest.raises(ValueError):
        SubmissionCreateRequest(content="ok", node_ref="  ")


def test_teacher_sees_class_submissions_but_other_teacher_does_not(db):
    _seed_turn()
    create_submission(
        TURN_ID,
        SubmissionCreateRequest(content="第一步先把函数画出来"),
        principal=STUDENT,
    )
    mine = list_submissions(TURN_ID, principal=TEACHER)
    assert mine.total == 1
    assert mine.items[0].content == "第一步先把函数画出来"

    with pytest.raises(ApiError) as excinfo:
        list_submissions(TURN_ID, principal=OTHER_TEACHER)
    assert _error_code(excinfo.value) == "TURN_NOT_FOUND"
