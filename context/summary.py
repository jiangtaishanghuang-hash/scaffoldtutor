"""可注入的摘要能力与零依赖默认实现。"""

from __future__ import annotations

import hashlib
from typing import Protocol, Sequence

from context.budget import TokenCounter, item_tokens
from context.models import ContextItem, ContextKind


class Summarizer(Protocol):
    def summarize(
        self, items: Sequence[ContextItem], budget_tokens: int
    ) -> ContextItem: ...


class DeterministicSummarizer:
    """抽取式摘要：每条取前 N 字符，按 item_id 排序拼接；不调用模型。"""

    def __init__(self, max_chars_per_item: int = 200) -> None:
        self._max_chars = max_chars_per_item

    def summarize(
        self, items: Sequence[ContextItem], budget_tokens: int
    ) -> ContextItem:
        if not items:
            raise ValueError("no items to summarize")
        ordered = sorted(items, key=lambda entry: entry.item_id)
        content = "\n".join(
            entry.content[: self._max_chars] for entry in ordered
        )
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:8]
        return ContextItem(
            item_id=f"summary:{digest}",
            kind=ContextKind.DERIVED,
            role="user",
            content=content,
            priority=max(entry.priority for entry in items),
            droppable=True,
            summarized_from=tuple(entry.item_id for entry in items),
        )


def should_summarize(
    derived_items: Sequence[ContextItem],
    *,
    available_tokens: int,
    counter: TokenCounter,
    ratio: float = 0.8,
) -> bool:
    """派生条目超过可用额度的 80% 时触发一次摘要。"""
    if not derived_items or available_tokens <= 0:
        return False
    total = sum(item_tokens(entry, counter) for entry in derived_items)
    return total > available_tokens * ratio


__all__ = ["DeterministicSummarizer", "Summarizer", "should_summarize"]