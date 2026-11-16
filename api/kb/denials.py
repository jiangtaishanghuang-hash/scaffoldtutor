"""越权留痕：返回响应前落一条持久化记录，失败只记日志不改响应。

留痕是独立事务（单条 INSERT，autocommit），不参与业务事务；
不存在任何"关闭留痕"的开关。
"""

from __future__ import annotations

import logging
import sqlite3
import uuid
from datetime import datetime, timezone

from api.db import get_connection
from api.auth.models import Principal
from api.kb.constants import (
    KB_DENIAL_EVENT_TYPE,
    KB_DENIAL_REASON_VALUES,
    KB_TARGET_KINDS,
)

logger = logging.getLogger("api.kb.denials")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_denied(
    principal: Principal,
    *,
    target_kind: str,
    target_id: str,
    reason: str,
    entry: str,
    conn: sqlite3.Connection | None = None,
) -> str | None:
    """写一条越权留痕；成功返回 event_id，失败返回 None 并记错误日志。

    参数 ``conn`` 仅用于测试注入故障连接，生产路径一律自建独立连接。
    """
    if target_kind not in KB_TARGET_KINDS:
        raise ValueError(f"unexpected target_kind: {target_kind}")
    if reason not in KB_DENIAL_REASON_VALUES:
        raise ValueError(f"unexpected denial reason: {reason}")

    event_id = uuid.uuid4().hex
    created_at = _now()
    owned = conn is None
    connection = conn if conn is not None else get_connection()
    try:
        connection.execute(
            "INSERT INTO kb_denied_events "
            "(event_id, event_type, subject_id, subject_role, target_kind, "
            " target_id, reason, entry, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event_id,
                KB_DENIAL_EVENT_TYPE,
                principal.user_id,
                principal.role.value,
                target_kind,
                target_id,
                reason,
                entry,
                created_at,
            ),
        )
        connection.commit()
        return event_id
    except sqlite3.Error:
        logger.error(
            "kb denial record failed: entry=%s reason=%s subject_id=%s",
            entry,
            reason,
            principal.user_id,
        )
        return None
    finally:
        if owned:
            connection.close()


__all__ = ["record_denied"]
