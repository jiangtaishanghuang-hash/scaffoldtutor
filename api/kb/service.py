"""知识库服务编排：校验、幂等裁决、事务边界、指标与结构化日志。

路由层只做「取主体 → 调服务 → 包响应头」，业务判断全部在这里；
仓储层只拼 SQL，不做可见性判断。
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Final

from api.db import get_connection
from api.errors import ApiError
from api.auth.models import Principal, Role
from api.kb import denials, errors, repository
from api.kb.constants import (
    KB_CONTENT_MAX_LEN,
    KB_IDEMPOTENCY_KEY_MAX_LEN,
    KB_KEYWORD_MAX_LEN,
    KB_NAME_MAX_LEN,
    KB_PAGE_SIZE_DEFAULT,
    KB_PAGE_SIZE_MAX,
    KB_TITLE_MAX_LEN,
)
from api.kb.scope import kb_scope, scope_digest

logger = logging.getLogger("api.kb.service")

SEARCH_REQUESTS_TOTAL: Final[str] = "kb_search_requests_total"
SEARCH_HITS_TOTAL: Final[str] = "kb_search_hits_total"
SEARCH_EMPTY_TOTAL: Final[str] = "kb_search_empty_total"
DENIED_TOTAL: Final[str] = "kb_denied_total"
PUSHDOWN_FAILED_TOTAL: Final[str] = "kb_scope_pushdown_failed_total"

_metrics: dict[str, int] = {
    SEARCH_REQUESTS_TOTAL: 0,
    SEARCH_HITS_TOTAL: 0,
    SEARCH_EMPTY_TOTAL: 0,
    PUSHDOWN_FAILED_TOTAL: 0,
}
_denied_by_reason: dict[str, int] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def metrics_snapshot() -> dict[str, object]:
    snapshot: dict[str, object] = dict(_metrics)
    snapshot[DENIED_TOTAL] = dict(_denied_by_reason)
    return snapshot


def reset_metrics() -> None:
    for key in _metrics:
        _metrics[key] = 0
    _denied_by_reason.clear()


def _bump(name: str, amount: int = 1) -> None:
    _metrics[name] = _metrics.get(name, 0) + amount


def _count_denied(reason: str) -> None:
    _denied_by_reason[reason] = _denied_by_reason.get(reason, 0) + 1


def _log(
    *,
    principal: Principal,
    entry: str,
    result: str,
    pushdown: bool,
    keyword_length: int | None = None,
) -> None:
    try:
        digest = scope_digest(principal)
    except ApiError:
        digest = "unavailable"
    logger.info(
        "kb entry=%s subject_id=%s role=%s result=%s pushdown=%s len=%s scope=%s",
        entry,
        principal.user_id,
        principal.role.value,
        result,
        "true" if pushdown else "false",
        "" if keyword_length is None else str(keyword_length),
        digest,
    )


# ---------------------------------------------------------------- 校验


def _normalize_page(page: int, page_size: int | None) -> tuple[int, int]:
    if page < 1:
        raise errors.validation_error("page must be >= 1")
    size = KB_PAGE_SIZE_DEFAULT if page_size is None else page_size
    if size < 1 or size > KB_PAGE_SIZE_MAX:
        raise errors.page_size_invalid()
    return page, size


def _clean_keyword(keyword: str) -> str:
    value = (keyword or "").strip()
    if not value or len(value) > KB_KEYWORD_MAX_LEN:
        raise errors.keyword_invalid()
    return value


def _clean_name(name: str) -> str:
    value = (name or "").strip()
    if not value or len(value) > KB_NAME_MAX_LEN:
        raise errors.validation_error("name must be 1..100 characters")
    return value


def _clean_text(value: str, *, field: str, max_len: int) -> str:
    text = (value or "").strip()
    if not text or len(text) > max_len:
        raise errors.validation_error(f"{field} must be 1..{max_len} characters")
    return text


def _clean_idem(value: str | None) -> str | None:
    key = (value or "").strip()
    if not key or len(key) > KB_IDEMPOTENCY_KEY_MAX_LEN:
        return None
    return key


def _normalize_scopes(
    conn: sqlite3.Connection, principal: Principal, class_ids: Iterable[str]
) -> list[str]:
    cleaned: list[str] = []
    for raw in class_ids:
        class_id = (raw or "").strip()
        if not class_id:
            raise errors.validation_error("class scope id must not be blank")
        if class_id not in cleaned:
            cleaned.append(class_id)
    if not cleaned:
        # R1-5：可见范围必须显式给出，不得落默认范围。
        raise errors.validation_error("visible scope must not be empty")
    for class_id in cleaned:
        row = conn.execute(
            "SELECT teacher_id FROM classes WHERE class_id = ?", (class_id,)
        ).fetchone()
        if row is None or str(row[0]) != principal.user_id:
            raise errors.validation_error("visible scope contains an unknown class")
    return sorted(cleaned)


# ---------------------------------------------------------------- 行映射


def _library_view(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, object]:
    return {
        "kb_id": str(row["kb_id"]),
        "name": str(row["name"]),
        "class_ids": repository.fetch_scopes(conn, str(row["kb_id"])),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def _card_view(row: sqlite3.Row) -> dict[str, object]:
    return {
        "card_id": str(row["card_id"]),
        "kb_id": str(row["kb_id"]),
        "title": str(row["title"]),
        "content": str(row["content"]),
        "published": bool(row["published"]),
        "updated_at": str(row["updated_at"]),
    }


# ---------------------------------------------------------------- 检索


def search(
    principal: Principal,
    *,
    keyword: str,
    page: int = 1,
    page_size: int | None = None,
    kb_id: str | None = None,
    entry: str = "GET /api/kb/search",
    conn: sqlite3.Connection | None = None,
) -> dict[str, object]:
    _bump(SEARCH_REQUESTS_TOTAL)
    owned = conn is None
    connection = conn if conn is not None else get_connection()
    try:
        target = (kb_id or "").strip() or None
        clean_keyword = _clean_keyword(keyword)
        page, size = _normalize_page(page, page_size)
        try:
            scope = kb_scope(principal)
        except ApiError:
            _bump(PUSHDOWN_FAILED_TOTAL)
            _log(principal=principal, entry=entry, result="error", pushdown=False)
            raise
        query = repository.SearchQuery(
            keyword=clean_keyword, page=page, page_size=size, kb_id=target
        )
        total = repository.count_rows(
            connection, repository.build_count_sql(query, scope)
        )
        rows = repository.fetch_rows(
            connection, repository.build_search_sql(query, scope)
        )
        items = [
            {
                "card_id": str(row["card_id"]),
                "kb_id": str(row["kb_id"]),
                "title": str(row["title"]),
                "snippet": str(row["snippet"]),
                "updated_at": str(row["updated_at"]),
            }
            for row in rows
        ]

        if total == 0 and target is not None:
            # R4-1：先留痕，再构造响应。
            reason = _denial_reason_for_target(connection, principal, target)
            if denials.record_denied(
                principal,
                target_kind="kb",
                target_id=target,
                reason=reason,
                entry=entry,
                conn=None,
            ):
                _count_denied(reason)
                _log(principal=principal, entry=entry, result="denied", pushdown=True)
            else:
                _log(principal=principal, entry=entry, result="empty", pushdown=True)
        elif total == 0:
            _bump(SEARCH_EMPTY_TOTAL)
            _log(principal=principal, entry=entry, result="empty", pushdown=True)
        else:
            _bump(SEARCH_HITS_TOTAL, total)
            _log(
                principal=principal,
                entry=entry,
                result="success",
                pushdown=True,
                keyword_length=len(clean_keyword),
            )

        return {
            "items": items,
            "page": page,
            "page_size": size,
            "total": total,
        }
    finally:
        if owned:
            connection.close()


def _denial_reason_for_target(
    conn: sqlite3.Connection, principal: Principal, kb_id: str
) -> str:
    row = repository.get_library_by_id(conn, kb_id)
    if row is None:
        return "unknown"
    if principal.role == Role.TEACHER:
        if str(row["owner_teacher_id"]) != principal.user_id:
            return "owner_mismatch"
        return "out_of_scope"
    return "out_of_scope"


# ---------------------------------------------------------------- 库维护


def create_library(
    principal: Principal,
    *,
    name: str,
    class_ids: Iterable[str],
    idempotency_key: str | None = None,
    entry: str = "POST /api/kb/libraries",
) -> tuple[dict[str, object], bool]:
    clean_name = _clean_name(name)
    key = _clean_idem(idempotency_key)
    conn = get_connection()
    try:
        with conn:
            wanted_scopes = _normalize_scopes(conn, principal, class_ids)
            if key:
                existing = repository.find_library_by_idempotency(
                    conn, principal.user_id, key
                )
                if existing is not None:
                    kb_id = str(existing["kb_id"])
                    row = repository.get_library(conn, kb_id, principal.user_id)
                    if row is None:
                        raise errors.kb_not_found()
                    same = str(row["name"]) == clean_name and (
                        repository.fetch_scopes(conn, kb_id) == wanted_scopes
                    )
                    if not same:
                        _log(
                            principal=principal,
                            entry=entry,
                            result="error",
                            pushdown=False,
                        )
                        raise errors.idempotency_conflict()
                    _log(
                        principal=principal,
                        entry=entry,
                        result="success",
                        pushdown=False,
                    )
                    return _library_view(conn, row), True
            if repository.find_library_by_name(
                conn, principal.user_id, clean_name
            ) is not None:
                raise errors.kb_name_conflict()
            kb_id = _new_kb_id(conn)
            repository.insert_library(
                conn,
                kb_id=kb_id,
                owner_teacher_id=principal.user_id,
                name=clean_name,
                now=_now(),
                idempotency_key=key,
            )
            repository.replace_scopes(conn, kb_id, wanted_scopes)
            row = repository.get_library(conn, kb_id, principal.user_id)
            assert row is not None
            _log(
                principal=principal,
                entry=entry,
                result="success",
                pushdown=False,
            )
            return _library_view(conn, row), False
    finally:
        conn.close()


def _new_kb_id(conn: sqlite3.Connection) -> str:
    import uuid

    while True:
        candidate = f"kb-{uuid.uuid4().hex[:16]}"
        if repository.get_library_by_id(conn, candidate) is None:
            return candidate


def list_libraries(
    principal: Principal, *, page: int = 1, page_size: int | None = None
) -> dict[str, object]:
    page, size = _normalize_page(page, page_size)
    conn = get_connection()
    try:
        total, rows = repository.list_libraries(
            conn, principal.user_id, page, size
        )
        return {
            "items": [_library_view(conn, row) for row in rows],
            "page": page,
            "page_size": size,
            "total": total,
        }
    finally:
        conn.close()


def get_library(principal: Principal, kb_id: str) -> dict[str, object]:
    conn = get_connection()
    try:
        row = repository.get_library(conn, kb_id, principal.user_id)
        if row is None:
            raise errors.kb_not_found()
        return _library_view(conn, row)
    finally:
        conn.close()


def update_library(
    principal: Principal,
    kb_id: str,
    *,
    name: str | None = None,
    class_ids: Iterable[str] | None = None,
    entry: str = "PATCH /api/kb/libraries/{kb_id}",
) -> dict[str, object]:
    conn = get_connection()
    try:
        with conn:
            row = repository.get_library(conn, kb_id, principal.user_id)
            if row is None:
                raise errors.kb_not_found()
            changed = False
            if name is not None:
                clean_name = _clean_name(name)
                if clean_name != str(row["name"]):
                    other = repository.find_library_by_name(
                        conn, principal.user_id, clean_name
                    )
                    if other is not None:
                        raise errors.kb_name_conflict()
                    repository.update_library_name(conn, kb_id, clean_name, _now())
                    changed = True
            if class_ids is not None:
                wanted = _normalize_scopes(conn, principal, class_ids)
                if wanted != repository.fetch_scopes(conn, kb_id):
                    repository.replace_scopes(conn, kb_id, wanted)
                    repository.touch_library(conn, kb_id, _now())
                    changed = True
            updated = repository.get_library(conn, kb_id, principal.user_id)
            assert updated is not None
            _log(
                principal=principal,
                entry=entry,
                result="success" if changed else "empty",
                pushdown=False,
            )
            return _library_view(conn, updated)
    finally:
        conn.close()


def delete_library(principal: Principal, kb_id: str) -> dict[str, object]:
    conn = get_connection()
    try:
        with conn:
            row = repository.get_library(conn, kb_id, principal.user_id)
            if row is None:
                raise errors.kb_not_found()
            repository.delete_library(conn, kb_id, _now())
            return {"kb_id": kb_id, "deleted": True}
    finally:
        conn.close()


# ---------------------------------------------------------------- 卡片维护


def list_cards(
    principal: Principal,
    kb_id: str,
    *,
    page: int = 1,
    page_size: int | None = None,
) -> dict[str, object]:
    page, size = _normalize_page(page, page_size)
    conn = get_connection()
    try:
        if repository.get_library(conn, kb_id, principal.user_id) is None:
            raise errors.kb_not_found()
        total, rows = repository.list_cards(conn, kb_id, page, size)
        return {
            "items": [_card_view(row) for row in rows],
            "page": page,
            "page_size": size,
            "total": total,
        }
    finally:
        conn.close()


def _card_matches(
    row: sqlite3.Row,
    *,
    kb_id: str,
    title: str,
    content: str,
    published: bool,
) -> bool:
    return (
        str(row["kb_id"]) == kb_id
        and str(row["title"]).strip() == title
        and str(row["content"]).strip() == content
        and bool(row["published"]) == published
    )


def create_card(
    principal: Principal,
    kb_id: str,
    *,
    card_id: str,
    title: str,
    content: str,
    published: bool = False,
    idempotency_key: str | None = None,
    entry: str = "POST /api/kb/libraries/{kb_id}/cards",
) -> tuple[dict[str, object], bool]:
    clean_card_id = (card_id or "").strip()
    if not clean_card_id:
        raise errors.validation_error("card_id must not be blank")
    clean_title = _clean_text(title, field="title", max_len=KB_TITLE_MAX_LEN)
    clean_content = _clean_text(content, field="content", max_len=KB_CONTENT_MAX_LEN)
    key = _clean_idem(idempotency_key)
    conn = get_connection()
    try:
        with conn:
            if repository.get_library(conn, kb_id, principal.user_id) is None:
                raise errors.kb_not_found()
            if key:
                existing = repository.find_card_by_idempotency(
                    conn, principal.user_id, key
                )
                if existing is not None:
                    row = repository.get_card(conn, str(existing["card_id"]))
                    if row is None:
                        raise errors.kb_not_found()
                    if str(existing["card_id"]) != clean_card_id:
                        raise errors.idempotency_conflict()
                    if not _card_matches(
                        row,
                        kb_id=kb_id,
                        title=clean_title,
                        content=clean_content,
                        published=published,
                    ):
                        raise errors.kb_card_conflict()
                    return _card_view(row), True
            existing_card = repository.get_card(conn, clean_card_id)
            if existing_card is not None:
                if str(existing_card["owner_teacher_id"]) != principal.user_id:
                    raise errors.kb_not_found()
                if not _card_matches(
                    existing_card,
                    kb_id=kb_id,
                    title=clean_title,
                    content=clean_content,
                    published=published,
                ):
                    raise errors.kb_card_conflict()
                return _card_view(existing_card), True
            repository.insert_card(
                conn,
                card_id=clean_card_id,
                kb_id=kb_id,
                title=clean_title,
                content=clean_content,
                published=1 if published else 0,
                now=_now(),
                owner_teacher_id=principal.user_id,
                idempotency_key=key,
            )
            created = repository.get_card(conn, clean_card_id)
            assert created is not None
            _log(
                principal=principal,
                entry=entry,
                result="success",
                pushdown=False,
            )
            return _card_view(created), False
    finally:
        conn.close()


def get_card(principal: Principal, card_id: str) -> dict[str, object]:
    conn = get_connection()
    try:
        row = repository.get_card(conn, card_id)
        if row is None or str(row["owner_teacher_id"]) != principal.user_id:
            raise errors.kb_not_found()
        return _card_view(row)
    finally:
        conn.close()


def update_card(
    principal: Principal,
    card_id: str,
    *,
    title: str | None = None,
    content: str | None = None,
    published: bool | None = None,
) -> dict[str, object]:
    conn = get_connection()
    try:
        with conn:
            row = repository.get_card(conn, card_id)
            if row is None or str(row["owner_teacher_id"]) != principal.user_id:
                raise errors.kb_not_found()
            new_title = (
                _clean_text(title, field="title", max_len=KB_TITLE_MAX_LEN)
                if title is not None
                else str(row["title"])
            )
            new_content = (
                _clean_text(content, field="content", max_len=KB_CONTENT_MAX_LEN)
                if content is not None
                else str(row["content"])
            )
            new_published = (
                published if published is not None else bool(row["published"])
            )
            changed = (
                new_title != str(row["title"])
                or new_content != str(row["content"])
                or new_published != bool(row["published"])
            )
            if changed:
                repository.update_card(
                    conn,
                    card_id,
                    title=new_title,
                    content=new_content,
                    published=1 if new_published else 0,
                    now=_now(),
                )
                repository.touch_library(conn, str(row["kb_id"]), _now())
            updated = repository.get_card(conn, card_id)
            assert updated is not None
            return _card_view(updated)
    finally:
        conn.close()


def delete_card(principal: Principal, card_id: str) -> dict[str, object]:
    conn = get_connection()
    try:
        with conn:
            row = repository.get_card(conn, card_id)
            if row is None or str(row["owner_teacher_id"]) != principal.user_id:
                raise errors.kb_not_found()
            repository.delete_card(conn, card_id, _now())
            repository.touch_library(conn, str(row["kb_id"]), _now())
            return {"card_id": card_id, "deleted": True}
    finally:
        conn.close()


__all__ = [
    "SEARCH_REQUESTS_TOTAL",
    "SEARCH_HITS_TOTAL",
    "SEARCH_EMPTY_TOTAL",
    "DENIED_TOTAL",
    "PUSHDOWN_FAILED_TOTAL",
    "metrics_snapshot",
    "reset_metrics",
    "search",
    "create_library",
    "list_libraries",
    "get_library",
    "update_library",
    "delete_library",
    "list_cards",
    "create_card",
    "get_card",
    "update_card",
    "delete_card",
]
