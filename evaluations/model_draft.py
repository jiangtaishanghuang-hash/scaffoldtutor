"""评价草稿的模型生成：只给建议分、评语和下一步反馈。

安全边界：
- 模型只看到当前计划的步骤与证据目录，不接触学生身份；
- 模型必须引用给定的 E 编号；出现未列出的 E 编号或 JSON 不合法，整次生成作废；
- 模型输出不上屏、不落库，先由 service 的引用校验、熔断和教师终审兜底；
- 失败/超时/未配置时不阻塞批改，service 退回确定性规则草稿。
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from dataclasses import dataclass

from evaluations import evidence
from infra.model_http import ChatMessage, ModelUnavailable, OpenAICompatHttpClient

logger = logging.getLogger(__name__)

MODEL_TIMEOUT_S = 20.0
MODEL_MAX_TOKENS = 600
MODEL_MAX_COMMENT = 220
MODEL_MAX_FEEDBACK = 180

MODEL_SYSTEM_PROMPT = (
    "你是 ScaffoldTutor 的批改助手。只依据给定的执行步骤和 E 证据，给一份草稿。"
    "输出严格 JSON：{\"score\": 0-100 的整数, \"comment\": \"评语\", \"feedback\": \"下一步反馈\"}。"
    "硬约束：评语必须引用至少一个给定的 E 编号；不得引用未列出的 E 编号；"
    "不得编造学生没有提交的内容；分数只是建议分，教师会终审；"
    "不要 Markdown、不要代码块、不要额外解释。"
)


@dataclass(frozen=True, slots=True)
class ModelDraft:
    refs: list[str]
    score: int
    comment: str
    feedback: str
    model_id: str


def _clean_text(value: object, limit: int) -> str:
    text = str(value or "").encode("utf-8", "ignore").decode("utf-8").strip()
    text = text.replace("\\ufffd", "")
    return text[:limit]


def _parse_json(text: str) -> dict[str, object] | None:
    raw = text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start : end + 1])
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _context(conn: sqlite3.Connection, turn_id: str, refs: list[str]) -> str | None:
    turn = conn.execute(
        "SELECT topic, status FROM turns WHERE turn_id = ?", (turn_id,)
    ).fetchone()
    if turn is None:
        return None
    steps = conn.execute(
        "SELECT node_ref, status, order_no FROM steps WHERE turn_id = ? ORDER BY order_no",
        (turn_id,),
    ).fetchall()
    catalog = {item.code: item for item in evidence.build_catalog(conn, turn_id)}
    selected = [catalog[code] for code in refs if code in catalog]
    if not selected:
        return None
    step_lines = "\n".join(
        f"- {row['order_no']}. {row['node_ref']}：{row['status']}" for row in steps
    ) or "- 还没有执行图"
    evidence_lines = "\n".join(
        f"- {item.code} | {item.kind} | {item.label}" for item in selected
    )
    return (
        f"学习主题：{turn['topic']}\n"
        f"回合状态：{turn['status']}\n"
        f"执行步骤：\n{step_lines}\n"
        f"可用证据（只能引用这些编号）：\n{evidence_lines}\n"
        "请给建议分、评语和下一步反馈。"
    )


def try_generate(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    proposed_refs: list[str] | None,
    client: OpenAICompatHttpClient | None = None,
) -> ModelDraft | None:
    """尝试生成模型草稿；任何异常/不合规都返回 None，由规则草稿兜底。"""
    catalog = evidence.build_catalog(conn, turn_id)
    if not catalog:
        return None
    refs = list(
        dict.fromkeys(
            list(proposed_refs)
            if proposed_refs is not None
            else [item.code for item in catalog[:3]]
        )
    )
    if not refs or evidence.invalid_refs(catalog, refs):
        return None

    model = client or OpenAICompatHttpClient()
    if not model.configured:
        return None
    context = _context(conn, turn_id, refs)
    if not context:
        return None

    try:
        response = model.complete(
            [ChatMessage("system", MODEL_SYSTEM_PROMPT), ChatMessage("user", context)],
            timeout_s=MODEL_TIMEOUT_S,
            max_tokens=MODEL_MAX_TOKENS,
            temperature=0.2,
        )
        data = _parse_json(response.text)
        if data is None:
            logger.warning("evaluation model returned non-json turn=%s", turn_id)
            return None
        score = data.get("score")
        if not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 100:
            logger.warning("evaluation model bad score turn=%s", turn_id)
            return None
        comment = _clean_text(data.get("comment"), MODEL_MAX_COMMENT)
        feedback = _clean_text(data.get("feedback"), MODEL_MAX_FEEDBACK)
        if not comment or not feedback:
            return None
        cited = set(re.findall(r"E\d+", comment))
        if not cited:
            logger.warning("evaluation model comment cites no evidence turn=%s", turn_id)
            return None
        if cited - set(refs):
            logger.warning("evaluation model invented evidence turn=%s", turn_id)
            return None
        return ModelDraft(
            refs=refs,
            score=score,
            comment=comment,
            feedback=feedback,
            model_id=response.model_id,
        )
    except TimeoutError:
        logger.warning("evaluation model timeout turn=%s", turn_id)
    except ModelUnavailable as exc:
        logger.warning("evaluation model unavailable turn=%s reason=%s", turn_id, exc.reason)
    return None


__all__ = ["MODEL_SYSTEM_PROMPT", "ModelDraft", "try_generate"]
