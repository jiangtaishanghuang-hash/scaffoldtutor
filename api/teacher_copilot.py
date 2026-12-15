"""教师端 AI 助手：班级周报、卡点干预、备课单。

三类都是一次只读生成：读现有 report/heatmap/progress，调模型，失败回退规则文案。
不写库、不改回合状态；source='model'|'rule' 明确区分，避免把规则伪装成模型。
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone

from infra.model_http import ChatMessage, ModelUnavailable, OpenAICompatHttpClient
from reports.class_report import build_report

logger = logging.getLogger(__name__)

TIMEOUT_S = 20.0
MAX_TOKENS = 700

REPORT_PROMPT = (
    "你是 ScaffoldTutor 的教研助手。只依据给定的班级周报计数，给教师写一份可执行的周报分析。"
    "输出严格 JSON：{\"summary\":\"80-140字\",\"findings\":[\"3条发现\"],"
    "\"actions\":[\"2-3条下周动作\"],\"focus_students\":[{\"display_name\":\"\",\"reason\":\"\"}],"
    "\"focus_nodes\":[{\"node_ref\":\"\",\"title\":\"\",\"reason\":\"\"}]}。"
    "不得编造数字；发现必须能对应给定计数；不要 Markdown、代码块。"
)

INTERVENTION_PROMPT = (
    "你是 ScaffoldTutor 的课堂干预助手。只依据给定班级某个知识点的提示等级分布、"
    "学生状态与人数，给教师 2-3 条可立即执行的干预建议。"
    "输出严格 JSON：{\"summary\":\"60-100字\",\"actions\":[\"2-3条\"]}。"
    "建议要区分：重讲概念、给一级提示、同伴互助、分层练习；不得编造学生姓名或数据。"
)

LESSON_PROMPT = (
    "你是 ScaffoldTutor 的备课助手。依据班级当前计划与卡点情况，为教师生成一份可编辑的备课单。"
    "输出严格 JSON：{\"class_summary\":\"60-100字\",\"objectives\":[\"2-3条\"],"
    "\"key_points\":[\"2-3条\"],\"questions\":[\"3个课堂提问\"],"
    "\"differentiation\":[\"2条分层安排\"],\"exit_ticket\":\"1道出口题\","
    "\"evidence\":\"教师课后看什么证据\"}。不得编造班级数据；数学用 Unicode 纯文本。"
)


class CopilotError(Exception):
    def __init__(self, code: str, status: int, message: str) -> None:
        self.code = code
        self.status = status
        self.message = message
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class ClassReportAI:
    class_id: str
    days: int
    source: str
    model_id: str
    summary: str
    findings: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    focus_students: list[dict[str, str]] = field(default_factory=list)
    focus_nodes: list[dict[str, str]] = field(default_factory=list)
    generated_at: str = ""


@dataclass(frozen=True, slots=True)
class InterventionAI:
    class_id: str
    node_ref: str
    title: str
    source: str
    model_id: str
    summary: str
    hint_levels: list[dict[str, int]] = field(default_factory=list)
    status_counts: list[dict[str, object]] = field(default_factory=list)
    student_count: int = 0
    students: list[dict[str, object]] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    generated_at: str = ""


@dataclass(frozen=True, slots=True)
class LessonDraft:
    class_id: str
    topic: str
    source: str
    model_id: str
    class_summary: str
    objectives: list[str] = field(default_factory=list)
    key_points: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    differentiation: list[str] = field(default_factory=list)
    exit_ticket: str = ""
    evidence: str = ""
    generated_at: str = ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean(value: object, limit: int = 240) -> str:
    text = str(value or "").replace("\\ufffd", "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text).strip()
    return text[:limit]


def _parse(text: str) -> dict[str, object] | None:
    raw = _clean(text, 8000)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start : end + 1])
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _strings(value: object, limit: int = 5, max_len: int = 160) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value[:limit]:
        text = _clean(item, max_len)
        if text:
            out.append(text)
    return out


def _model_json(prompt: str, context: str) -> tuple[dict[str, object] | None, str]:
    client = OpenAICompatHttpClient()
    if not client.configured:
        return None, ""
    try:
        response = client.complete(
            [ChatMessage("system", prompt), ChatMessage("user", context)],
            timeout_s=TIMEOUT_S,
            max_tokens=MAX_TOKENS,
            temperature=0.3,
        )
        return _parse(response.text), response.model_id
    except (TimeoutError, ModelUnavailable) as exc:
        logger.warning("teacher copilot model failed: %s", exc)
    except Exception:  # noqa: BLE001 - 模型层任何异常都回退规则文案
        logger.exception("teacher copilot model unexpected error")
    return None, ""


def _class_name(conn: sqlite3.Connection, class_id: str) -> str:
    row = conn.execute("SELECT name FROM classes WHERE class_id = ?", (class_id,)).fetchone()
    if row is None:
        raise CopilotError("CLASS_NOT_FOUND", 404, "class not found")
    return str(row["name"])


def generate_class_report_ai(
    conn: sqlite3.Connection, *, class_id: str, days: int = 7
) -> ClassReportAI:
    report = build_report(conn, class_id=class_id, days=days)
    cls = _class_name(conn, class_id)
    nodes = sorted(report.nodes, key=lambda item: (-item.hints, item.node_ref))[:3]
    students = sorted(report.students, key=lambda item: (-(item.hints + item.failed), item.display_name))[:3]
    node_lines = "\n".join(
        f"- {item.title}（{item.node_ref}）：提示 {item.hints}，未通过 {item.failed}，完成 {item.completed}"
        for item in nodes
    ) or "- 暂无节点事件"
    student_lines = "\n".join(
        f"- {item.display_name}：提示 {item.hints}，未通过 {item.failed}，完成 {item.completed}"
        for item in students
    ) or "- 暂无学生事件"
    context = (
        f"班级：{cls}\n窗口：{report.start_date} 至 {report.end_date}（{days} 天）\n"
        f"学生 {report.student_count} 人，活跃 {report.active_students} 人；"
        f"回合 {report.turns}，完成步数 {report.completed}，提示 {report.hints}，"
        f"未通过 {report.failed}，提交 {report.submissions}，确认评价 {report.confirmed_evaluations}。\n"
        f"卡点节点：\n{node_lines}\n重点关注学生：\n{student_lines}\n"
        "请给周报分析。"
    )
    data, model_id = _model_json(REPORT_PROMPT, context)
    if data:
        summary = _clean(data.get("summary"), 500)
        findings = _strings(data.get("findings"), 4)
        actions = _strings(data.get("actions"), 4)
        focus_students = [
            {"display_name": _clean(x.get("display_name"), 40), "reason": _clean(x.get("reason"), 120)}
            for x in data.get("focus_students", [])
            if isinstance(x, dict) and _clean(x.get("display_name"))
        ][:3] if isinstance(data.get("focus_students"), list) else []
        focus_nodes = [
            {"node_ref": _clean(x.get("node_ref"), 40), "title": _clean(x.get("title"), 80), "reason": _clean(x.get("reason"), 120)}
            for x in data.get("focus_nodes", [])
            if isinstance(x, dict) and _clean(x.get("node_ref"))
        ][:3] if isinstance(data.get("focus_nodes"), list) else []
        if summary and findings and actions:
            return ClassReportAI(
                class_id=class_id, days=days, source="model", model_id=model_id,
                summary=summary, findings=findings, actions=actions,
                focus_students=focus_students, focus_nodes=focus_nodes, generated_at=_now(),
            )
        logger.warning("teacher report model returned incomplete payload class=%s", class_id)

    # 规则回退：只复述计数，不给假结论
    top = nodes[0] if nodes else None
    summary = (
        f"本周 {report.student_count} 名学生中 {report.active_students} 人活跃，"
        f"完成 {report.completed} 步、要过 {report.hints} 次提示。"
        + (f"最集中的卡点是「{top.title}」（提示 {top.hints} 次）。" if top else "暂无节点级卡点。")
    )
    findings = [
        f"提示集中在{top.title}，提示 {top.hints} 次、未通过 {top.failed} 次。" if top else "本周没有节点级提示数据。",
        f"提交物 {report.submissions} 份，确认评价 {report.confirmed_evaluations} 份。",
        f"活跃学生 {report.active_students}/{report.student_count} 人。",
    ]
    actions = [
        f"下节课先处理「{top.title}」，用 5 分钟重讲并给一级提示。" if top else "先让学生完成一个回合，积累卡点数据。",
        "把提示次数最多的 2-3 名学生拉进小组，做一次同伴讲解。",
        "课后看本周提交物与确认评价，决定是否调整下一轮计划。",
    ]
    return ClassReportAI(
        class_id=class_id, days=days, source="rule", model_id="", summary=summary,
        findings=findings, actions=actions,
        focus_students=[
            {"display_name": item.display_name, "reason": f"提示 {item.hints} 次，未通过 {item.failed} 次"}
            for item in students
        ],
        focus_nodes=[
            {"node_ref": item.node_ref, "title": item.title, "reason": f"提示 {item.hints} 次"}
            for item in nodes
        ],
        generated_at=_now(),
    )


def _node_title(conn: sqlite3.Connection, class_id: str, node_ref: str) -> str:
    row = conn.execute(
        "SELECT json_extract(pv.plan_content, '$.nodes') AS nodes "
        "FROM plan_versions pv JOIN turns t ON t.turn_id = pv.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND pv.status = 'applied' "
        "ORDER BY pv.created_at DESC LIMIT 1",
        (class_id,),
    ).fetchone()
    if row and row["nodes"]:
        try:
            for item in json.loads(row["nodes"]):
                if isinstance(item, dict) and item.get("node_ref") == node_ref:
                    return str(item.get("title") or node_ref)
        except (TypeError, ValueError):
            pass
    return node_ref


def generate_intervention_ai(
    conn: sqlite3.Connection, *, class_id: str, node_ref: str
) -> InterventionAI:
    _class_name(conn, class_id)
    title = _node_title(conn, class_id, node_ref)
    level_rows = conn.execute(
        "SELECT CAST(COALESCE(json_extract(e.payload, '$.hint_level'), json_extract(e.payload, '$.level')) AS INTEGER) AS level, COUNT(*) AS n "
        "FROM events e JOIN turns t ON t.turn_id = e.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND e.type = 'HINT_SHOWN' "
        "AND json_extract(e.payload, '$.node_ref') = ? "
        "GROUP BY level ORDER BY level",
        (class_id, node_ref),
    ).fetchall()
    hint_levels = [
        {"level": int(row["level"]), "count": int(row["n"])}
        for row in level_rows if row["level"] is not None
    ]
    student_rows = conn.execute(
        "SELECT a.user_id AS student_id, a.display_name AS display_name, s.status AS status, "
        "COUNT(DISTINCT CASE WHEN e.type = 'HINT_SHOWN' THEN e.event_id END) AS hints "
        "FROM steps s JOIN turns t ON t.turn_id = s.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "LEFT JOIN events e ON e.turn_id = t.turn_id "
        "AND json_extract(e.payload, '$.node_ref') = s.node_ref "
        "AND e.type = 'HINT_SHOWN' "
        "WHERE a.class_id = ? AND s.node_ref = ? "
        "GROUP BY a.user_id, a.display_name "
        "ORDER BY hints DESC, a.display_name",
        (class_id, node_ref),
    ).fetchall()
    students = [
        {"student_id": str(row["student_id"]), "display_name": str(row["display_name"]),
         "status": str(row["status"]), "hints": int(row["hints"])}
        for row in student_rows
    ]
    # 同一学生可能在同一知识点有多个回合/步骤；SQL 的 GROUP BY 已经按学生合并，
    # 但 sqlite 会选择任意一行的 s.status。这里按“完成 > 进行中 > 待开始”收敛，
    # 确保 student_count 与 status_counts 的口径都按“去重学生”计算。
    by_student: dict[str, dict[str, object]] = {}
    for row in conn.execute(
        "SELECT a.user_id AS student_id, a.display_name AS display_name, s.status AS status "
        "FROM steps s JOIN turns t ON t.turn_id = s.turn_id "
        "JOIN accounts a ON a.user_id = t.student_id "
        "WHERE a.class_id = ? AND s.node_ref = ?",
        (class_id, node_ref),
    ).fetchall():
        sid = str(row["student_id"])
        current = by_student.get(sid)
        status = str(row["status"])
        rank = {"PENDING": 0, "RUNNING": 1, "DONE": 2}
        if current is None or rank.get(status, 0) > rank.get(str(current["status"]), 0):
            by_student[sid] = {
                "student_id": sid,
                "display_name": str(row["display_name"]),
                "status": status,
            }
    for item in students:
        merged = by_student.get(str(item["student_id"]))
        if merged is not None:
            item["status"] = str(merged["status"])
    status_counts = [
        {
            "status": status,
            "count": sum(1 for item in students if item["status"] == status),
        }
        for status in ("PENDING", "RUNNING", "DONE")
    ]
    status_counts = [item for item in status_counts if item["count"] > 0]
    total_hints = sum(item["count"] for item in hint_levels)
    context = (
        f"班级：{_class_name(conn, class_id)}\n知识点：{title}（{node_ref}）\n"
        f"提示等级分布：{json.dumps(hint_levels, ensure_ascii=False)}\n"
        f"学生状态分布：{json.dumps(status_counts, ensure_ascii=False)}\n"
        f"学生数：{len(students)}；提示总数：{total_hints}\n"
        f"学生明细（最多 8 条）：{json.dumps(students[:8], ensure_ascii=False)}\n"
        "请给课堂干预建议。"
    )
    data, model_id = _model_json(INTERVENTION_PROMPT, context)
    if data:
        summary = _clean(data.get("summary"), 300)
        actions = _strings(data.get("actions"), 4)
        if summary and actions:
            return InterventionAI(
                class_id=class_id, node_ref=node_ref, title=title, source="model", model_id=model_id,
                summary=summary, hint_levels=hint_levels, status_counts=status_counts,
                student_count=len(students), students=students[:8], actions=actions, generated_at=_now(),
            )
    top_level = max(hint_levels, key=lambda x: x["count"]) if hint_levels else None
    summary = (
        f"「{title}」共 {total_hints} 次提示，涉及 {len(students)} 名学生。"
        + (f"最常用的是 L{top_level['level']} 提示（{top_level['count']} 次）。" if top_level else "暂无提示等级数据。")
    )
    actions = [
        f"先用 3 分钟重讲「{title}」的关键一步，再让学生复述。",
        "对提示次数最多的 2-3 名学生，先给 L1 提示，不直接给答案。",
        "安排一次同伴讲解：让已完成的学生讲步骤，教师只补边界。",
    ]
    return InterventionAI(
        class_id=class_id, node_ref=node_ref, title=title, source="rule", model_id="",
        summary=summary, hint_levels=hint_levels, status_counts=status_counts,
        student_count=len(students), students=students[:8], actions=actions, generated_at=_now(),
    )


def generate_lesson_draft(conn: sqlite3.Connection, *, class_id: str, topic: str) -> LessonDraft:
    report = build_report(conn, class_id=class_id, days=7)
    cls = _class_name(conn, class_id)
    nodes = sorted(report.nodes, key=lambda item: (-item.hints, item.node_ref))[:3]
    node_text = "、".join(f"{item.title}（提示 {item.hints}）" for item in nodes) or "暂无节点数据"
    context = (
        f"班级：{cls}；学生 {report.student_count} 人，活跃 {report.active_students} 人。\n"
        f"本周回合 {report.turns}，完成步数 {report.completed}，提示 {report.hints}，未通过 {report.failed}。\n"
        f"卡点节点：{node_text}\n课题：{topic}\n请生成备课单。"
    )
    data, model_id = _model_json(LESSON_PROMPT, context)
    if data:
        objectives = _strings(data.get("objectives"), 4)
        key_points = _strings(data.get("key_points"), 4)
        questions = _strings(data.get("questions"), 5)
        differentiation = _strings(data.get("differentiation"), 4)
        exit_ticket = _clean(data.get("exit_ticket"), 300)
        evidence = _clean(data.get("evidence"), 200)
        summary = _clean(data.get("class_summary"), 300)
        if objectives and key_points and questions and exit_ticket:
            return LessonDraft(
                class_id=class_id, topic=topic, source="model", model_id=model_id,
                class_summary=summary, objectives=objectives, key_points=key_points,
                questions=questions, differentiation=differentiation,
                exit_ticket=exit_ticket, evidence=evidence, generated_at=_now(),
            )
    top = nodes[0] if nodes else None
    return LessonDraft(
        class_id=class_id, topic=topic, source="rule", model_id="",
        class_summary=(
            f"{cls} 本周 {report.active_students}/{report.student_count} 人活跃，"
            f"提示 {report.hints} 次。" + (f"最卡的是「{top.title}」。" if top else "")
        ),
        objectives=[f"能说出「{topic}」的核心步骤", "能在提示下完成一道基础题", "能检查并说明自己的易错点"],
        key_points=[f"{topic} 的关键条件", "第一步到第二步的过渡", "结果检查"],
        questions=[f"「{topic}」第一步先做什么？", "哪一步最容易错？为什么？", "做完后怎么检查？"],
        differentiation=["基础层：给步骤卡和 L1 提示", "进阶层：独立完成并讲给同伴"],
        exit_ticket=f"用一句话写出「{topic}」的解题步骤，并做一道最基础的检查题。",
        evidence="看学生出口题、提示等级分布和是否主动复述步骤。",
        generated_at=_now(),
    )


__all__ = [
    "ClassReportAI", "CopilotError", "InterventionAI", "LessonDraft",
    "generate_class_report_ai", "generate_intervention_ai", "generate_lesson_draft",
]
