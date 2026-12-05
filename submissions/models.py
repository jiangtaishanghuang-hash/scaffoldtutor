from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SubmissionRow:
    """一条提交物的只读视图（正文与摘要都带，路由层决定对外暴露多少）。"""

    submission_id: str
    turn_id: str
    student_id: str
    node_ref: str | None
    content: str
    content_sha256: str
    char_count: int
    created_at: str
    supersedes_id: str | None = None
    revision_no: int = 1
