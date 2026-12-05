"""提示文本的模型化生成（S2）。

设计取舍：模型只负责"措辞"，安全由既有三道闸兜底。

- 没有配置模型（与计划生成共用 `PLAN_MODEL_*`）→ 直接返回 None，
  调用方回落到 `skills/hint.yaml` 的静态文案，链路不依赖网络；
- 模型调用失败/超时/返回空 → 同样回落，课堂不因上游抖动中断；
- 模型返回的文本**仍要**过 `gate/safety.py` 的三道闸：被拦下时改发
  静态 fallback，并如实落 `HINT_REJECTED`（泄露率分母照常统计）。

也就是说：接入模型不会降低安全标准，只是把提示从"三条写死"变成
"按卡点生成"，且失败一律可见地降级。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from infra.model_http import OpenAICompatHttpClient

if TYPE_CHECKING:  # pragma: no cover - 仅类型
    from gate.models import HintMaterial

logger = logging.getLogger(__name__)

HINT_MODEL_TIMEOUT_S = 15.0
HINT_MODEL_MAX_CHARS = 80

_LEVEL_HINTS = {1: "方向", 2: "定位", 3: "线索"}
_STYLE_GUIDANCE = {
    "examples_first": "优先用一个极短的熟悉例子引出思路，再让学生自己迁移。",
    "step_by_step": "把提示写成当前最小的一步，引导学生继续推理。",
    "concise": "用尽可能简短的措辞表达一个可操作动作。",
}

_SYSTEM_PROMPT = (
    "你是中学教师的课堂助手。针对学生的卡点，只给一条“方向性”提示："
    "不超过 60 个汉字，只提一个可操作的小动作，用一句口语化的话，"
    "不要寒暄、不要编号。"
    "严禁：给出代码、给出完整解题步骤、给出最终答案或结论值。"
)


def _client() -> OpenAICompatHttpClient:
    return OpenAICompatHttpClient()


def generate_hint(
    *,
    topic: str | None,
    node_ref: str | None,
    level: int,
    material: HintMaterial | None = None,
    explanation_style: str = "step_by_step",
) -> str | None:
    """尝试让模型写一条提示；不可用或失败时返回 None（调用方回落静态文案）。"""
    client = _client()
    if not client.configured:
        return None

    level_text = _LEVEL_HINTS.get(level, "方向")
    focus = node_ref.strip() if isinstance(node_ref, str) and node_ref.strip() else "当前步骤"
    subject = topic.strip() if isinstance(topic, str) and topic.strip() else "当前主题"
    style_guidance = _STYLE_GUIDANCE.get(
        explanation_style, _STYLE_GUIDANCE["step_by_step"]
    )
    prompt = (
        f"学习主题：{subject}\n"
        f"卡住的步骤：{focus}\n"
        f"这一条要给的提示级别：{level_text}"
        f"（{level}/3，级别越高越靠近具体线索，但仍不得给答案）\n"
        f"学生偏好的讲解方式：{style_guidance}\n"
        "请只输出这一条提示本身。"
    )

    try:
        response = client.complete(
            [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            timeout_s=HINT_MODEL_TIMEOUT_S,
        )
    except Exception as exc:  # noqa: BLE001 - 任何上游异常都降级，不打断课堂
        logger.warning("hint model call failed, falling back: %s", type(exc).__name__)
        return None

    text = response.text.strip()
    if not text:
        logger.info("hint model returned empty text, falling back")
        return None
    logger.info(
        "hint model generated level=%s model=%s elapsed_ms=%s",
        level,
        response.model_id,
        response.elapsed_ms,
    )
    return text


__all__ = ["HINT_MODEL_MAX_CHARS", "HINT_MODEL_TIMEOUT_S", "generate_hint"]
