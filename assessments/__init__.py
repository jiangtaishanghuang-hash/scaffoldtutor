"""前测/自评：把"起点声明"变成可追溯的证据。

三条边界写死在这里，后续卡不要绕开：
1. 判定在后端完成（读 `curriculum/path_rules.yaml`），不接受调用方传判定结果——
   否则前端一改，摘要和路径调整跟着变，无法复算。
2. 每个 (回合, 知识点) 只保留最新一次判定：反复提交不该把证据堆成噪声。
3. 前测不推进回合状态（落 `ASSESSMENT` 非迁移事件），也不直接改计划。

子模块按需导入（`assessments.rules` / `assessments.service` / `assessments.store`），
包级 __init__ 不做 eager import，避免 service ↔ rules 的循环。
"""

from __future__ import annotations

from assessments.enums import AssessmentErrorCode, AssessmentLevel
from assessments.errors import AssessmentError
from assessments.models import AssessmentRow, Judgement, QuestionResult

__all__ = [
    "AssessmentError",
    "AssessmentErrorCode",
    "AssessmentLevel",
    "AssessmentRow",
    "Judgement",
    "QuestionResult",
]
