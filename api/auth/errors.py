from __future__ import annotations

from api.errors import ApiError


def auth_required() -> ApiError:
    return ApiError(401, "AUTH_REQUIRED", "authentication required")


def invalid_credentials() -> ApiError:
    return ApiError(401, "AUTH_INVALID_CREDENTIALS", "invalid username or password")


def role_forbidden() -> ApiError:
    return ApiError(403, "ROLE_FORBIDDEN", "role not allowed")


def auth_rate_limited() -> ApiError:
    return ApiError(429, "AUTH_RATE_LIMITED", "too many attempts, retry later")


def turn_not_found() -> ApiError:
    return ApiError(404, "TURN_NOT_FOUND", "turn not found")


def class_not_found() -> ApiError:
    return ApiError(404, "CLASS_NOT_FOUND", "class not found")


def storage_unavailable() -> ApiError:
    return ApiError(503, "STORAGE_UNAVAILABLE", "storage unavailable")


def validation_error(message: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message)