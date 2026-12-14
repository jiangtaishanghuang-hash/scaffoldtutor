from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

from evaluations import breaker, evidence, rules, store
from evaluations.enums import (
    DegradeReason,
    EvaluationErrorCode,
    EvaluationSource,
    EvaluationState,
)
from evaluations.errors import EvaluationError
from evaluations.models import BreakerRow, EvaluationDraftOutcome, EvaluationRow
from evaluations.models import EvidenceRef
from evaluations.model_draft import ModelDraft
from scheduler.enums import TurnEvent
from scheduler.events import append_event_in_txn

INVALIDATED_REASON_INVALID_REF = "evidence_ref_not_found"
INVALIDATED_REASON_TEACHER_REJECTED = "teacher_rejected"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _evidence_pins(
    catalog: list[EvidenceRef], refs: list[str]
) -> list[dict[str, str]]:
    """Freeze the identity and display snapshot behind the current E codes."""
    by_code = {item.code: item for item in catalog}
    pins: list[dict[str, str]] = []
    for code in refs:
        item = by_code.get(code)
        if item is None:
            continue
        pins.append(
            {
                "code": item.code,
                "kind": item.kind,
                "ref_id": item.ref_id,
                "label": item.label,
                "occurred_at": item.occurred_at,
            }
        )
    return pins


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


