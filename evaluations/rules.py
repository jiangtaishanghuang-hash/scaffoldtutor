"""规则预批改（B2 降级路径）：不依赖模型，只用教学事实给出可解释草稿。

降级草稿的硬约束（`.codeartsdoer/specs/evaluation_breaker/spec.md` 5.2.1）：
1. 熔断 OPEN / 证据类失败 / 状态不可读时，必须产出降级草稿，而不是报错；
2. 降级路径禁止任何模型调用；
3. 降级草稿的评分必须为空（不给"看起来像结论"的数字），结论由教师终审；
4. 规则自身也无法给结论时，仍要落一条"材料不足/待人工"的草稿。

因此本模块只做确定性统计：数执行图里的步骤、找卡点、给下一步建议。
"""

from __future__ import annotations

import sqlite3

from evaluations.models import RuleDraft


def rule_draft(conn: sqlite3.Connection, turn_id: str) -> RuleDraft:
    rows = conn.execute(
        "SELECT node_ref, status FROM steps WHERE turn_id = ? ORDER BY order_no",
        (turn_id,),
    ).fetchall()
    if not rows:
        return RuleDraft(
            comment=None,
            feedback="材料不足：该回合还没有执行图，待人工补充材料后复核。",
            material_insufficient=True,
        )

    total = len(rows)
    done = sum(1 for row in rows if str(row["status"]) == "DONE")
    pending = next(
        (str(row["node_ref"]) for row in rows if str(row["status"]) != "DONE"),
        None,
    )
    if pending is None:
        comment = (
            f"规则预批改（未调用模型）：执行图 {done}/{total} 个步骤全部完成。"
            "评分需要教师对照证据终审后填写。"
        )
        feedback = "全部步骤已完成，建议对照证据复盘关键决策（为什么这么做）。"
        return RuleDraft(comment=comment, feedback=feedback, material_insufficient=False)

    comment = (
        f"规则预批改（未调用模型）：完成 {done}/{total} 个步骤，"
        f"当前卡在「{pending}」。评分需要教师对照证据终审后填写。"
    )
    feedback = f"下一步建议：完成「{pending}」并提交可核对的证据。"
    return RuleDraft(comment=comment, feedback=feedback, material_insufficient=False)
