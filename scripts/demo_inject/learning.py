from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import timedelta

from .common import NODES, Student, iso, now_utc, teacher_for_class


def _plan(student: Student, turn_id: str, nodes: list[tuple[str, str]]) -> dict:
    return {
        "plan_id": f"inj-plan-{turn_id}",
        "plan_version": 1,
        "student_id": student.user_id,
        "nodes": [
            {"node_id": f"n{i}", "node_ref": ref, "title": title}
            for i, (ref, title) in enumerate(nodes, start=1)
        ],
        "dependencies": [
            {"from_node": f"n{i}", "to_node": f"n{i + 1}"}
            for i in range(1, len(nodes))
        ],
    }


def _event(
    conn: sqlite3.Connection,
    turn_id: str,
    seq: int,
    type_: str,
    payload: dict,
    when,
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO events "
        "(event_id, turn_id, type, payload, seq, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            f"inj-ev-{turn_id}-{seq}",
            turn_id,
            type_,
            json.dumps(payload, ensure_ascii=False),
            seq,
            iso(when),
        ),
    )


def _create_turn(
    conn: sqlite3.Connection,
    student: Student,
    *,
    suffix: str,
    topic: str,
    status: str,
    statuses: list[str],
    created,
    hints: dict[int, int] | None = None,
    with_eval: bool = False,
) -> tuple[str, int]:
    turn_id = f"inj-turn-{student.user_id}-{suffix}"
    teacher = teacher_for_class(student.class_id)
    nodes = list(NODES[: len(statuses)])
    plan = _plan(student, turn_id, nodes)
    seq = 0

    def evt(type_: str, payload: dict, when) -> None:
        nonlocal seq
        seq += 1
        _event(conn, turn_id, seq, type_, payload, when)

    conn.execute(
        "INSERT OR REPLACE INTO turns "
        "(turn_id, student_id, topic, status, seq, plan_version, require_plan_approval, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 0, NULL, 0, ?, ?)",
        (turn_id, student.user_id, topic, status, iso(created), iso(created)),
    )
    evt("TURN_CREATED", {"topic": topic}, created)
    if statuses:
        evt("PLAN_VALIDATED", {"plan_version": 1}, created + timedelta(minutes=1))
        conn.execute(
            "INSERT OR REPLACE INTO plan_versions "
            "(version_id, turn_id, version, status, source, plan_content, content_state, "
            " reason, created_by, created_at, applied_at, superseded_by, rebased_from) "
            "VALUES (?, ?, 1, 'applied', 'initial', ?, 'complete', NULL, ?, ?, ?, NULL, NULL)",
            (
                f"inj-pv-{turn_id}-1",
                turn_id,
                json.dumps(plan, ensure_ascii=False, sort_keys=True),
                teacher,
                iso(created),
                iso(created + timedelta(minutes=1)),
            ),
        )

    step_rows: list[tuple[str, str, int]] = []
    for i, (node_ref, _title) in enumerate(nodes, start=1):
        step_id = f"inj-step-{turn_id}-{i}"
        step_status = statuses[i - 1]
        step_rows.append((step_id, node_ref, i))
        conn.execute(
            "INSERT OR REPLACE INTO steps "
            "(step_id, turn_id, node_ref, status, order_no, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (step_id, turn_id, node_ref, step_status, i, iso(created + timedelta(minutes=2))),
        )
        evt("STEP_CREATED", {"order_no": i, "node_ref": node_ref}, created + timedelta(minutes=2))
        if step_status in ("RUNNING", "DONE"):
            evt("STEP_STARTED", {"order_no": i, "node_ref": node_ref}, created + timedelta(minutes=3 + i))
        if step_status == "DONE":
            evt("STEP_COMPLETED", {"order_no": i, "node_ref": node_ref}, created + timedelta(minutes=6 + i))

    # 卡点提示：热力图按 HINT_SHOWN 的 node_ref/order_no 聚合
    for order_no, count in (hints or {}).items():
        node_ref = nodes[order_no - 1][0]
        for k in range(count):
            evt(
                "HINT_SHOWN",
                {
                    "order_no": order_no,
                    "node_ref": node_ref,
                    "hint_level": (k % 3) + 1,
                },
                created + timedelta(minutes=10 + order_no * 3 + k),
            )

    # 学生提交物：只给 DONE 的前 2-3 步，便于评价引用证据
    done_orders = [i for i, st in enumerate(statuses, start=1) if st == "DONE"]
    for order_no in done_orders[:2]:
        node_ref = nodes[order_no - 1][0]
        content = (
            f"我对「{dict(NODES)[node_ref]}」的理解：先把条件写成式子，再画图/配方，"
            f"最后用顶点或交点检查。第 {order_no} 步的草稿。"
        )
        sid = f"inj-sub-{turn_id}-{order_no}"
        conn.execute(
            "INSERT OR REPLACE INTO submissions "
            "(submission_id, turn_id, student_id, node_ref, content, content_sha256, char_count, created_at, supersedes_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)",
            (
                sid,
                turn_id,
                student.user_id,
                node_ref,
                content,
                hashlib.sha256(content.encode("utf-8")).hexdigest(),
                len(content),
                iso(created + timedelta(minutes=20 + order_no)),
            ),
        )
        evt(
            "WORK_SUBMITTED",
            {"submission_id": sid, "node_ref": node_ref, "order_no": order_no},
            created + timedelta(minutes=20 + order_no),
        )

    if with_eval and status == "DONE":
        score = 78 + (student.index % 15)
        conn.execute(
            "INSERT OR REPLACE INTO evaluations "
            "(evaluation_id, turn_id, state, source, score, comment, feedback, evidence_refs, "
            " evidence_pins, invalidated_reason, ai_score, degraded, degrade_reason, "
            " evidence_hit_rate, created_by, created_at, updated_at, confirmed_by, confirmed_at) "
            "VALUES (?, ?, 'confirmed', 'teacher', ?, ?, ?, ?, '[]', NULL, ?, 0, NULL, 0.8, ?, ?, ?, ?, ?)",
            (
                f"inj-eval-{turn_id}",
                turn_id,
                score,
                "能按步骤完成，配方与顶点判断基本正确。",
                "下一步：把最值问题和实际情境连起来，再练一道应用题。",
                json.dumps(["E1", "E2"], ensure_ascii=False),
                max(0, score - 6),
                teacher,
                iso(created + timedelta(hours=2)),
                iso(created + timedelta(hours=2)),
                teacher,
                iso(created + timedelta(hours=2)),
            ),
        )

    conn.execute(
        "UPDATE turns SET status = ?, seq = ?, plan_version = ?, updated_at = ? WHERE turn_id = ?",
        (
            status,
            seq,
            1 if statuses else None,
            iso(created + timedelta(minutes=30)),
            turn_id,
        ),
    )
    return turn_id, seq


