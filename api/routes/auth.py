from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from api.auth import store
from api.auth.audit import log_auth_event
from api.auth.config import load_auth_config, trusted_proxies_from_env
from api.auth.dependencies import get_principal, session_token_from_request
from api.auth.errors import invalid_credentials
from api.auth.models import AccountRecord, Principal, Role
from api.auth.password import burn_equivalent, verify_password
from api.auth.ratelimit import (
    ip_key,
    ip_limiter,
    login_limiter,
    resolve_client_ip,
    user_key,
)
from api.auth.schemas import (
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    MeResponse,
    UserInfo,
)
from api.auth.tokens import (
    SESSION_COOKIE_NAME,
    issue_session_token,
    verify_session_token,
)
from api.errors import ApiError, error_body

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_user_info(account: AccountRecord, class_name: str) -> UserInfo:
    return UserInfo(
        user_id=account.user_id,
        username=account.username,
        display_name=account.display_name,
        role=account.role.value,
        class_id=account.class_id,
        class_name=class_name,
    )


def _clear_session_cookie(response: Response, secure: bool) -> None:
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )


def login_ip_throttle(request: Request) -> str:
    """按来源 IP 限流，并把归一化后的键交回登录体用于记账。

    只 check 不记账等于没限流（历史实现就是只 check），所以这里把键返回，
    由 login() 在失败分支补 record_failure。直接调用 login() 的单测拿不到
    Request，此时该参数为 None，只走账号维度。
    """
    client = resolve_client_ip(request, trusted_proxies_from_env())
    key = ip_key(client)
    ip_limiter.check(key)
    return key


def _record_failure(key: str, ip_throttle_key: str | None) -> None:
    login_limiter.record_failure(key)
    if ip_throttle_key is not None:
        # 两个维度独立计数：账号阈值 5、IP 阈值 20（见 ratelimit 模块注释）。
        ip_limiter.record_failure(ip_throttle_key)


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    response: Response,
    ip_throttle_key: Annotated[str | None, Depends(login_ip_throttle)] = None,
) -> LoginResponse:
    key = user_key(payload.username)
    login_limiter.check(key)
    account = store.get_account_by_username(payload.username)

    if account is None:
        burn_equivalent(payload.password)
        _record_failure(key, ip_throttle_key)
        log_auth_event("login", "fail", reason="invalid_credentials")
        raise invalid_credentials()

    if account.role not in (Role.STUDENT, Role.TEACHER):
        burn_equivalent(payload.password)
        _record_failure(key, ip_throttle_key)
        log_auth_event(
            "login", "fail", user=account.user_id, reason="inconsistent"
        )
        raise invalid_credentials()

    if not verify_password(payload.password, account.password_digest):
        _record_failure(key, ip_throttle_key)
        log_auth_event(
            "login", "fail", user=account.user_id, reason="invalid_credentials"
        )
        raise invalid_credentials()

    row = store.get_principal_row(account.user_id)
    if row is None:
        _record_failure(key, ip_throttle_key)
        log_auth_event(
            "login", "fail", user=account.user_id, reason="inconsistent"
        )
        raise invalid_credentials()

    # 只清账号维度：清 IP 维度等于让"攻击者 + 任一正常登录"互相洗白。
    login_limiter.reset(key)


    principal_account, class_name = row
    config = load_auth_config()
    token = issue_session_token(
        principal_account.user_id,
        principal_account.session_epoch,
        ttl=config.session_ttl_seconds,
    )
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        max_age=config.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        path="/",
        secure=config.cookie_secure,
    )
    log_auth_event("login", "ok", user=principal_account.user_id)
    return LoginResponse(user=_to_user_info(principal_account, class_name))


@router.post("/logout", response_model=LogoutResponse)
def logout(request: Request, response: Response) -> LogoutResponse | JSONResponse:
    config = load_auth_config()
    token = session_token_from_request(request)
    claims = verify_session_token(token) if token else None

    try:
        account = (
            store.get_principal_row(claims.uid) if claims is not None else None
        )
        if claims is not None and account is not None:
            store.bump_session_epoch(claims.uid)
            log_auth_event("logout", "ok", user=claims.uid)
        else:
            log_auth_event("logout", "noop", reason="no_active_session")
    except ApiError as exc:
        body = JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message),
        )
        _clear_session_cookie(body, config.cookie_secure)
        log_auth_event(
            "logout",
            "fail",
            user=None if claims is None else claims.uid,
            reason="storage_error",
        )
        return body

    _clear_session_cookie(response, config.cookie_secure)
    return LogoutResponse(ok=True)


@router.get("/me", response_model=MeResponse)
def me(principal: Principal = Depends(get_principal)) -> MeResponse:
    return MeResponse(
        user=UserInfo(
            user_id=principal.user_id,
            username=principal.username,
            display_name=principal.display_name,
            role=principal.role.value,
            class_id=principal.class_id,
            class_name=principal.class_name,
        )
    )