def _degraded(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    teacher_id: str,
    reason: DegradeReason,
    breaker_row: BreakerRow | None,
    refs: list[str] | None,
    evidence_pins: list[dict[str, str]] | None = None,
    invalid_refs: list[str] | None = None,
) -> EvaluationDraftOutcome:
    """落一条降级草稿：评分留空、原因必填、不碰熔断计数器。

    规格 5.2.1.3：规则自己也没结论时，仍要落草稿（材料不足/待人工）。
    规格 5.2.1.4：写入失败由调用方回滚并返回 503，计数不受影响。
    """
    rule = rules.rule_draft(conn, turn_id)
    effective_reason = reason
    if rule.material_insufficient and reason is not DegradeReason.EVIDENCE_INVALID:
        effective_reason = DegradeReason.MATERIAL_INSUFFICIENT
    row = store.insert_evaluation(
        conn,
        evaluation_id=str(uuid.uuid4()),
        turn_id=turn_id,
        state=EvaluationState.DRAFT,
        source=EvaluationSource.AI,
        score=None,
        comment=rule.comment,
        feedback=rule.feedback,
        evidence_refs=list(refs or []),
        evidence_pins=evidence_pins,
        invalidated_reason=None,
        created_by=teacher_id,
        created_at=_utc_now(),
        degraded=True,
        degrade_reason=str(effective_reason),
        evidence_hit_rate=None,
    )
    return EvaluationDraftOutcome(
        evaluation=row,
        breaker=breaker_row,
        invalid_refs=list(invalid_refs or []),
    )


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
    model_draft: ModelDraft | None = None,
) -> EvaluationDraftOutcome:
    """生成一份草稿；三条路径见规格 5.2 / 5.3。

    - 熔断 OPEN 或状态不可读 → 降级草稿（规则预批改、评分留空），不碰计数器；
    - 引用被伪造 → 先落 invalidated 审计记录 + 开断，再给降级草稿（批改不停止）；
    - 否则 → 正式草稿。

    调用方负责事务（BEGIN IMMEDIATE / COMMIT），本函数不做提交，
    保证"草稿落库 + 事件落库 + 熔断计数"三者原子。
    """
    _scoped_turn(conn, turn_id, class_id)
    scope_id = breaker.scope_for(class_id, teacher_id)

    try:
        current: BreakerRow | None = breaker.refresh(conn, scope_id)
        blocked = current is not None and str(current.state) == "OPEN"
        unreadable = False
    except sqlite3.Error:
        # 状态不可读按规格 5.3.10 处理：禁止调用模型，直接走降级。
        current = None
        blocked = False
        unreadable = True

    if blocked or unreadable:
        return _degraded(
            conn,
            turn_id=turn_id,
            teacher_id=teacher_id,
            reason=(
                DegradeReason.BREAKER_UNREADABLE
                if unreadable
                else DegradeReason.BREAKER_OPEN
            ),
            breaker_row=current,
            refs=None,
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

    if bad:
        valid_pins = _evidence_pins(catalog, [code for code in refs if code not in bad])
        evaluation_id = str(uuid.uuid4())
        store.insert_evaluation(
            conn,
            evaluation_id=evaluation_id,
            turn_id=turn_id,
            state=EvaluationState.INVALIDATED,
            source=EvaluationSource.AI,
            score=None,
            comment=None,
            feedback=None,
            evidence_refs=refs,
            evidence_pins=valid_pins,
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
        tripped = breaker.record_failure(
            conn, scope_id, hard_forgery=True, weight=len(bad)
        )
        # 批改不停止：作废的是这一份含假引用的结论，不是这个学生的批改。
        good_refs = [code for code in refs if code not in bad]
        return _degraded(
            conn,
            turn_id=turn_id,
            teacher_id=teacher_id,
            reason=DegradeReason.EVIDENCE_INVALID,
            breaker_row=tripped,
            refs=good_refs,
            evidence_pins=valid_pins,
            invalid_refs=bad,
        )

    done, total, pending = _step_progress(conn, turn_id)
    model = model_draft if model_draft is not None and model_draft.refs == refs else None
    draft_score = score if score is not None else (
        0 if total == 0 else round(done * 100 / total)
    )
    if model is not None and score is None:
        draft_score = model.score
    draft_comment = comment or (model.comment if model is not None else _default_comment(refs, done, total))
    draft_feedback = feedback or (model.feedback if model is not None else _default_feedback(done, total, pending))
    row = store.insert_evaluation(
        conn,
        evaluation_id=str(uuid.uuid4()),
        turn_id=turn_id,
        state=EvaluationState.DRAFT,
        source=EvaluationSource.AI,
        score=draft_score,
        comment=draft_comment,
        feedback=draft_feedback,
        evidence_refs=refs,
        evidence_pins=_evidence_pins(catalog, refs),
        invalidated_reason=None,
        created_by=teacher_id,
        created_at=now,
        evidence_hit_rate=1.0,
        # B4：把 AI 起草分固化下来；终审覆盖 score 但不覆盖它，差异率才可复算。
        ai_score=draft_score,
    )
    return EvaluationDraftOutcome(
        evaluation=row, breaker=breaker.refresh(conn, scope_id)
    )


def reject(
    conn: sqlite3.Connection,
    *,
    evaluation_id: str,
    teacher_id: str,
    reason: str,
) -> EvaluationDraftOutcome:
    """教师驳回 AI 草稿：作废这一份，并计入熔断的"组织性失败"样本。

    与"伪造引用"不同，驳回不是硬条件——它走比例口径（窗口内失败率 ≥ 50%
    且样本 ≥ 2 才开闸）。这条路径让比例分支真正可达：连续被驳回两次的班级
    会进入 OPEN，随后走降级批改 + 人工终审，而不是无限重试。
    """
    row = store.get_for_teacher(conn, evaluation_id, teacher_id)
    if row is None:
        raise EvaluationError(
            EvaluationErrorCode.EVALUATION_NOT_FOUND,
            f"evaluation {evaluation_id} not found",
        )
    if str(row.state) != "draft":
        raise EvaluationError(
            EvaluationErrorCode.EVALUATION_NOT_DRAFT,
            f"evaluation {evaluation_id} is {row.state}, only draft can be rejected",
        )
    class_id = store.class_of_evaluation(conn, evaluation_id) or ""
    scope_id = breaker.scope_for(class_id, teacher_id)
    updated = store.reject_evaluation(
        conn,
        evaluation_id,
        reason=INVALIDATED_REASON_TEACHER_REJECTED,
        note=reason.strip() or None,
        rejected_at=_utc_now(),
    )
    tripped = breaker.record_failure(conn, scope_id, hard_forgery=False)
    append_event_in_txn(
        conn,
        updated.turn_id,
        TurnEvent.EVALUATION_INVALIDATED,
        {
            "evaluation_id": evaluation_id,
            "reason": INVALIDATED_REASON_TEACHER_REJECTED,
            "invalid_refs": [],
            "breaker_state": str(tripped.state),
        },
    )
    return EvaluationDraftOutcome(
        evaluation=updated, breaker=tripped, invalid_refs=[]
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
    confirmed = store.confirm_evaluation(
        conn,
        evaluation_id,
        score=score,
        comment=comment,
        feedback=feedback,
        confirmed_by=teacher_id,
        confirmed_at=_utc_now(),
    )
    # 熔断样本以"教师的最终判断"为准：确认算一次成功，驳回算一次失败。
    # 草稿本身不计数，否则同一份草稿会被成功与失败各记一次。
    class_id = store.class_of_evaluation(conn, evaluation_id) or ""
    breaker.record_success(conn, breaker.scope_for(class_id, teacher_id))
    return confirmed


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
