"""学生提交物：把"学生自己写的东西"变成可编号的证据。

设计约束：
- 正文只进 `submissions` 表，事件里只存引用与体量（事件流会被回放与导出，
  不该顺手把学生原文复制进去）；
- 提交不改变回合状态（`WORK_SUBMITTED` 是非迁移事件）——状态只由步骤推进；
- 证据目录按"提交物 → 步骤 → 过程事件"编号，批改默认引用最具体的那几条。
"""

from submissions.errors import SubmissionError
from submissions.models import SubmissionRow
from submissions.service import list_for_student, list_for_teacher, record_submission

__all__ = [
    "SubmissionError",
    "SubmissionRow",
    "list_for_student",
    "list_for_teacher",
    "record_submission",
]
