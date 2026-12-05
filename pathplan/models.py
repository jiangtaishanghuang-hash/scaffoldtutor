from __future__ import annotations

from dataclasses import dataclass, field

from pathplan.enums import PathAction


@dataclass(frozen=True)
class PathActionItem:
    node_ref: str
    title: str | None
    action: PathAction
    level: str
    reason: str


@dataclass(frozen=True)
class PathAdjustmentRow:
    adjustment_id: str
    turn_id: str
    version: int
    state: str
    actions: tuple[PathActionItem, ...] = field(default_factory=tuple)
    summary_snapshot: dict[str, str] = field(default_factory=dict)
    preference_snapshot: dict[str, object] = field(default_factory=dict)
    created_by: str = ""
    created_at: str = ""
    decided_by: str | None = None
    decided_at: str | None = None
    note: str | None = None
