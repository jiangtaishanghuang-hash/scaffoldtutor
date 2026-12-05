"""提示阶梯与闸门的应用服务（T12）。

时序（学生视角）：

1. 第 1 次求提示 → 方向级提示，事件 `HINT_SHOWN(level=1)`；
2. 第 2 次求提示 → 定位级提示，事件 `HINT_SHOWN(level=2)`，**同时**建闸门
   （`gates` 行 + `GATE_CREATED`）；
3. 闸门未提交时再求提示 → `HINT_GATE_PENDING`（409），这是"两次必进闸门"的落地；
4. 提交思考 → 闸门标记 SUBMITTED（只存 sha256，不存原文）；
5. 之后才放行第 3 级（线索级）提示。

被安全闸拦下的候选不会直出：改发 fallback，并留 `HINT_REJECTED`。
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone

from api.preferences_service import get_preferences
from gate.enums import GATE_AFTER_LEVEL, MAX_HINT_LEVEL, GateState, HintErrorCode
from gate.errors import HintError
from gate.generator import generate_hint
from gate.hints import hint_for_level, load_hint_material
from gate.models import GateSubmission, GateView, HintOutcome
from gate.safety import guarded_hint
from models import TurnStatus
from scheduler.enums import StepStatus, TurnEvent
from scheduler.events import append_event_in_txn

logger = logging.getLogger(__name__)

MIN_REFLECTION_CHARS = 10
MAX_REFLECTION_CHARS = 500


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _turn_row(
    conn: sqlite3.Connection, turn_id: str, student_id: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT turn_id, student_id, status, topic FROM turns "
        "WHERE turn_id = ? AND student_id = ?",
        (turn_id, student_id),
    ).fetchone()


def _count_events(
    conn: sqlite3.Connection, turn_id: str, event: TurnEvent
) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE turn_id = ? AND type = ?",
        (turn_id, str(event)),
    ).fetchone()
    return int(row["n"]) if row is not None else 0


def _current_order_no(conn: sqlite3.Connection, turn_id: str) -> int:
    """提示挂在"当前进行中的步骤"上；找不到就落到 1（载荷要求 >= 1）。"""
    row = conn.execute(
        "SELECT order_no FROM steps WHERE turn_id = ? AND status = ? "
        "ORDER BY order_no ASC LIMIT 1",
        (turn_id, StepStatus.RUNNING.value),
    ).fetchone()
    return int(row["order_no"]) if row is not None else 1


def _checklist_payload(checklist: tuple[str, ...]) -> str:
    return json.dumps({"checklist": list(checklist)}, ensure_ascii=False)


def request_hint(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    student_id: str,
    node_ref: str | None = None,
) -> HintOutcome:
    """取下一级提示；第 2 级之后建闸门，未提交则拒绝继续。"""
    try:
        row = _turn_row(conn, turn_id, student_id)
        if row is None:
            raise HintError(HintErrorCode.TURN_NOT_FOUND, "回合不存在")

        status = str(row["status"])
        if status != TurnStatus.RUNNING.value:
            raise HintError(
                HintErrorCode.TURN_NOT_RUNNING,
                f"当前状态（{status}）不能获取提示，请先开始一个步骤",
            )

        pending = conn.execute(
            "SELECT gate_id FROM gates WHERE turn_id = ? AND submitted_at IS NULL "
            "ORDER BY rowid DESC LIMIT 1",
            (turn_id,),
        ).fetchone()
        if pending is not None:
            gate_id = str(pending["gate_id"])
            raise HintError(
                HintErrorCode.HINT_GATE_PENDING,
                "两次提示后需先提交你的思考，闸门放行后才能继续",
                gate_id=gate_id,
            )

        shown = _count_events(conn, turn_id, TurnEvent.HINT_SHOWN)
        if shown >= MAX_HINT_LEVEL:
            raise HintError(HintErrorCode.HINTS_EXHAUSTED, "本回合提示已用完")

        level = shown + 1
        material = load_hint_material()
        preferences = get_preferences(conn, student_id)
        order_no = _current_order_no(conn, turn_id)
        # 模型只负责措辞：没配模型/调用失败都回落静态文案，安全闸照跑。
        generated = generate_hint(
            topic=str(row["topic"]) if "topic" in row.keys() else None,
            node_ref=node_ref,
            level=level,
            material=material,
            explanation_style=preferences.explanation_style,
        )
        candidate = generated if generated is not None else hint_for_level(material, level)
        guarded = guarded_hint(candidate, material.fallback_hint)

        if guarded.rejected_reason is not None:
            append_event_in_txn(
                conn,
                turn_id,
                TurnEvent.HINT_REJECTED,
                {
                    "level": level,
                    "reason_code": guarded.rejected_reason,
                    "gate": guarded.rejected_gate or "shape",
                },
            )

        append_event_in_txn(
            conn,
            turn_id,
            TurnEvent.HINT_SHOWN,
            {"level": level, "order_no": order_no, "node_ref": node_ref},
        )

        gate_view: GateView | None = None
        if level == GATE_AFTER_LEVEL:
            gate_id = str(uuid.uuid4())
            created_at = _utc_now()
            conn.execute(
                "INSERT INTO gates "
                "(gate_id, turn_id, state, submitted_at, payload_ref, order_no) "
                "VALUES (?, ?, ?, NULL, ?, ?)",
                (
                    gate_id,
                    turn_id,
                    GateState.PENDING.value,
                    _checklist_payload(material.gate_after_hints),
                    order_no,
                ),
            )
            append_event_in_txn(
                conn,
                turn_id,
                TurnEvent.GATE_CREATED,
                {"order_no": order_no, "gate_id": gate_id},
            )
            gate_view = GateView(
                gate_id=gate_id,
                checklist=material.gate_after_hints,
                created_at=created_at,
            )

        return HintOutcome(
            level=level,
            text=guarded.text,
            hints_remaining=MAX_HINT_LEVEL - level,
            fallback_used=guarded.fallback_used,
            rejected_reason=guarded.rejected_reason,
            gate=gate_view,
        )
    except sqlite3.Error as exc:
        logger.warning("hint storage failure: %s", exc)
        raise HintError(
            HintErrorCode.STORAGE_UNAVAILABLE, "提示服务暂不可用"
        ) from exc


def submit_reflection(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    student_id: str,
    gate_id: str,
    reflection: str,
) -> GateSubmission:
    """提交闸门思考：只存摘要，不存原文。"""
    try:
        row = _turn_row(conn, turn_id, student_id)
        if row is None:
            raise HintError(HintErrorCode.TURN_NOT_FOUND, "回合不存在")

        gate = conn.execute(
            "SELECT gate_id, submitted_at FROM gates "
            "WHERE gate_id = ? AND turn_id = ?",
            (gate_id, turn_id),
        ).fetchone()
        if gate is None:
            raise HintError(HintErrorCode.GATE_NOT_FOUND, "闸门不存在")

        text = reflection.strip()
        if len(text) < MIN_REFLECTION_CHARS:
            raise HintError(
                HintErrorCode.REFLECTION_TOO_SHORT,
                f"思考至少 {MIN_REFLECTION_CHARS} 字，写清你试过什么、卡在哪里",
            )
        if len(text) > MAX_REFLECTION_CHARS:
            raise HintError(
                HintErrorCode.REFLECTION_TOO_LONG,
                f"思考最多 {MAX_REFLECTION_CHARS} 字",
            )

        submitted_at = _utc_now()
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        cursor = conn.execute(
            "UPDATE gates SET state = ?, submitted_at = ?, payload_ref = ? "
            "WHERE gate_id = ? AND submitted_at IS NULL",
            (
                GateState.SUBMITTED.value,
                submitted_at,
                json.dumps({"reflection_sha256": digest}, ensure_ascii=False),
                gate_id,
            ),
        )
        if cursor.rowcount != 1:
            raise HintError(
                HintErrorCode.GATE_ALREADY_SUBMITTED, "该闸门已提交过思考"
            )

        return GateSubmission(
            gate_id=gate_id,
            state=GateState.SUBMITTED.value,
            submitted_at=submitted_at,
            next_hint_level=MAX_HINT_LEVEL,
        )
    except sqlite3.Error as exc:
        logger.warning("gate storage failure: %s", exc)
        raise HintError(
            HintErrorCode.STORAGE_UNAVAILABLE, "闸门服务暂不可用"
        ) from exc
