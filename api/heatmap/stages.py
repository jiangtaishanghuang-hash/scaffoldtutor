"""卡点阶段口径：枚举、事件类型→阶段映射与聚合白名单。

聚合口径三值与工作流阶段无关：同一事件类型唯一映射到一个卡点阶段，
新增事件类型时必须在本文件同步登记（可维护性 4.4.1）。
本文件不写 SQL、不读 HTTP 上下文。
"""

from __future__ import annotations

from enum import StrEnum

from scheduler.enums import TurnEvent


class HeatmapStage(StrEnum):
    HINT = "hint"
    PRACTICE = "practice"
    GATE = "gate"


# 事件类型 → 卡点阶段（一对一映射；新增事件类型必须在此同步登记）
EVENT_TO_STAGE: dict[TurnEvent, HeatmapStage] = {
    TurnEvent.HINT_SHOWN: HeatmapStage.HINT,
    TurnEvent.STEP_FAILED: HeatmapStage.PRACTICE,
    TurnEvent.GATE_REJECTED: HeatmapStage.GATE,
}

# 可聚合的事件类型白名单（聚合 SQL 的 IN 列表来源）
HEATMAP_EVENT_TYPES: frozenset[str] = frozenset(
    event.value for event in EVENT_TO_STAGE
)

# 阶段 → 事件类型集合（供下钻 stage 参数反查过滤条件；
# 客户端不得直接指定事件类型，只能按阶段过滤）
STAGE_TO_EVENT_TYPES: dict[HeatmapStage, frozenset[TurnEvent]] = {
    stage: frozenset(
        event for event, mapped in EVENT_TO_STAGE.items() if mapped is stage
    )
    for stage in HeatmapStage
}