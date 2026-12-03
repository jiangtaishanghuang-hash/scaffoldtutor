"""班级周报：只读聚合，不落表、不推断进步。"""

from __future__ import annotations

from reports.class_report import (
    DEFAULT_REPORT_DAYS,
    MAX_REPORT_DAYS,
    ClassReport,
    StudentReport,
    build_report,
)

__all__ = [
    "DEFAULT_REPORT_DAYS",
    "MAX_REPORT_DAYS",
    "ClassReport",
    "StudentReport",
    "build_report",
]
