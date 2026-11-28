from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

from evaluations import breaker, evidence, store
from evaluations.enums import (
    EvaluationErrorCode,
    EvaluationSource,
    EvaluationState,
)
from evaluations.errors import EvaluationError
from evaluations.models import EvaluationDraftOutcome, EvaluationRow
from scheduler.enums import TurnEvent
from scheduler.events import append_event_in_txn

INVALIDATED_REASON_INVALID_REF = "evidence_ref_not_found"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _scoped_turn(
    conn: sqlite3.Connection, turn_id: str, class_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT t.turn_id, t.student_id, t.topic, t.status FROM turns t "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE t.turn_id = ? AND a.class_id = ? AND a.role = 'student'",
        (turn_id, class_id),
    ).fetchone()
    if row is None:
        raise EvaluationError(
            EvaluationErrorCode.TURN_ABSENT,
            f"turn {turn_id} not found in class {class_id}",
        )
    return row


def _step_progress(
    conn: sqlite3.Connection, turn_id: str
) -> tuple[int, int, str | None]:
    rows = conn.execute(
        "SELECT node_ref, status FROM steps WHERE turn_id = ? ORDER BY order_no",
        (turn_id,),
    ).fetchall()
    total = len(rows)
    done = sum(1 for row in rows if str(row["status"]) == "DONE")
    pending = next(
        (str(row["node_ref"]) for row in rows if str(row["status"]) != "DONE"),
        None,
    )
    return done, total, pending


def _default_comment(
    refs: list[str], done: int, total: int
) -> str:
    codes = "、".join(refs) if refs else "无"
    return (
        f"依据证据 {len(refs)} 条（{codes}）给出草稿："
        f"完成 {done}/{total} 个执行步骤。"
    )


def _default_feedback(done: int, total: int, pending: str | None) -> str:
    if total == 0:
        return "尚未生成执行图，建议先让计划生效后再批改。"
    if pending is None:
        return "全部步骤已完成，建议对照证据复盘关键决策（为什么这么做）。"
    return f"下一步建议：完成「{pending}」并提交可核对的证据。"


def generate_draft(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    class_id: str,
    teacher_id: str,
    proposed_refs: list[str] | None = None,
    score: int | None = None,
    comment: str | None = None,
    feedback: str | None = None,
) -> EvaluationDraftOutcome:
    """生成一份 AI 草稿；坏引用会让整份草稿作废并触发熔断。

    调用方负责事务（BEGIN IMMEDIATE / COMMIT），本函数不做提交，
    保证"草稿落库 + 事件落库 + 熔断计数"三者原子。
    """
    _scoped_turn(conn, turn_id, class_id)

    current = breaker.refresh(conn, class_id)
    if current.state is not None and str(current.state) == "OPEN":
        raise EvaluationError(
            EvaluationErrorCode.BREAKER_OPEN,
            "证据熔断已开启：降级为规则批改 + 人工终审，稍后自动半开试探",
        )

    catalog = evidence.build_catalog(conn, turn_id)
    if not catalog:
        raise EvaluationError(
            EvaluationErrorCode.EMPTY_EVIDENCE,
            "该回合还没有执行图/事件，无法生成带证据的草稿",
        )

    raw_refs = (
        list(proposed_refs)
        if proposed_refs is not None
        else [ref.code for ref in catalog[:3]]
    )
    # 同一编号重复引用没有意义：去重保序，避免"证据条数"被重复项稀释。
    refs = list(dict.fromkeys(raw_refs))
    if not refs:
        # 没有证据的草稿不能落库：它无法被核对，却能被确认后展示给学生。
        raise EvaluationError(
            EvaluationErrorCode.EMPTY_EVIDENCE,
            "草稿必须至少引用一条证据（E 编号）",
        )
    bad = evidence.invalid_refs(catalog, refs)
    now = _utc_now()
    evaluation_id = str(uuid.uuid4())

    if bad:
        row = store.insert_evaluation(
            conn,
            evaluation_id=evaluation_id,
            turn_id=turn_id,
            state=EvaluationState.INVALIDATED,
            source=EvaluationSource.AI,
            score=None,
            comment=None,
            feedback=None,
            evidence_refs=refs,
            invalidated_reason=INVALIDATED_REASON_INVALID_REF,
            created_by=teacher_id,
            created_at=now,
        )
        append_event_in_txn(
            conn,
            turn_id,
            TurnEvent.EVALUATION_INVALIDATED,
            {
                "evaluation_id": evaluation_id,
                "reason": INVALIDATED_REASON_INVALID_REF,
                "invalid_refs": bad,
                "breaker_state": "OPEN",
            },
        )
        tripped = breaker.record_failure(conn, class_id, hard_forgery=True)
        return EvaluationDraftOutcome(
            evaluation=row, breaker=tripped, invalid_refs=bad
        )

    done, total, pending = _step_progress(conn, turn_id)
    draft_score = score if score is not None else (
        0 if total == 0 else round(done * 100 / total)
    )
    row = store.insert_evaluation(
        conn,
        evaluation_id=evaluation_id,
        turn_id=turn_id,
        state=EvaluationState.DRAFT,
        source=EvaluationSource.AI,
        score=draft_score,
        comment=comment or _default_comment(refs, done, total),
        feedback=feedback or _default_feedback(done, total, pending),
        evidence_refs=refs,
        invalidated_reason=None,
        created_by=teacher_id,
        created_at=now,
    )
    return EvaluationDraftOutcome(
        evaluation=row, breaker=breaker.record_success(conn, class_id)
    )


def confirm(
    conn: sqlite3.Connection,
    *,
    evaluation_id: str,
    teacher_id: str,
    score: int,
    comment: str | None,
    feedback: str | None,
) -> EvaluationRow:
    row = store.get_for_teacher(conn, evaluation_id, teacher_id)
    if row is None:
        raise EvaluationError(
            EvaluationErrorCode.EVALUATION_NOT_FOUND,
            f"evaluation {evaluation_id} not found",
        )
    if row.state is not EvaluationState.DRAFT:
        raise EvaluationError(
            EvaluationErrorCode.EVALUATION_NOT_DRAFT,
            f"evaluation is {row.state}, only draft can be confirmed",
        )
    return store.confirm_evaluation(
        conn,
        evaluation_id,
        score=score,
        comment=comment,
        feedback=feedback,
        confirmed_by=teacher_id,
        confirmed_at=_utc_now(),
    )


def get_for_teacher(
    conn: sqlite3.Connection, evaluation_id: str, teacher_id: str
) -> EvaluationRow:
    row = store.get_for_teacher(conn, evaluation_id, teacher_id)
    if row is None or row.state is EvaluationState.INVALIDATED:
        # 熔断作废的草稿不进教师视野（可统计、不可批改）。
        raise EvaluationError(
            EvaluationErrorCode.EVALUATION_NOT_FOUND,
            f"evaluation {evaluation_id} not found",
        )
    return row


def get_for_student(
    conn: sqlite3.Connection, turn_id: str, student_id: str
) -> EvaluationRow:
    row = store.get_visible_for_student(conn, turn_id, student_id)
    if row is None:
        raise EvaluationError(
            EvaluationErrorCode.EVALUATION_NOT_VISIBLE,
            "评分在教师确认前不可见",
        )
    return row
