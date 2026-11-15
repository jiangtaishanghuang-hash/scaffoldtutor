"""知识库错误码与工厂。

10 个错误码以模块常量集中声明，业务代码只调用工厂、不出现字面量错误码。
全部工厂统一返回 ``ApiError``，由 ``api/errors.py`` 的处理器序列化为标准错误体；
路由层禁止直接构造 FastAPI 的 HTTP 异常（否则 ``code`` 字段缺失）。

鉴权与结构校验三项与存量保持一致：状态码与文案取自 ``api/auth/errors.py`` 的
同名工厂，码值在本模块声明，保证知识库内不会出现与全局不一致的错误体。

422 与 409 的分界：结构/取值非法（无法构成合法请求）→ 422；
结构合法但与既有状态冲突（需要读库才能判定）→ 409。
"""

from __future__ import annotations

from typing import Final

from api.auth import errors as _auth_errors
from api.errors import ApiError

AUTH_REQUIRED: Final[str] = "AUTH_REQUIRED"
ROLE_FORBIDDEN: Final[str] = "ROLE_FORBIDDEN"
VALIDATION_ERROR: Final[str] = "VALIDATION_ERROR"

KB_NOT_FOUND: Final[str] = "KB_NOT_FOUND"
KB_NAME_CONFLICT: Final[str] = "KB_NAME_CONFLICT"
KB_CARD_CONFLICT: Final[str] = "KB_CARD_CONFLICT"
KB_IDEMPOTENCY_CONFLICT: Final[str] = "KB_IDEMPOTENCY_CONFLICT"
KB_PAGE_SIZE_INVALID: Final[str] = "KB_PAGE_SIZE_INVALID"
KB_KEYWORD_INVALID: Final[str] = "KB_KEYWORD_INVALID"
KB_DISABLED: Final[str] = "KB_DISABLED"


def auth_required() -> ApiError:
    shared = _auth_errors.auth_required()
    return ApiError(
        status_code=shared.status_code,
        code=AUTH_REQUIRED,
        message=shared.message,
    )


def role_forbidden() -> ApiError:
    shared = _auth_errors.role_forbidden()
    return ApiError(
        status_code=shared.status_code,
        code=ROLE_FORBIDDEN,
        message=shared.message,
    )


def validation_error(message: str) -> ApiError:
    shared = _auth_errors.validation_error(message)
    return ApiError(
        status_code=shared.status_code,
        code=VALIDATION_ERROR,
        message=shared.message,
    )


def kb_not_found() -> ApiError:
    return ApiError(
        status_code=404,
        code=KB_NOT_FOUND,
        message="knowledge base resource not found",
    )


def kb_name_conflict() -> ApiError:
    return ApiError(
        status_code=409,
        code=KB_NAME_CONFLICT,
        message="knowledge base name already exists",
    )


def kb_card_conflict() -> ApiError:
    return ApiError(
        status_code=409,
        code=KB_CARD_CONFLICT,
        message="knowledge base card already exists with different content",
    )


def idempotency_conflict() -> ApiError:
    return ApiError(
        status_code=409,
        code=KB_IDEMPOTENCY_CONFLICT,
        message="idempotency key already bound to another resource",
    )


def page_size_invalid() -> ApiError:
    return ApiError(
        status_code=422,
        code=KB_PAGE_SIZE_INVALID,
        message="page or page_size out of range",
    )


def keyword_invalid() -> ApiError:
    return ApiError(
        status_code=422,
        code=KB_KEYWORD_INVALID,
        message="keyword must be non-empty and within length limit",
    )


def kb_disabled() -> ApiError:
    return ApiError(
        status_code=503,
        code=KB_DISABLED,
        message="knowledge base feature is disabled",
    )


__all__ = [
    "AUTH_REQUIRED",
    "ROLE_FORBIDDEN",
    "VALIDATION_ERROR",
    "KB_NOT_FOUND",
    "KB_NAME_CONFLICT",
    "KB_CARD_CONFLICT",
    "KB_IDEMPOTENCY_CONFLICT",
    "KB_PAGE_SIZE_INVALID",
    "KB_KEYWORD_INVALID",
    "KB_DISABLED",
    "auth_required",
    "role_forbidden",
    "validation_error",
    "kb_not_found",
    "kb_name_conflict",
    "kb_card_conflict",
    "idempotency_conflict",
    "page_size_invalid",
    "keyword_invalid",
    "kb_disabled",
]