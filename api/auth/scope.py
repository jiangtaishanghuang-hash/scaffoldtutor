from __future__ import annotations

from api.auth.errors import auth_required, role_forbidden
from api.auth.models import Principal, Role, ScopeClause

_TEACHER_TURN_SCOPE = (
    "EXISTS (SELECT 1 FROM accounts s JOIN classes c ON c.class_id = s.class_id "
    "WHERE s.user_id = {alias}.student_id AND s.role = 'student' "
    "AND c.teacher_id = ?)"
)


def turn_scope(principal: Principal, *, turn_alias: str = "t") -> ScopeClause:
    if principal.role == Role.STUDENT:
        return ScopeClause(
            f"{turn_alias}.student_id = ?", (principal.user_id,)
        )
    if principal.role == Role.TEACHER:
        return ScopeClause(
            _TEACHER_TURN_SCOPE.format(alias=turn_alias),
            (principal.user_id,),
        )
    raise auth_required()


def class_scope(
    principal: Principal, class_id: str, *, class_alias: str = "c"
) -> ScopeClause:
    if principal.role != Role.TEACHER:
        raise role_forbidden()
    return ScopeClause(
        f"{class_alias}.class_id = ? AND {class_alias}.teacher_id = ?",
        (class_id, principal.user_id),
    )