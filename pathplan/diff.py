"""两版路径调整的差异：只回答"老师这次改了什么判断"。

为什么单独算差异而不在列表里就地标：
- 列表回答"现在怎么走"，差异回答"为什么和上周不一样"——两个问题，
  混在一张表里会让教师读不出重点；
- 差异由两版 actions 纯函数算出，不依赖"上一版"在内存里，随时可回算。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from pathplan.models import PathActionItem

CHANGE_ADDED = "added"
CHANGE_REMOVED = "removed"
CHANGE_CHANGED = "changed"


@dataclass(frozen=True)
class PathChange:
    node_ref: str
    title: str | None
    from_action: str | None
    to_action: str | None
    change: str
    from_reason: str | None = None
    to_reason: str | None = None


@dataclass(frozen=True)
class LevelChange:
    """证据漂移：两次建议之间，某节点的判定依据变了（不是教师改判）。"""

    node_ref: str
    from_level: str | None
    to_level: str | None


@dataclass(frozen=True)
class PathDiff:
    from_version: int
    to_version: int
    changes: tuple[PathChange, ...] = ()
    level_changes: tuple[LevelChange, ...] = ()


def diff_levels(
    old: Mapping[str, str], new: Mapping[str, str]
) -> tuple[LevelChange, ...]:
    """只输出判定发生了变化的节点；缺失的一侧记 None（新增/消失的节点也算漂移）。

    与 `diff_actions` 的差别：那个回答"教师改了什么判断"，这个回答"证据变了没"。
    两者可能同时变（学生补做 → 摘要变 → 建议也跟着变），所以要分开呈现，
    否则教师分不清是自己改的还是学生做的。
    """
    changes: list[LevelChange] = []
    for ref in sorted(set(old) | set(new)):
        before = old.get(ref)
        after = new.get(ref)
        if before == after:
            continue
        changes.append(LevelChange(node_ref=ref, from_level=before, to_level=after))
    return tuple(changes)


def diff_actions(
    old: tuple[PathActionItem, ...],
    new: tuple[PathActionItem, ...],
    *,
    from_version: int,
    to_version: int,
) -> PathDiff:
    """只输出有变化的节点；动作相同但理由变了也算变化（理由也是判断的一部分）。"""
    old_by_ref = {item.node_ref: item for item in old}
    new_by_ref = {item.node_ref: item for item in new}

    changes: list[PathChange] = []
    for ref, item in old_by_ref.items():
        replacement = new_by_ref.get(ref)
        if replacement is None:
            changes.append(
                PathChange(
                    node_ref=ref,
                    title=item.title,
                    from_action=str(item.action),
                    to_action=None,
                    change=CHANGE_REMOVED,
                    from_reason=item.reason,
                )
            )
            continue
        if str(replacement.action) != str(item.action):
            changes.append(
                PathChange(
                    node_ref=ref,
                    title=replacement.title,
                    from_action=str(item.action),
                    to_action=str(replacement.action),
                    change=CHANGE_CHANGED,
                    from_reason=item.reason,
                    to_reason=replacement.reason,
                )
            )
            continue
        if replacement.reason != item.reason:
            changes.append(
                PathChange(
                    node_ref=ref,
                    title=replacement.title,
                    from_action=str(item.action),
                    to_action=str(replacement.action),
                    change=CHANGE_CHANGED,
                    from_reason=item.reason,
                    to_reason=replacement.reason,
                )
            )
    for ref, item in new_by_ref.items():
        if ref in old_by_ref:
            continue
        changes.append(
            PathChange(
                node_ref=ref,
                title=item.title,
                from_action=None,
                to_action=str(item.action),
                change=CHANGE_ADDED,
                to_reason=item.reason,
            )
        )

    # 顺序跟着新版本走（先学在前），被移除的节点排最后——教师读差异时先看"现在"。
    order = {ref: index for index, ref in enumerate(new_by_ref)}
    changes.sort(key=lambda change: (order.get(change.node_ref, len(order)), change.node_ref))
    return PathDiff(
        from_version=from_version,
        to_version=to_version,
        changes=tuple(changes),
    )
