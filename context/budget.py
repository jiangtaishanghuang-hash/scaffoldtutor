"""确定性的 token 估算与上下文条目选择。

本模块只做纯计算，不读配置、不拼 messages、不做 IO。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from context.errors import ContextError, ContextErrorCode
from context.models import ContextItem, ContextKind

KIND_RANK: dict[ContextKind, int] = {
    ContextKind.DERIVED: 0,
    ContextKind.SINGLE_TURN: 1,
    ContextKind.RESIDENT: 2,
}


class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...


class HeuristicTokenCounter:
    """保守估算：2 个字符按 1 token 计，空串也按 1 计。"""

    def count(self, text: str) -> int:
        return max(1, (len(text) + 1) // 2)


@dataclass(frozen=True, slots=True)
class SelectionResult:
    included: tuple[ContextItem, ...]
    dropped: tuple[str, ...]
    used_tokens: int


def item_tokens(item: ContextItem, counter: TokenCounter) -> int:
    """条目自带 tokens 时优先使用，避免调用方精确值被估算覆盖。"""
    if item.tokens is not None:
        return item.tokens
    return counter.count(item.content)


def order_key(item: ContextItem) -> tuple[int, int, str]:
    """裁剪顺序：派生先于单次先于常驻；同类低优先级先裁；再按 id 升序。"""
    return (KIND_RANK[item.kind], item.priority, item.item_id)


def select_items(
    items: Sequence[ContextItem],
    *,
    available_tokens: int,
    counter: TokenCounter,
) -> SelectionResult:
    """在预算内选择条目；固定项超预算即受控失败，绝不静默截断。"""
    if available_tokens < 0:
        raise ContextError(ContextErrorCode.CONTEXT_BUDGET_EXCEEDED, detail="negative")

    indexed = list(enumerate(items))
    costs = [item_tokens(item, counter) for item in items]
    total = sum(costs)

    fixed_total = sum(
        cost for cost, (_, entry) in zip(costs, indexed) if not entry.droppable
    )
    if fixed_total > available_tokens:
        raise ContextError(ContextErrorCode.CONTEXT_BUDGET_EXCEEDED, detail="fixed")

    if total <= available_tokens:
        return SelectionResult(
            included=tuple(items),
            dropped=(),
            used_tokens=total,
        )

    candidates = sorted(
        (index for index, entry in indexed if entry.droppable),
        key=lambda index: order_key(items[index]),
    )
    dropped_indexes: list[int] = []
    remaining = total
    for index in candidates:
        if remaining <= available_tokens:
            break
        remaining -= costs[index]
        dropped_indexes.append(index)

    removed = set(dropped_indexes)
    included = tuple(entry for index, entry in indexed if index not in removed)
    dropped = tuple(items[index].item_id for index in dropped_indexes)
    return SelectionResult(
        included=included,
        dropped=dropped,
        used_tokens=remaining,
    )


__all__ = [
    "KIND_RANK",
    "HeuristicTokenCounter",
    "SelectionResult",
    "TokenCounter",
    "item_tokens",
    "order_key",
    "select_items",
]