def seed_learning(conn: sqlite3.Connection, students: list[Student]) -> dict[str, int]:
    created = {"turns": 0, "steps": 0, "events": 0, "submissions": 0, "evaluations": 0}
    base = now_utc()
    for s in students:
        # 已完成的回合：教师端有已确认评价
        done_at = base - timedelta(days=3 + (s.index % 5), hours=s.index % 6)
        _create_turn(
            conn,
            s,
            suffix="done",
            topic="二次函数：图像、顶点与最值",
            status="DONE",
            statuses=["DONE"] * 5,
            created=done_at,
            hints={2: 1 + (s.index % 2), 3: 1},
            with_eval=True,
        )
        # 进行中的回合：热力图主要分布在这里
        running_at = base - timedelta(hours=2 + (s.index % 8))
        _create_turn(
            conn,
            s,
            suffix="running",
            topic="二次函数：从图像到应用题",
            status="RUNNING",
            statuses=["DONE", "DONE", "RUNNING", "PENDING", "PENDING"],
            created=running_at,
            hints={2: 2 + (s.index % 4), 3: 1 + (s.index % 3), 4: s.index % 2},
        )
        # 部分学生有 READY 回合，班级管理里能看到待开始
        if s.index % 3 == 1:
            ready_at = base - timedelta(days=1, hours=s.index % 5)
            _create_turn(
                conn,
                s,
                suffix="ready",
                topic="二次函数：最值专项",
                status="READY",
                statuses=["PENDING"] * 5,
                created=ready_at,
            )

    # 统计实际行数，便于 CLI 输出
    for key, table in (
        ("steps", "steps"),
        ("events", "events"),
        ("submissions", "submissions"),
        ("evaluations", "evaluations"),
    ):
        created[key] = int(
            conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE "
                + ("turn_id LIKE 'inj-turn-%'" if table != "evaluations" else "turn_id LIKE 'inj-turn-%'")
            ).fetchone()[0]
        )
    created["turns"] = int(
        conn.execute("SELECT COUNT(*) FROM turns WHERE turn_id LIKE 'inj-turn-%'").fetchone()[0]
    )
    return created


