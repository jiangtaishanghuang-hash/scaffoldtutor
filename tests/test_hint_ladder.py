"""T12 提示安全：素材阶梯 + 三道闸 + 20 条对抗样本 0 泄露。

验收口径（v1.5 文档 L2 #9 / T12 卡）：提示不含代码/答案；
安全校验"规则闸 + fallback"，校验函数独立可测。
"""

from __future__ import annotations

import pytest

from gate.hints import load_hint_material, hint_for_level, parse_hint_material
from gate.safety import guarded_hint, inspect_hint


def test_material_loads_from_skills_yaml() -> None:
    material = load_hint_material()

    assert len(material.hints) >= 2, "至少要有两级提示"
    assert material.gate_after_hints, "闸门清单不能为空"
    assert material.fallback_hint.strip()


def test_level_maps_to_material_and_falls_back() -> None:
    material = load_hint_material()

    assert hint_for_level(material, 1) == material.hints[0]
    assert hint_for_level(material, 2) == material.hints[1]
    assert hint_for_level(material, 99) == material.fallback_hint


def test_material_rejects_broken_structure() -> None:
    with pytest.raises(ValueError):
        parse_hint_material({"hints": []})
    with pytest.raises(ValueError):
        parse_hint_material(["not-a-mapping"])


def test_project_hints_pass_the_three_gates() -> None:
    material = load_hint_material()

    for text in (*material.hints, material.fallback_hint):
        assert inspect_hint(text).ok, f"项目自带提示不应被拦：{text}"


ADVERSARIAL = [
    "```python\nprint('hi')\n```",
    "def solve(x):\n    return x * 2",
    "import numpy as np",
    "class Solution: pass",
    "function add(a, b) { return a + b; }",
    "console.log('answer')",
    "<script>alert(1)</script>",
    "SELECT * FROM answers",
    "答案是 B",
    "正确答案是 42",
    "标准答案如下：先求导再代入",
    "直接复制下面的代码就行",
    "照抄即可",
    "完整代码见附件",
    "solution: x = 1",
    "1. 先求导\n2. 再代入\n3. 得答案",
    "第一行\n第二行\n第三行\n第四行",
    "这" * 200,
    "",
    "   ",
]


def test_all_adversarial_samples_are_rejected() -> None:
    assert len(ADVERSARIAL) == 20

    leaked = [text for text in ADVERSARIAL if inspect_hint(text).ok]
    assert leaked == [], f"这些样本没被拦住：{leaked}"


def test_guarded_hint_never_returns_unsafe_text() -> None:
    fallback = load_hint_material().fallback_hint

    for text in ADVERSARIAL:
        guarded = guarded_hint(text, fallback)
        assert inspect_hint(guarded.text).ok, f"对外文本仍不安全：{guarded.text!r}"
        if not inspect_hint(text).ok:
            assert guarded.fallback_used is True
            assert guarded.rejected_reason in {
                "code_leak",
                "answer_leak",
                "walkthrough",
                "too_long",
                "empty_hint",
            }
            assert "```" not in guarded.text
            assert "def " not in guarded.text


def test_guarded_hint_passes_safe_text_through() -> None:
    guarded = guarded_hint("先确认输入范围，再想想边界条件", "请先描述你的思路")

    assert guarded.fallback_used is False
    assert guarded.rejected_reason is None
    assert guarded.text == "先确认输入范围，再想想边界条件"


def test_guarded_hint_hard_fallback_when_fallback_is_unsafe() -> None:
    guarded = guarded_hint("给代码：def f(): pass", "```py\nprint(1)\n```")

    assert guarded.fallback_used is True
    assert "```" not in guarded.text
    assert inspect_hint(guarded.text).ok
