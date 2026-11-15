"""知识库领域常量：长度上限、分页、幂等、留痕枚举与路由标识。

所有数值与枚举取值集中于此，其他模块只引用常量、不出现魔法值。
"""

from typing import Final

KB_SCHEMA_KEY: Final[str] = "kb"
KB_SCHEMA_VERSION: Final[str] = "1.0"

KB_NAME_MAX_LEN: Final[int] = 100
KB_ID_MAX_LEN: Final[int] = 64
KB_TITLE_MAX_LEN: Final[int] = 200
KB_CONTENT_MAX_LEN: Final[int] = 20000
KB_KEYWORD_MAX_LEN: Final[int] = 200

KB_PAGE_DEFAULT: Final[int] = 1
KB_PAGE_SIZE_DEFAULT: Final[int] = 20
KB_PAGE_SIZE_MAX: Final[int] = 50

KB_IDEMPOTENCY_KEY_MAX_LEN: Final[int] = 128
KB_IDEMPOTENT_REPLAY_HEADER: Final[str] = "Idempotent-Replay"

RESOURCE_KIND_KB: Final[str] = "kb"
RESOURCE_KIND_CARD: Final[str] = "card"

KB_DENIAL_EVENT_TYPE: Final[str] = "KB_ACCESS_DENIED"
KB_DENIAL_REASON_VALUES: Final[tuple[str, ...]] = (
    "out_of_scope",
    "not_published",
    "owner_mismatch",
    "unknown",
)
KB_SUBJECT_ROLES: Final[tuple[str, ...]] = ("student", "teacher")
KB_TARGET_KINDS: Final[tuple[str, ...]] = ("kb", "card")

KB_GATE_ENABLED_ENV_VAR: Final[str] = "KB_ENABLED"
KB_GATE_ENABLED_DEFAULT: Final[str] = "1"

KB_ENTRY_SEARCH: Final[str] = "GET /api/kb/search"
KB_ENTRY_LIBRARIES: Final[str] = "GET /api/kb/libraries"
KB_ENTRY_LIBRARY_CREATE: Final[str] = "POST /api/kb/libraries"
KB_ENTRY_LIBRARY_GET: Final[str] = "GET /api/kb/libraries/{kb_id}"
KB_ENTRY_LIBRARY_UPDATE: Final[str] = "PATCH /api/kb/libraries/{kb_id}"
KB_ENTRY_LIBRARY_DELETE: Final[str] = "DELETE /api/kb/libraries/{kb_id}"
KB_ENTRY_CARDS: Final[str] = "GET /api/kb/libraries/{kb_id}/cards"
KB_ENTRY_CARD_CREATE: Final[str] = "POST /api/kb/libraries/{kb_id}/cards"
KB_ENTRY_CARD_GET: Final[str] = "GET /api/kb/cards/{card_id}"
KB_ENTRY_CARD_UPDATE: Final[str] = "PATCH /api/kb/cards/{card_id}"
KB_ENTRY_CARD_DELETE: Final[str] = "DELETE /api/kb/cards/{card_id}"

KB_ENTRY_VALUES: Final[tuple[str, ...]] = (
    KB_ENTRY_SEARCH,
    KB_ENTRY_LIBRARIES,
    KB_ENTRY_LIBRARY_CREATE,
    KB_ENTRY_LIBRARY_GET,
    KB_ENTRY_LIBRARY_UPDATE,
    KB_ENTRY_LIBRARY_DELETE,
    KB_ENTRY_CARDS,
    KB_ENTRY_CARD_CREATE,
    KB_ENTRY_CARD_GET,
    KB_ENTRY_CARD_UPDATE,
    KB_ENTRY_CARD_DELETE,
)


def _assert_unique_non_empty(name: str, values: tuple[str, ...]) -> None:
    assert values, f"{name} must not be empty"
    assert len(set(values)) == len(values), f"{name} must not contain duplicates"


_assert_unique_non_empty("KB_DENIAL_REASON_VALUES", KB_DENIAL_REASON_VALUES)
_assert_unique_non_empty("KB_SUBJECT_ROLES", KB_SUBJECT_ROLES)
_assert_unique_non_empty("KB_TARGET_KINDS", KB_TARGET_KINDS)
_assert_unique_non_empty("KB_ENTRY_VALUES", KB_ENTRY_VALUES)
assert len(KB_ENTRY_VALUES) == 11, "KB_ENTRY_VALUES must match 11 operations"


__all__ = [
    "KB_SCHEMA_KEY",
    "KB_SCHEMA_VERSION",
    "KB_NAME_MAX_LEN",
    "KB_ID_MAX_LEN",
    "KB_TITLE_MAX_LEN",
    "KB_CONTENT_MAX_LEN",
    "KB_KEYWORD_MAX_LEN",
    "KB_PAGE_DEFAULT",
    "KB_PAGE_SIZE_DEFAULT",
    "KB_PAGE_SIZE_MAX",
    "KB_IDEMPOTENCY_KEY_MAX_LEN",
    "KB_IDEMPOTENT_REPLAY_HEADER",
    "RESOURCE_KIND_KB",
    "RESOURCE_KIND_CARD",
    "KB_DENIAL_EVENT_TYPE",
    "KB_DENIAL_REASON_VALUES",
    "KB_SUBJECT_ROLES",
    "KB_TARGET_KINDS",
    "KB_GATE_ENABLED_ENV_VAR",
    "KB_GATE_ENABLED_DEFAULT",
    "KB_ENTRY_SEARCH",
    "KB_ENTRY_LIBRARIES",
    "KB_ENTRY_LIBRARY_CREATE",
    "KB_ENTRY_LIBRARY_GET",
    "KB_ENTRY_LIBRARY_UPDATE",
    "KB_ENTRY_LIBRARY_DELETE",
    "KB_ENTRY_CARDS",
    "KB_ENTRY_CARD_CREATE",
    "KB_ENTRY_CARD_GET",
    "KB_ENTRY_CARD_UPDATE",
    "KB_ENTRY_CARD_DELETE",
    "KB_ENTRY_VALUES",
]