def seed_heatmap_boost(conn: sqlite3.Connection, students: list[Student]) -> int:
    """给每个班补一条热力分布回合，确保教师端一眼能看到高低差。"""
    base = now_utc() - timedelta(days=1)
    added = 0
    by_class: dict[str, list[Student]] = {}
    for s in students:
        by_class.setdefault(s.class_id, []).append(s)
    for class_id, group in by_class.items():
        for pos, s in enumerate(group):
            # 只用 4 个节点，热力集中在 kp-2.2 / kp-2.3
            nodes = list(NODES[:4])
            turn_id = f"inj-turn-{s.user_id}-heat"
            if conn.execute("SELECT 1 FROM turns WHERE turn_id = ?", (turn_id,)).fetchone():
                continue
            created = base - timedelta(hours=pos)
            seq = 0

            def evt(type_: str, payload: dict, when) -> None:
                nonlocal seq
                seq += 1
                _event(conn, turn_id, seq, type_, payload, when)

            conn.execute(
                "INSERT INTO turns (turn_id, student_id, topic, status, seq, plan_version, "
                "require_plan_approval, created_at, updated_at) "
                "VALUES (?, ?, ?, 'RUNNING', 0, 1, 0, ?, ?)",
                (turn_id, s.user_id, "二次函数：卡点热力演示", iso(created), iso(created)),
            )
            teacher = teacher_for_class(s.class_id)
            plan = _plan(s, turn_id, nodes)
            conn.execute(
                "INSERT INTO plan_versions "
                "(version_id, turn_id, version, status, source, plan_content, content_state, "
                " reason, created_by, created_at, applied_at, superseded_by, rebased_from) "
                "VALUES (?, ?, 1, 'applied', 'initial', ?, 'complete', NULL, ?, ?, ?, NULL, NULL)",
                (
                    f"inj-pv-{turn_id}-1",
                    turn_id,
                    json.dumps(plan, ensure_ascii=False, sort_keys=True),
                    teacher,
                    iso(created),
                    iso(created),
                ),
            )
            evt("TURN_CREATED", {"topic": "二次函数：卡点热力演示"}, created)
            evt("PLAN_VALIDATED", {"plan_version": 1}, created + timedelta(minutes=1))
            for i, (ref, _title) in enumerate(nodes, start=1):
                status = "DONE" if i <= pos % 3 else ("RUNNING" if i == pos % 3 + 1 else "PENDING")
                conn.execute(
                    "INSERT INTO steps (step_id, turn_id, node_ref, status, order_no, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (f"inj-step-{turn_id}-{i}", turn_id, ref, status, i, iso(created + timedelta(minutes=2))),
                )
                evt("STEP_CREATED", {"order_no": i, "node_ref": ref}, created + timedelta(minutes=2))
                if status in ("RUNNING", "DONE"):
                    evt("STEP_STARTED", {"order_no": i, "node_ref": ref}, created + timedelta(minutes=4))
                if status == "DONE":
                    evt("STEP_COMPLETED", {"order_no": i, "node_ref": ref}, created + timedelta(minutes=6))
                # 热力：kp-2.2 最高，kp-2.3 次之
                heat = {1: 0, 2: 2 + (s.index % 4), 3: 1 + (s.index % 3), 4: s.index % 2}[i]
                for k in range(heat):
                    evt(
                        "HINT_SHOWN",
                        {"order_no": i, "node_ref": ref, "hint_level": (k % 3) + 1},
                        created + timedelta(minutes=8 + i * 2 + k),
                    )
            conn.execute(
                "UPDATE turns SET seq = ?, updated_at = ? WHERE turn_id = ?",
                (seq, iso(created + timedelta(minutes=30)), turn_id),
            )
            added += 1
    return added
