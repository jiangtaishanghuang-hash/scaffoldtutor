"""证据目录：把回合内的 step / event 编译成 `E<n>` 编号。

模型只能引用这些编号；编号是否成立由本模块回查数据库判定，
因此"编造一个 E99"必然落到 invalid_refs 里，触发熔断。
"""

from __future__ import annotations

import sqlite3

from evaluations.models import EvidenceRef

# 只有这些事件算"过程证据"：材料化事件（STEP_CREATED）只是建图的副产物，
# 不算学生做过什么的证据。
EVIDENCE_EVENT_TYPES: tuple[str, ...] = (
    "STEP_STARTED",
    "STEP_COMPLETED",
    "GATE_RESOLVED",
    "HINT_SHOWN",
)


def build_catalog(conn: sqlite3.Connection, turn_id: str) -> list[EvidenceRef]:
    """按 seq / order_no 的稳定顺序生成证据目录（同一回合可复现同一编号）。

    顺序是「提交物 → 步骤 → 过程事件」：学生自己写的东西最具体，
    批改默认引用目录前几条时才会先引到它。
    """
    refs: list[EvidenceRef] = []
    submission_rows = conn.execute(
        "SELECT submission_id, node_ref, char_count, created_at "
        "FROM submissions WHERE turn_id = ? ORDER BY created_at, submission_id",
        (turn_id,),
    ).fetchall()
    for index, row in enumerate(submission_rows, start=1):
        node = str(row["node_ref"] or "未标注节点")
        refs.append(
            EvidenceRef(
                code=f"E{index}",
                kind="submission",
                ref_id=str(row["submission_id"]),
                label=f"提交物 · {node} · {row['char_count']} 字",
                occurred_at=str(row["created_at"]),
            )
        )

    step_rows = conn.execute(
        "SELECT step_id, node_ref, status, order_no, created_at "
        "FROM steps WHERE turn_id = ? ORDER BY order_no",
        (turn_id,),
    ).fetchall()
    step_start = len(refs)
    for offset, row in enumerate(step_rows, start=1):
        node = str(row["node_ref"] or "未命名节点")
        refs.append(
            EvidenceRef(
                code=f"E{step_start + offset}",
                kind="step",
                ref_id=str(row["step_id"]),
                label=f"{node} · {row['status']}",
                occurred_at=str(row["created_at"]),
            )
        )

    placeholders = ", ".join("?" for _ in EVIDENCE_EVENT_TYPES)
    event_rows = conn.execute(
        "SELECT event_id, type, seq, created_at FROM events "
        f"WHERE turn_id = ? AND type IN ({placeholders}) ORDER BY seq",
        (turn_id, *EVIDENCE_EVENT_TYPES),
    ).fetchall()
    start = len(refs)
    for offset, row in enumerate(event_rows, start=1):
        refs.append(
            EvidenceRef(
                code=f"E{start + offset}",
                kind="event",
                ref_id=str(row["event_id"]),
                label=f"{row['type']} · seq {row['seq']}",
                occurred_at=str(row["created_at"]),
            )
        )
    return refs


def catalog_codes(catalog: list[EvidenceRef]) -> frozenset[str]:
    return frozenset(ref.code for ref in catalog)


def invalid_refs(catalog: list[EvidenceRef], proposed: list[str]) -> list[str]:
    """返回不存在的编号（保持输入顺序、去重），用于一次性报全部坏引用。"""
    known = catalog_codes(catalog)
    seen: list[str] = []
    for code in proposed:
        if code not in known and code not in seen:
            seen.append(code)
    return seen


def resolve_pins(
    conn: sqlite3.Connection,
    turn_id: str,
    pins: list[dict[str, str]],
) -> tuple[list[dict[str, object]], bool]:
    """Resolve immutable evidence identities; never reinterpret legacy E codes."""
    if not pins:
        return [], True

    resolved: list[dict[str, object]] = []
    for pin in pins:
        item: dict[str, object] = dict(pin)
        kind = pin.get("kind")
        ref_id = pin.get("ref_id")
        if kind == "submission" and ref_id:
            row = conn.execute(
                "SELECT content, node_ref, char_count, created_at "
                "FROM submissions WHERE submission_id = ? AND turn_id = ?",
                (ref_id, turn_id),
            ).fetchone()
            if row is not None:
                item.update(
                    content=str(row["content"]),
                    node_ref=None if row["node_ref"] is None else str(row["node_ref"]),
                    char_count=int(row["char_count"]),
                    occurred_at=str(row["created_at"]),
                )
            else:
                item["pin_missing"] = True
        elif kind == "event" and ref_id:
            row = conn.execute(
                "SELECT type, seq, created_at FROM events "
                "WHERE event_id = ? AND turn_id = ?",
                (ref_id, turn_id),
            ).fetchone()
            if row is not None:
                item.update(
                    event_type=str(row["type"]),
                    event_seq=int(row["seq"]),
                    occurred_at=str(row["created_at"]),
                )
            else:
                item["pin_missing"] = True
        # Steps deliberately use the stored display snapshot; their rows can be
        # replaced during a safe plan rebuild.
        resolved.append(item)
    return resolved, False
