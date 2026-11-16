"""知识库可见范围装配：全仓唯一的权限片段出口。

把「谁能看见哪些库」编译成一段 SQL 片段加位置参数，供仓储层拼接。
片段只依赖 ``kb_library_scopes``（权限唯一事实来源），不读
``kb_cards.scope`` 这类冗余快照列。
"""

from __future__ import annotations

import hashlib

from api.auth.models import Principal, Role, ScopeClause
from api.kb import errors

STUDENT_FRAGMENT = (
    "EXISTS (SELECT 1 FROM kb_library_scopes s "
    "WHERE s.kb_id = c.kb_id AND s.class_id = ?)"
)
TEACHER_FRAGMENT = (
    "EXISTS (SELECT 1 FROM kb_library_scopes s "
    "JOIN classes cl ON cl.class_id = s.class_id "
    "WHERE s.kb_id = c.kb_id AND cl.teacher_id = ?)"
)
EMPTY_FRAGMENT = "1 = 0"


def empty_scope() -> ScopeClause:
    """空范围：表示「无任何可见知识」，调用方不得特判跳过。"""
    return ScopeClause(EMPTY_FRAGMENT, ())


def kb_scope(principal: Principal) -> ScopeClause:
    """按主体角色产出可见范围片段；无法确定范围时拒绝而不是放宽。"""
    if principal.role == Role.STUDENT:
        class_id = (principal.class_id or "").strip()
        if not class_id:
            # 6.3 第 5 条：不可静默收窄，学生缺班级直接拒绝。
            raise errors.validation_error("student class scope is missing")
        return ScopeClause(STUDENT_FRAGMENT, (class_id,))
    if principal.role == Role.TEACHER:
        user_id = (principal.user_id or "").strip()
        if not user_id:
            raise errors.validation_error("teacher identity is missing")
        return ScopeClause(TEACHER_FRAGMENT, (user_id,))
    raise errors.auth_required()


def scope_digest(principal: Principal) -> str:
    """范围摘要：同一主体稳定可复现，范围不同则摘要不同。"""
    clause = kb_scope(principal)
    raw = "|".join(
        (
            principal.role.value,
            principal.user_id,
            clause.sql_fragment,
            *clause.params,
        )
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


__all__ = [
    "STUDENT_FRAGMENT",
    "TEACHER_FRAGMENT",
    "EMPTY_FRAGMENT",
    "empty_scope",
    "kb_scope",
    "scope_digest",
]
