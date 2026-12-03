"""P2 学习者状态摘要：从已有事实重算"每个知识点现在到哪了"。

三条边界（后续卡不要绕开）：
1. 只读：本包不写库、不改计划、不发事件。摘要是可随算随丢的视图，
   真正的状态仍由 steps / events / submissions / assessments 决定。
2. 可复算：同一份数据算两次必须一样，禁止依赖"当前时间"或随机数做判定。
3. 不跨人：调用方必须先按 `turn_id` 绑定归属，摘要本身不做鉴权。

子模块按需导入（`progress.service` / `progress.models`），包级 __init__ 不做 eager import。
"""

from __future__ import annotations

from progress.enums import ProgressLevel
from progress.models import NodeProgress, ProgressSummary

__all__ = ["NodeProgress", "ProgressLevel", "ProgressSummary"]
