from __future__ import annotations

from fastapi import Depends, Request

from api.auth import store
from api.auth.audit import log_auth_event
from api.auth.errors import auth_required, role_forbidden
from api.auth.models import Principal, Role
from api.auth.tokens import SESSION_COOKIE_NAME, verify_session_token


def session_token_from_request(request: Request) -> str | None:
    return request.cookies.get(SESSION_COOKIE_NAME)


def get_principal(request: Request) -> Principal:
    token = session_token_from_request(request)
    if not token:
        log_auth_event("session", "fail", reason="missing_cookie")
        raise auth_required()

    claims = verify_session_token(token)
    if claims is None:
        log_auth_event("session", "fail", reason="invalid_token")
        raise auth_required()

    row = store.get_principal_row(claims.uid)
    if row is None:
        log_auth_event(
            "session", "fail", user=claims.uid, reason="account_invalid"
        )
        raise auth_required()

    account, class_name = row
    if account.role not in (Role.STUDENT, Role.TEACHER):
        log_auth_event(
            "session", "fail", user=claims.uid, reason="account_invalid"
        )
        raise auth_required()

    if claims.ep != account.session_epoch:
        log_auth_event(
            "session", "fail", user=claims.uid, reason="epoch_stale"
        )
        raise auth_required()

    return Principal(
        user_id=account.user_id,
        username=account.username,
        display_name=account.display_name,
        role=account.role,
        class_id=account.class_id,
        class_name=class_name,
    )


def require_teacher(
    principal: Principal = Depends(get_principal),
) -> Principal:
    if principal.role != Role.TEACHER:
        log_auth_event(
            "role", "deny", user=principal.user_id, reason="role_denied"
        )
        raise role_forbidden()
    return principal


def require_student(
    principal: Principal = Depends(get_principal),
) -> Principal:
    if principal.role != Role.STUDENT:
        log_auth_event(
            "role", "deny", user=principal.user_id, reason="role_denied"
        )
        raise role_forbidden()
    return principal