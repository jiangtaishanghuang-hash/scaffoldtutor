"""知识库 HTTP 入口：11 个 operation，全部强制主体。

路由层只做三件事：取主体、调服务、包响应头；不含业务判定、不留痕、不拼 SQL。
门禁关闭时统一 503 ``KB_DISABLED``（标志只由启动自检写入）。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response

from api.auth.dependencies import get_principal, require_teacher
from api.auth.models import Principal
from api.db import kb_schema_ok
from api.kb import errors, service
from api.kb.constants import (
    KB_ENTRY_CARD_CREATE,
    KB_ENTRY_LIBRARY_CREATE,
    KB_ENTRY_LIBRARY_UPDATE,
    KB_ENTRY_SEARCH,
    KB_IDEMPOTENCY_KEY_MAX_LEN,
)
from api.schemas import (
    KbCardCreateRequest,
    KbCardDeleteResponse,
    KbCardListResponse,
    KbCardUpdateRequest,
    KbCardView,
    KbLibraryCreateRequest,
    KbLibraryDeleteResponse,
    KbLibraryListResponse,
    KbLibraryUpdateRequest,
    KbLibraryView,
    KbSearchResponse,
)

router = APIRouter(prefix="/api/kb", tags=["kb"])


def _gate() -> None:
    if not kb_schema_ok():
        raise errors.kb_disabled()


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Vary"] = "Authorization"


def _clean_idem(value: str | None) -> str | None:
    key = (value or "").strip()
    if not key or len(key) > KB_IDEMPOTENCY_KEY_MAX_LEN:
        return None
    return key


StudentOrTeacher = Annotated[Principal, Depends(get_principal)]
Teacher = Annotated[Principal, Depends(require_teacher)]
PageParam = Annotated[int, Query(ge=1, description="页码，从 1 开始")]
PageSizeParam = Annotated[
    int | None, Query(description="每页条数，缺省 20，上限 50")
]


@router.get("/search", response_model=KbSearchResponse, operation_id="searchKbCards")
def search_kb_cards(
    principal: StudentOrTeacher,
    response: Response,
    keyword: Annotated[str, Query(description="关键词，去除首尾空白后 1–200 字符")],
    kb_id: Annotated[str | None, Query(description="限定知识库标识")] = None,
    page: PageParam = 1,
    page_size: PageSizeParam = None,
) -> KbSearchResponse:
    _gate()
    _private(response)
    body = service.search(
        principal,
        keyword=keyword,
        page=page,
        page_size=page_size,
        kb_id=kb_id,
        entry=KB_ENTRY_SEARCH,
    )
    return KbSearchResponse.model_validate(body)


@router.get(
    "/libraries",
    response_model=KbLibraryListResponse,
    operation_id="listKbLibraries",
)
def list_kb_libraries(
    principal: Teacher,
    response: Response,
    page: PageParam = 1,
    page_size: PageSizeParam = None,
) -> KbLibraryListResponse:
    _gate()
    _private(response)
    body = service.list_libraries(principal, page=page, page_size=page_size)
    return KbLibraryListResponse.model_validate(body)


@router.post(
    "/libraries",
    response_model=KbLibraryView,
    status_code=201,
    operation_id="createKbLibrary",
)
def create_kb_library(
    payload: KbLibraryCreateRequest,
    principal: Teacher,
    response: Response,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key")
    ] = None,
) -> KbLibraryView:
    _gate()
    _private(response)
    body, replayed = service.create_library(
        principal,
        name=payload.name,
        class_ids=payload.scope.class_ids,
        idempotency_key=_clean_idem(idempotency_key),
        entry=KB_ENTRY_LIBRARY_CREATE,
    )
    if replayed:
        response.headers["Idempotent-Replay"] = "true"
        response.status_code = 200
    return KbLibraryView.model_validate(body)


@router.get(
    "/libraries/{kb_id}",
    response_model=KbLibraryView,
    operation_id="getKbLibrary",
)
def get_kb_library(
    kb_id: str, principal: Teacher, response: Response
) -> KbLibraryView:
    _gate()
    _private(response)
    return KbLibraryView.model_validate(service.get_library(principal, kb_id))


@router.patch(
    "/libraries/{kb_id}",
    response_model=KbLibraryView,
    operation_id="updateKbLibrary",
)
def update_kb_library(
    kb_id: str,
    payload: KbLibraryUpdateRequest,
    principal: Teacher,
    response: Response,
) -> KbLibraryView:
    _gate()
    _private(response)
    body = service.update_library(
        principal,
        kb_id,
        name=payload.name,
        class_ids=payload.scope.class_ids if payload.scope else None,
        entry=KB_ENTRY_LIBRARY_UPDATE,
    )
    return KbLibraryView.model_validate(body)


@router.delete(
    "/libraries/{kb_id}",
    response_model=KbLibraryDeleteResponse,
    operation_id="deleteKbLibrary",
)
def delete_kb_library(
    kb_id: str, principal: Teacher, response: Response
) -> KbLibraryDeleteResponse:
    _gate()
    _private(response)
    return KbLibraryDeleteResponse.model_validate(
        service.delete_library(principal, kb_id)
    )


@router.get(
    "/libraries/{kb_id}/cards",
    response_model=KbCardListResponse,
    operation_id="listKbCards",
)
def list_kb_cards(
    kb_id: str,
    principal: Teacher,
    response: Response,
    page: PageParam = 1,
    page_size: PageSizeParam = None,
) -> KbCardListResponse:
    _gate()
    _private(response)
    body = service.list_cards(principal, kb_id, page=page, page_size=page_size)
    return KbCardListResponse.model_validate(body)


@router.post(
    "/libraries/{kb_id}/cards",
    response_model=KbCardView,
    status_code=201,
    operation_id="createKbCard",
)
def create_kb_card(
    kb_id: str,
    payload: KbCardCreateRequest,
    principal: Teacher,
    response: Response,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key")
    ] = None,
) -> KbCardView:
    _gate()
    _private(response)
    body, replayed = service.create_card(
        principal,
        kb_id,
        card_id=payload.card_id,
        title=payload.title,
        content=payload.content,
        published=payload.published,
        idempotency_key=_clean_idem(idempotency_key),
        entry=KB_ENTRY_CARD_CREATE,
    )
    if replayed:
        response.headers["Idempotent-Replay"] = "true"
        response.status_code = 200
    return KbCardView.model_validate(body)


@router.get("/cards/{card_id}", response_model=KbCardView, operation_id="getKbCard")
def get_kb_card(
    card_id: str, principal: Teacher, response: Response
) -> KbCardView:
    _gate()
    _private(response)
    return KbCardView.model_validate(service.get_card(principal, card_id))


@router.patch(
    "/cards/{card_id}", response_model=KbCardView, operation_id="updateKbCard"
)
def update_kb_card(
    card_id: str,
    payload: KbCardUpdateRequest,
    principal: Teacher,
    response: Response,
) -> KbCardView:
    _gate()
    _private(response)
    body = service.update_card(
        principal,
        card_id,
        title=payload.title,
        content=payload.content,
        published=payload.published,
    )
    return KbCardView.model_validate(body)


@router.delete(
    "/cards/{card_id}",
    response_model=KbCardDeleteResponse,
    operation_id="deleteKbCard",
)
def delete_kb_card(
    card_id: str, principal: Teacher, response: Response
) -> KbCardDeleteResponse:
    _gate()
    _private(response)
    return KbCardDeleteResponse.model_validate(
        service.delete_card(principal, card_id)
    )


__all__ = ["router"]
