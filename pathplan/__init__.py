"""P3 路径调整：把"每个知识点到哪了"翻译成"下一步做什么"，并由教师批准。

三条边界：
1. 建议是算出来的，不是存出来的：`planner.decide_actions` 是纯函数，
   同样的摘要 + 同样的规则必然得到同样的动作序列。
2. 调整与计划版本分开存：回滚计划不应该连带撤销教师对路径的判断
   （见 docs/PLAN-个性化学习路径.md §9.4）。
3. 批准才生效：`proposed` 只是建议，教师 `approve` 后才写事件与状态；
   学生端看到的是"待教师确认"，不是已生效的路径。
"""

from __future__ import annotations

from pathplan.enums import PathAction, PathAdjustmentState
from pathplan.models import PathActionItem, PathAdjustmentRow

__all__ = ["PathAction", "PathActionItem", "PathAdjustmentRow", "PathAdjustmentState"]
