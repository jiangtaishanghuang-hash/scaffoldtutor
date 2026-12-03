"""知识地图的读写：只算布局、只读状态，不写任何表。"""

from __future__ import annotations

import sqlite3

from assessments import rules as rules_module
from pathplan.map import KnowledgeMap, build_map
from pathplan.service import _class_turn, _owned_turn
from progress import service as progress_service


def load_map(
    conn: sqlite3.Connection, *, turn_id: str, actor_id: str, is_student: bool
) -> KnowledgeMap:
    """学生看自己的回合，教师看本班回合；越权与不存在同码 404。"""
    if is_student:
        _owned_turn(conn, turn_id, actor_id)
    else:
        _class_turn(conn, turn_id, actor_id)

    summary = progress_service.summarize(conn, turn_id)
    rules = rules_module.load_rules()
    return build_map(summary, rules)
