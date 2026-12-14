"""学生端学习建议：基于当前计划、步骤状态与学习偏好调用模型。

建议是一次只读生成，不改变回合状态、不写事件。模型不可用时退化为
规则文案，并在响应里明确 ``source='rule'``，避免把规则建议伪装成模型输出。
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

from api import preferences_service
from api.db import get_connection
from infra.model_http import ChatMessage, ModelUnavailable, OpenAICompatHttpClient
from plan_version import service

logger = logging.getLogger(__name__)

ADVICE_MODEL_TIMEOUT_S = 15.0
ADVICE_MODEL_MAX_TOKENS = 500
ADVICE_MAX_CHARS = 600

ADVICE_SYSTEM_PROMPT = (
    "你是 ScaffoldTutor 的学习建议助手。请只根据学生当前计划、步骤状态和学习偏好，"
    "给一条本周学习建议。要求：120-180 个汉字；先指出 1-2 个最该补的点，"
    "再给一个今天就能执行的小动作；不要直接给作业答案，不要编造学生数据；"
    "数学表达用 Unicode 纯文本，例如 y = ax² + bx + c、x = -b/(2a)，"
    "不要用 Markdown 代码块、反引号或 LaTeX。"
)


class AdviceError(Exception):
    def __init__(self, code: str, status: int, message: str) -> None:
        self.code = code
        self.status = status
        self.message = message
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class Advice:
    text: str
    source: str
    model_id: str
    weak_nodes: list[dict[str, str]]
    generated_at: str


def _clean_text(text: str) -> str:
    cleaned = text.encode("utf-8", "ignore").decode("utf-8")
    cleaned = cleaned.replace("\\ufffd", "").strip()
    return cleaned[:ADVICE_MAX_CHARS]


def _step_title(node_ref: str, titles: dict[str, str]) -> str:
    return titles.get(node_ref) or node_ref


def _weak_nodes(steps: list[sqlite3.Row], titles: dict[str, str]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    for row in steps:
        if str(row["status"]) == "DONE":
            continue
        result.append(
            {
                "node_ref": str(row["node_ref"]),
                "title": _step_title(str(row["node_ref"]), titles),
                "status": str(row["status"]),
            }
        )
    return result[:3]


def _rule_text(topic: str, weak: list[dict[str, str]], preference_minutes: int) -> str:
    if weak:
        names = "、".join(item["title"] for item in weak[:2])
        return (
            f"这周先补「{names}」。建议每次 {preference_minutes} 分钟，"
            "先用自己的话复述概念，再做一道检查题；卡住时回看先修节点，"
            "不要直接看答案。"
        )
    return (
        f"「{topic}」的计划已经走到收尾。建议用 {preference_minutes} 分钟做一次"
        "完整复盘：写出三个关键步骤，再挑一道错题说明错因；把复盘提交给教师，"
        "作为下一轮计划的依据。"
    )


def _context(
    *,
    turn: sqlite3.Row,
    plan: dict[str, object],
    steps: list[sqlite3.Row],
    preferences: preferences_service.store.UserPreferences,
) -> tuple[str, list[dict[str, str]]]:
    raw_plan = plan.get("plan")
    plan_data = raw_plan if isinstance(raw_plan, dict) else {}
    nodes = [item for item in plan_data.get("nodes", []) if isinstance(item, dict)]
    titles = {
        str(item.get("node_ref")): str(item.get("title") or item.get("node_ref"))
        for item in nodes
        if str(item.get("node_ref") or "").strip()
    }
    weak = _weak_nodes(steps, titles)
    step_lines = "\n".join(
        f"- {row['order_no']}. {_step_title(str(row['node_ref']), titles)}"
        f"（{row['node_ref']}）：{row['status']}"
        for row in steps
    ) or "- 还没有执行图"
    factor_lines = "\n".join(
        f"- {item.get('label')}: {item.get('value')}（{item.get('evidence')}）"
        for item in preferences.habit_factors
        if isinstance(item, dict)
    ) or "- 未提供结构化学习习惯"
    context = (
        f"学生当前主题：{turn['topic']}\n"
        f"当前计划版本：v{plan.get('plan_version')}\n"
        f"步骤状态：\n{step_lines}\n"
        f"讲解偏好：{preferences.explanation_style}；单次时长：{preferences.session_minutes} 分钟\n"
        f"学习目标：{preferences.learning_goal or '未填写'}\n"
        f"学习习惯：{preferences.habit_text or '未填写'}\n"
        f"结构化习惯：\n{factor_lines}\n"
        "请给一条具体、可执行的建议。"
    )
    return context, weak


def _preferences(conn: sqlite3.Connection, user_id: str) -> preferences_service.store.UserPreferences:
    return preferences_service.get_preferences(conn, user_id)


def generate_advice(
    *,
    turn_id: str,
    student_id: str,
    client: OpenAICompatHttpClient | None = None,
) -> Advice:
    conn = get_connection()
    try:
        turn = conn.execute(
            "SELECT turn_id, topic, status FROM turns WHERE turn_id = ? AND student_id = ?",
            (turn_id, student_id),
        ).fetchone()
        if turn is None:
            raise AdviceError("TURN_NOT_FOUND", 404, "turn not found")
        try:
            plan = service.get_current_plan(conn, turn_id)
        except sqlite3.Error as exc:
            raise AdviceError("STORAGE_UNAVAILABLE", 503, "storage read failed") from exc
        if not isinstance(plan, dict) or not plan.get("plan_version"):
            raise AdviceError("PLAN_NOT_READY", 409, "current turn has no plan")
        steps = conn.execute(
            "SELECT node_ref, status, order_no FROM steps WHERE turn_id = ? ORDER BY order_no",
            (turn_id,),
        ).fetchall()
        preferences = _preferences(conn, student_id)
    finally:
        conn.close()

    context, weak = _context(
        turn=turn, plan=plan, steps=steps, preferences=preferences
    )
    model = client or OpenAICompatHttpClient()
    generated_at = datetime.now(timezone.utc).isoformat()

    if model.configured:
        try:
            response = model.complete(
                [ChatMessage("system", ADVICE_SYSTEM_PROMPT), ChatMessage("user", context)],
                timeout_s=ADVICE_MODEL_TIMEOUT_S,
                max_tokens=ADVICE_MODEL_MAX_TOKENS,
                temperature=0.4,
            )
            text = _clean_text(response.text)
            if text:
                return Advice(
                    text=text,
                    source="model",
                    model_id=response.model_id,
                    weak_nodes=weak,
                    generated_at=generated_at,
                )
            logger.warning("advice model returned empty turn=%s", turn_id)
        except TimeoutError:
            logger.warning("advice model timeout turn=%s", turn_id)
        except ModelUnavailable as exc:
            logger.warning("advice model unavailable turn=%s reason=%s", turn_id, exc.reason)

    return Advice(
        text=_rule_text(str(turn["topic"]), weak, preferences.session_minutes),
        source="rule",
        model_id="",
        weak_nodes=weak,
        generated_at=generated_at,
    )


__all__ = ["ADVICE_MAX_CHARS", "ADVICE_SYSTEM_PROMPT", "Advice", "AdviceError", "generate_advice"]
