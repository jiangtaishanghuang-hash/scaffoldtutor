from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from docx import Document
from docx.shared import Pt as DPt, RGBColor as DRGB, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn as dqn
from docx.oxml import OxmlElement

ROOT = Path.cwd()
MEDIA = ROOT / "docs" / "media"
MEDIA.mkdir(parents=True, exist_ok=True)
FONT = "C:/Windows/Fonts/msyh.ttc"

# ---------- palette ----------
NAVY = RGBColor(0x0B, 0x1F, 0x3A)
BLUE = RGBColor(0x1F, 0x5F, 0xB8)
CYAN = RGBColor(0x2A, 0x9D, 0x8F)
ORANGE = RGBColor(0xD9, 0x77, 0x06)
GREY = RGBColor(0x5B, 0x66, 0x77)
LIGHT = RGBColor(0xF2, 0xF5, 0xF9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
RED = RGBColor(0xB4, 0x23, 0x18)


# ---------- architecture diagram ----------
def font(sz):
    return ImageFont.truetype(FONT, sz)


W, H = 1800, 1080
img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)


def box(
    x,
    y,
    w,
    h,
    title,
    sub,
    fill,
    outline,
    tfont,
    sfont,
    tcolor=(255, 255, 255),
    scolor=(230, 238, 248),
):
    d.rounded_rectangle(
        [x, y, x + w, y + h], radius=16, fill=fill, outline=outline, width=3
    )
    d.text((x + 20, y + 14), title, font=tfont, fill=tcolor)
    yy = y + 14 + tfont.size + 8
    for line in sub:
        d.text((x + 20, yy), line, font=sfont, fill=scolor)
        yy += sfont.size + 6


tf, sf = font(26), font(18)
# title
d.text(
    (50, 30),
    "ScaffoldTutor 架构：1 个底座 + 3 条业务线 + 1 条成本线",
    font=font(40),
    fill=(11, 31, 58),
)
d.text(
    (50, 92),
    "所有状态变更走事件表；页面只读投影；模型输出必须过校验与权限下推",
    font=font(22),
    fill=(91, 102, 119),
)

# frontend
box(
    50,
    170,
    330,
    250,
    "前端（Vue 3 + Vant 4）",
    [
        "学生端：任务台 / 学习 / 我的",
        "教师端：班级 / 计划 / 评价",
        "SSE 流式课堂 + 时间轴回放",
    ],
    (31, 95, 184),
    (31, 95, 184),
    tf,
    sf,
)
# api
box(
    420,
    170,
    360,
    250,
    "API 层（FastAPI）",
    [
        "统一鉴权：principal + 班级 scope",
        "越权与不存在同码 404",
        "契约三处一致：74 op / 61 path",
    ],
    (42, 157, 143),
    (42, 157, 143),
    tf,
    sf,
)
# state machine
box(
    820,
    170,
    420,
    250,
    "状态机与权限",
    [
        "transitions / guards / payloads",
        "17 类事件；seq 单调；回放一致",
        "计划门禁 opt-in：TR_13 / TR_14",
    ],
    (217, 119, 6),
    (217, 119, 6),
    tf,
    sf,
)
# plan
box(
    1270,
    170,
    460,
    250,
    "计划治理",
    [
        "DAG 校验：环 / 白名单 / 依赖",
        "证据化建议：pin → checkpoint",
        "教师放行：POST /plan/approve",
    ],
    (11, 31, 58),
    (11, 31, 58),
    tf,
    sf,
)

# business row
box(
    50,
    470,
    400,
    220,
    "课堂学情",
    [
        "提示三级 + 强制思考闸门",
        "提示文本三道闸（代码/答案/形状）",
        "班级热力图 / 下钻 / 周报",
    ],
    (42, 157, 143),
    (42, 157, 143),
    tf,
    sf,
)
box(
    480,
    470,
    400,
    220,
    "评价可信",
    ["证据目录 + 持久 pin", "伪造引用 → 熔断 OPEN", "降级批改 + 终审 + 修订链"],
    (180, 60, 40),
    (180, 60, 40),
    tf,
    sf,
)
box(
    910,
    470,
    400,
    220,
    "学情与路径（advisory）",
    ["前测 / 摘要 / 趋势", "路径建议：教师批准后落地", "知识地图 / 班级矩阵"],
    (91, 102, 119),
    (91, 102, 119),
    tf,
    sf,
)
box(
    1340,
    470,
    410,
    220,
    "轻量化与成本",
    ["路由 / 缓存键隔离 / 负缓存", "上下文预算裁剪", "SSE 首帧与成本报表"],
    (31, 95, 184),
    (31, 95, 184),
    tf,
    sf,
)

# data layer
box(
    50,
    760,
    1000,
    230,
    "数据层（SQLite；方言隔离，换 RDS 只改连接串）",
    [
        "turns / events / steps / gates / plan_versions / evaluations / assessments",
        "事件 append-only；回放从事件表重建状态",
        "快照守卫：业务文件零漂移",
    ],
    (11, 31, 58),
    (11, 31, 58),
    tf,
    sf,
)
# model layer
box(
    1090,
    760,
    660,
    230,
    "模型层（OpenAI 兼容）",
    [
        "真实模型：deepseek-flash 单样本已在案",
        "桩模式 / 资料模式：演示与基线可复算",
        "决赛：华为云 MaaS + RDS + Redis（虚线）",
    ],
    (217, 119, 6),
    (217, 119, 6),
    tf,
    sf,
)


# arrows
def arrow(x1, y1, x2, y2, color=(120, 135, 155), w=3):
    d.line([x1, y1, x2, y2], fill=color, width=w)
    import math

    ang = math.atan2(y2 - y1, x2 - x1)
    for s in (-0.5, 0.5):
        d.line(
            [x2, y2, x2 - 18 * math.cos(ang + s), y2 - 18 * math.sin(ang + s)],
            fill=color,
            width=w,
        )


arrow(380, 295, 420, 295)
arrow(780, 295, 820, 295)
arrow(1240, 295, 1280, 295)
arrow(250, 420, 250, 470)
arrow(680, 420, 680, 470)
arrow(1110, 420, 1110, 470)
arrow(1545, 420, 1545, 470)
arrow(550, 690, 550, 760)
arrow(1420, 690, 1420, 760)
img = img.crop((0, 120, W, H))
img.save(MEDIA / "architecture.png")


# ---------- PPT helpers ----------
def set_font(run, size, bold=False, color=NAVY, name="Microsoft YaHei"):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = name
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", name)


def textbox(
    slide,
    x,
    y,
    w,
    h,
    text,
    size=18,
    bold=False,
    color=NAVY,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    set_font(r, size, bold, color)
    return tb


def bullets(slide, x, y, w, h, items, size=16, color=NAVY, gap=6):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        r = p.add_run()
        r.text = ("• " if not it.startswith("—") else "") + it
        set_font(r, size, False, color)
    return tb


def rect(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.2)
    s.shadow.inherit = False
    return s


def header(slide, kicker, title):
    textbox(slide, 0.7, 0.35, 12, 0.4, kicker, 12, True, CYAN)
    textbox(slide, 0.7, 0.7, 12, 0.7, title, 30, True, NAVY)
    ln = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.7), Inches(1.38), Inches(1.2), Inches(0.06)
    )
    ln.fill.solid()
    ln.fill.fore_color.rgb = ORANGE
    ln.line.fill.background()


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
blank = prs.slide_layouts[6]

# S1 cover
s = prs.slides.add_slide(blank)
rect(s, 0, 0, 13.333, 7.5, NAVY)
rect(s, 0, 5.4, 13.333, 0.12, ORANGE)
textbox(
    s,
    0.9,
    1.0,
    3,
    0.4,
    "华为云 AI 应用赛道 · 初赛",
    14,
    True,
    RGBColor(0x7F, 0xD1, 0xC4),
)
textbox(s, 0.9, 1.5, 11.5, 1.2, "ScaffoldTutor", 54, True, WHITE)
textbox(
    s,
    0.9,
    2.6,
    11.5,
    0.8,
    "AI 教学过程的可靠性层",
    34,
    True,
    RGBColor(0xE8, 0xB4, 0x5A),
)
textbox(
    s,
    0.9,
    3.6,
    11.5,
    1.2,
    "AI 建议，教师决定，过程可回放。\n把 AI 的不确定性关进教学管理流程。",
    20,
    False,
    RGBColor(0xD5, 0xDE, 0xEA),
)
textbox(
    s,
    0.9,
    5.85,
    11.5,
    0.5,
    "2026-12-15 · 本地 docker compose 可复现 · 917 passed + 1 skipped / 74 op / 61 path",
    14,
    False,
    RGBColor(0xA8, 0xB8, 0xCC),
)
notes(
    s,
    "开场只说一句：我们不是再做一个聊天机器人，而是让 AI 的教学产出可校验、可干预、可回放。",
)

# S2 problem
s = prs.slides.add_slide(blank)
header(s, "01 / 问题", "AI 进课堂：真正的风险是“错了没人接得住”")
cards = [
    (
        "计划不可执行",
        "模型给的计划可能成环、超纲、依赖缺失，落库即事故",
        "DAG 校验 + 白名单 + 环检测",
    ),
    (
        "过程不可解释",
        "学生被卡住时，教师只看到日志，看不到“卡在哪、为什么”",
        "提示阶梯 + 强制思考 + 热力图",
    ),
    (
        "评价不可信",
        "模型编造证据、越权批改，分数却直接进档案",
        "证据目录 + 熔断 + 降级 + 终审",
    ),
]
for i, (t, d, e) in enumerate(cards):
    x = 0.7 + i * 4.05
    rect(s, x, 1.8, 3.75, 3.6, LIGHT)
    textbox(s, x + 0.3, 2.0, 3.2, 0.5, t, 20, True, RED)
    textbox(s, x + 0.3, 2.6, 3.2, 1.4, d, 15, False, GREY)
    textbox(s, x + 0.3, 4.2, 3.2, 1.0, "→ " + e, 14, True, BLUE)
textbox(
    s,
    0.7,
    5.9,
    11.9,
    0.8,
    "我们的选择：不追求“模型更强”，而是让模型的每个产出都经过状态机、权限与证据的约束。",
    18,
    True,
    NAVY,
)
notes(s, "这一页只讲三个风险，各配一个机制；不要展开技术细节。")

# S3 architecture
s = prs.slides.add_slide(blank)
header(s, "02 / 方案", "1 个底座 + 3 条业务线 + 1 条成本线")
s.shapes.add_picture(
    str(MEDIA / "architecture.png"), Inches(1.23), Inches(1.5), height=Inches(5.8)
)
notes(
    s,
    "架构图从上到下：前端 → API → 状态机 → 业务模块 → 数据/模型。强调所有状态变更写事件表，页面只读投影。",
)

# S4 innovation 1
s = prs.slides.add_slide(blank)
header(s, "03 / 创新一", "计划治理：把“AI 建议、教师决定”写进状态机")
steps = ["生成", "三层校验", "停待确认", "学生驳回/教师代改", "教师放行", "展开执行"]
for i, t in enumerate(steps):
    x = 0.55 + i * 2.1
    rect(s, x, 1.85, 1.85, 0.95, BLUE if i not in (2, 4) else ORANGE)
    textbox(s, x + 0.08, 1.98, 1.7, 0.7, t, 14, True, WHITE, PP_ALIGN.CENTER)
    if i < len(steps) - 1:
        textbox(s, x + 1.86, 2.05, 0.3, 0.5, "›", 22, True, GREY)
bullets(
    s,
    0.7,
    3.2,
    6.0,
    2.55,
    [
        "默认行为不变：不勾选放行的回合仍是生成即 READY；放行是可选开关",
        "放行只能由教师端点触发；学生只能驳回并留言，AI 没有放行工具",
        "放行时才应用待生效版本并首次展开执行图；已开始回合不重建",
        "证据闭环：批改 pin 原文 → 学生修订 → 建议引用提交 → 教师批准后新版本落地（checkpoint 保留主线）",
    ],
    16,
)
bullets(
    s,
    6.9,
    3.2,
    5.9,
    2.2,
    [
        "证据：TR_13 / TR_14；POST /plan/approve；tests/test_plan_approval.py 7 条",
        "版本管理：diff / rollback；未开始回合可安全重建（can_rebuild_steps）",
        "对外口径：可选开启；不声称“所有回合默认门禁”",
    ],
    16,
)
textbox(
    s,
    0.7,
    5.85,
    12,
    0.6,
    "关键句：AI 能把计划写出来，但能不能开始执行，不归 AI 决定。",
    18,
    True,
    ORANGE,
)
notes(s, "重点讲清 opt-in 与“放行才展开执行图”；不要把它讲成步骤级门禁。")

# S5 innovation 2
s = prs.slides.add_slide(blank)
header(s, "04 / 创新二", "课堂学情：提示不是“直接给答案”，而是有代价的脚手架")
bullets(
    s,
    0.7,
    1.8,
    6.2,
    3.6,
    [
        "提示三级：方向 → 方法 → 关键步骤；两级后必须提交思考才给第三级",
        "提示文本过三道闸：代码/答案/形状检测；被闸拦下自动改发兜底",
        "教师看到的不是日志，而是“哪个节点卡住多少人”，可下钻到学生",
        "周报/矩阵：班级发生了什么、谁卡在哪，按 UTC 窗口可复算",
    ],
    17,
)
rect(s, 7.2, 1.9, 5.4, 3.2, LIGHT)
textbox(s, 7.5, 2.1, 4.8, 0.5, "证据链", 17, True, BLUE)
bullets(
    s,
    7.5,
    2.6,
    4.8,
    2.6,
    [
        "gate/ 提示阶梯 + 思考闸门",
        "提示泄露检测：攻击样本 0/20 泄露",
        "热力图 p95：班级 7.1ms / 下钻 8.8ms",
        "回合热力图 p95 8.6ms（纯 SQL 聚合）",
    ],
    15,
)
notes(s, "强调“提示是有代价的”，以及教师视角不是日志而是热力图。")

# S6 innovation 3
s = prs.slides.add_slide(blank)
header(s, "05 / 创新三", "评价可信：分数必须能追到证据，伪造必须熔断")
bullets(
    s,
    0.7,
    1.8,
    6.2,
    3.8,
    [
        "提交物进证据目录，编号 E1..En；批改草稿必须引用真实证据",
        "引用不存在/越权的证据 → 校验失败 → 熔断 OPEN，不硬评",
        "熔断期间走降级批改（规则分），保留终审与申诉入口",
        "每一次改判/熔断/降级都写成事件，时间轴可回放",
        "批改落库带稳定证据 pin；学生修订保留版本，不覆盖原文",
    ],
    17,
)
rect(s, 7.2, 1.9, 5.4, 3.6, LIGHT)
textbox(s, 7.5, 2.1, 4.8, 0.5, "演示里的那一步", 17, True, RED)
textbox(
    s,
    7.5,
    2.6,
    4.8,
    2.6,
    "把草稿引用从 E1 改成 E9\n→ 提交\n→ 熔断 OPEN 横幅\n→ 降级批改 + 终审 60\n→ 学生可见最终分",
    16,
    False,
    NAVY,
)
notes(s, "这一页讲“错误后果设计”，不是讲模型多准。")

# S7 base
s = prs.slides.add_slide(blank)
header(s, "06 / 底座", "事件溯源：状态是事件的投影，回放必须一致")
bullets(
    s,
    0.7,
    1.8,
    6.2,
    3.6,
    [
        "17 类事件、seq 单调；状态变更与事件写入同事务",
        "回放从事件表重建状态；target_seq 可回到任意中间时点",
        "越权与不存在同码 404；教师 scope 按班级下推",
        "契约三处一致：实现 / response_model / api-contract.yaml",
    ],
    17,
)
rect(s, 7.2, 1.9, 5.4, 3.2, LIGHT)
textbox(s, 7.5, 2.1, 4.8, 0.5, "可复算的证据", 17, True, CYAN)
bullets(
    s,
    7.5,
    2.6,
    4.8,
    2.6,
    [
        "917 passed + 1 skipped（全量）",
        "74 operation / 61 path",
        "业务文件快照零漂移",
        "演示脚本从干净库退出码 0",
    ],
    15,
)
notes(s, "底座不抢戏：一句话事件溯源 + 回放一致，然后给数字。")

# S8 demo
s = prs.slides.add_slide(blank)
header(s, "07 / 演示", "3 分钟，四个镜头，全部来自干净库")
rows = [
    (
        "0:15–0:50",
        "计划放行",
        "勾选放行 → 生成 → 待确认 → 驳回 → 教师代改 → 放行 → 3 步",
    ),
    ("0:50–1:25", "提示闸门", "两级提示 → 强制思考 → 第三级；提示过三道闸"),
    ("1:25–2:05", "证据熔断", "E1→E9 → 熔断 → 降级批改 → 终审 60 → 修订 v2"),
    ("2:05–2:40", "时间轴回放", "版本 diff + target_seq 回放，状态一致"),
]
for i, (t, a, b) in enumerate(rows):
    y = 1.8 + i * 1.15
    rect(s, 0.7, y, 1.7, 0.85, NAVY)
    textbox(s, 0.8, y + 0.22, 1.5, 0.5, t, 13, True, WHITE)
    textbox(s, 2.65, y + 0.12, 2.3, 0.6, a, 18, True, BLUE)
    textbox(s, 4.95, y + 0.12, 7.8, 0.7, b, 15, False, GREY)
textbox(
    s,
    0.7,
    6.5,
    12,
    0.5,
    "演示前先跑 demo_gate_walkthrough.py（门禁）与 evidence_loop_walkthrough.py（证据闭环）；看到 ✅ 再录。",
    14,
    False,
    ORANGE,
)
notes(s, "这页就是录屏脚本；提醒自己不要现场赌模型。")

# S9 numbers
s = prs.slides.add_slide(blank)
header(s, "08 / 证据", "每个数字都能用一条命令复算")
metrics = [
    ("917", "passed + 1 skipped", "pytest -q"),
    ("74", "operation", "grep operationId"),
    ("61", "path", "grep '^  /'"),
    ("17", "事件类型", "scheduler/enums.py"),
    ("50.0%", "批改命中", "离线 24 份样本"),
    ("7.1ms", "热力图 p95", "metrics_report"),
]
for i, (v, label, c) in enumerate(metrics):
    x = 0.7 + (i % 3) * 4.1
    y = 1.85 + (i // 3) * 1.9
    rect(s, x, y, 3.75, 1.6, LIGHT)
    textbox(s, x + 0.3, y + 0.15, 3.2, 0.7, v, 30, True, BLUE)
    textbox(s, x + 0.3, y + 0.85, 3.2, 0.4, label, 14, True, NAVY)
    textbox(s, x + 0.3, y + 1.2, 3.2, 0.35, c, 11, False, GREY)
textbox(
    s,
    0.7,
    5.75,
    12,
    0.6,
    "纪律：不手填数字；未实测写“未实测”；真实基线 20 样本已跑（p50 882ms）；修订链可回放。",
    16,
    True,
    ORANGE,
)
notes(
    s,
    "数字页用于收尾；被问 C6 时说：deepseek-flash 20 条查询 + 10 条回放，首字 p50 882ms/p95 1424ms，0 失败。",
)

# S10 roadmap
s = prs.slides.add_slide(blank)
header(s, "09 / 路线", "初赛可复现，决赛上云；不把“计划”说成“已经”")
bullets(
    s,
    0.7,
    1.8,
    6.0,
    3.6,
    [
        "初赛：本地 docker compose；不接云、不伪造云截图",
        "决赛：RDS / Redis / 华为云 MaaS / 对象存储；方言隔离已就绪，只换连接串与实现类",
        "下一步：跨回合档案、CI 远端验证",
    ],
    17,
)
rect(s, 7.2, 1.9, 5.4, 3.2, LIGHT)
textbox(s, 7.5, 2.1, 4.8, 0.5, "边界（主动说）", 17, True, RED)
bullets(
    s,
    7.5,
    2.6,
    4.8,
    2.5,
    [
        "路径建议不自动改执行图，须教师批准",
        "步骤级 gate 未做，也不假装做了",
        "熔断是规则触发，不是模型自省",
        "真实基线样本不足时标注未实测",
    ],
    14,
)
notes(s, "主动划边界是加分项；评委最怕的是过度声明。")

# S11 close
s = prs.slides.add_slide(blank)
rect(s, 0, 0, 13.333, 7.5, NAVY)
textbox(
    s,
    0.9,
    1.2,
    11.5,
    1.0,
    "让 AI 的教学产出，\n可校验、可干预、可回放。",
    40,
    True,
    WHITE,
)
textbox(
    s,
    0.9,
    3.2,
    11.5,
    0.8,
    "ScaffoldTutor · 开源：github.com/jiangtaishanghuang-hash/scaffoldtutor",
    18,
    False,
    RGBColor(0x7F, 0xD1, 0xC4),
)
textbox(
    s,
    0.9,
    4.0,
    11.5,
    0.8,
    "本地一键：docker compose up --build → http://127.0.0.1:8080",
    16,
    False,
    RGBColor(0xD5, 0xDE, 0xEA),
)
textbox(
    s,
    0.9,
    5.6,
    11.5,
    0.6,
    "谢谢，欢迎追问状态机与证据链的细节。",
    18,
    True,
    RGBColor(0xE8, 0xB4, 0x5A),
)
notes(s, "结束页只留一句主张 + 仓库 + 一键命令。")

prs.save(ROOT / "docs" / "defense-deck.pptx")

# ---------- DOCX ----------
doc = Document()
sec = doc.sections[0]
sec.top_margin = Cm(2.2)
sec.bottom_margin = Cm(2.2)
sec.left_margin = Cm(2.4)
sec.right_margin = Cm(2.4)


def dset(run, size=11, bold=False, color=DRGB(0x1A, 0x1A, 0x1A), name="微软雅黑"):
    run.font.size = DPt(size)
    run.bold = bold
    run.font.color.rgb = color
    run.font.name = name
    rPr = run._element.get_or_add_rPr()
    ea = rPr.find(dqn("w:eastAsia"))
    if ea is None:
        ea = rPr.makeelement(dqn("w:eastAsia"), {})
        rPr.append(ea)
    ea.set(dqn("w:eastAsia"), name)


def para(text, size=11, bold=False, color=DRGB(0x1A, 0x1A, 0x1A), space=6, style=None):
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_after = DPt(space)
    r = p.add_run(text)
    dset(r, size, bold, color)
    return p


def h(text, level=1):
    p = doc.add_heading(level=level)
    r = p.add_run(text)
    dset(r, 16 if level == 1 else 13, True, DRGB(0x0B, 0x1F, 0x3A))
    p.paragraph_format.space_before = DPt(10)
    p.paragraph_format.space_after = DPt(6)


def table(headers, rows, widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"

    def _no_split(row):
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))

    def _repeat_header(row):
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:tblHeader"))

    _repeat_header(t.rows[0])
    _no_split(t.rows[0])
    for i, hd in enumerate(headers):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(hd)
        dset(r, 10, True, DRGB(0x0B, 0x1F, 0x3A))
        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for row in rows:
        tr = t.add_row()
        _no_split(tr)
        cells = tr.cells
        for i, val in enumerate(row):
            cells[i].text = ""
            r = cells[i].paragraphs[0].add_run(val)
            dset(r, 10)
    return t


title = doc.add_heading(level=0)
r = title.add_run("ScaffoldTutor：AI 教学过程的可靠性层")
dset(r, 24, True, DRGB(0x0B, 0x1F, 0x3A))
para(
    "提交材料 · 初赛 · 2026-12-06 · 本地 docker compose 可复现",
    10,
    False,
    DRGB(0x5B, 0x66, 0x77),
)

h("一、定位")
para(
    "我们不是再做一个“会讲课的聊天机器人”，而是给 AI 的教学产出加一层可校验、可干预、可回放的管理层：AI 建议，教师决定，过程可回放。"
)
para(
    "底座是事件溯源：每一次状态变更都写入事件表，页面与统计只是事件的投影；回放可以从事件表重建任意时点的状态。业务线有三条：计划治理、课堂学情、评价可信；另有一条轻量化成本线。"
)

h("二、三个创新点")
table(
    ["创新点", "做法", "证据"],
    [
        [
            "计划治理",
            "DAG 三层校验（环 / 白名单 / 依赖）；计划级人工放行可选开启，生成后停 PENDING_GATE；学生可驳回留言，教师可代改后放行；放行时才展开执行图；建议引用提交 pin，教师批准后生成新版本，checkpoint 保留主线",
            "plan/validator.py（13 错误码）、scheduler/transitions.py（TR_13/TR_14）、POST /api/turns/{id}/plan/approve、tests/test_plan_approval.py",
        ],
        [
            "课堂学情",
            "提示三级，两级后强制提交思考；提示文本三道闸；教师看到卡点热力图并可下钻；周报 / 班级矩阵",
            "gate/、GET /api/classes/{id}/heatmap、GET /api/turns/{id}/heatmap、reports/",
        ],
        [
            "评价可信",
            "提交物进证据目录（E 编号）并持久 pin 原文；批改草稿必须引用真实证据；伪造/越权引用触发熔断 OPEN，转降级规则分；终审、改判与修订链留痕",
            "evaluations/evidence.py、evaluations/breaker.py、scheduler 事件表",
        ],
    ],
    [2.6, 8.4, 4.6],
)

h("三、证据闭环（本轮增量）")
para(
    "批改不是“看过就算了”：提交物原文与批改结论同事务 pin 成稳定引用，学生可修订、旧版本保留，教师能看到“第几版、改了什么”。"
)
para(
    "路径建议不再只是标签：建议必须引用某次提交的证据，教师批准后生成新的计划版本；未开始的回合重建执行图，checkpoint 节点保留为主线，已开始的回合不打断。"
)
para(
    "整条链可回放：提交 → 批改 → 修订 → 建议 → 批准 → 继续，全部落在事件表与版本表，脚本 scripts/evidence_loop_walkthrough.py 从干净库走通。"
)

h("四、关键指标（均可复算）")
table(
    ["指标", "值", "复算方式"],
    [
        ["自动化测试", "917 passed + 1 skipped", "pytest -q -p no:cacheprovider"],
        [
            "接口契约",
            "74 operation / 61 path",
            "grep -c operationId；grep -c '^  /' api-contract.yaml",
        ],
        ["事件类型", "17 类", "scheduler/enums.py"],
        [
            "批改差异率",
            "24 份样本平均绝对差异 11.9 分；命中 50.0%",
            "scripts/metrics_report.py（离线演练）",
        ],
        [
            "热力图 p95",
            "班级 7.1ms / 下钻 8.8ms / 回合 8.6ms",
            "scripts/metrics_report.py",
        ],
        [
            "真实模型单样本",
            "计划 3376ms；课堂流首字 2356ms；提示 811ms",
            "deepseek-flash 单次调用（非统计量）",
        ],
        [
            "C6 真实基线（20 样本）",
            "首字 p50 882ms / p95 1424ms；30 次 0 失败；命中 0.333",
            "scripts/lightweight_baseline.py --real --real-samples 20",
        ],
    ],
    [3.6, 6.6, 5.4],
)

h("五、技术实现")
para(
    "后端：Python 3.13 + FastAPI + Pydantic v2 + 原生 sqlite3；显式迁移表 + 补列升级；契约三处一致（路由 / response_model / api-contract.yaml）。"
)
para(
    "状态机：transitions / guards / payloads 三层；事件枚举只增不改；状态变更与事件写入同事务；回放走独立内核，非迁移事件跳过。"
)
para("前端：Vue 3 + Vant 4 + Pinia；学生端 / 教师端分栏；教师页懒加载；SSE 流式课堂。")
para(
    "部署：deploy/docker-compose.yml（web 8080，backend 内部 8000，data/logs volume）；换 RDS/Redis 只改连接串与实现类，方言隔离已就绪。"
)

h("六、可复现")
para(
    "1）一键演示脚本：scripts/demo_walkthrough.py（全链路，含门禁）与 scripts/demo_gate_walkthrough.py（门禁主链），从干净库走真实 HTTP，退出码 0。"
)
para(
    "2）截图与录屏：见 docs/DELIVERY-RUNBOOK.md；纪律是只用干净库 + 真实 API，模型不可用时走资料模式并明说。"
)
para(
    "3）证据闭环脚本：scripts/evidence_loop_walkthrough.py，提交→批改→修订→路径建议→教师批准→继续，退出码 0。"
)
para(
    "4）边界：初赛不上云；路径建议不自动改执行图，须教师批准；步骤级 gate 未做；真实基线样本不足时标注未实测。"
)

h("七、下一步")
para(
    "决赛：华为云 RDS / Redis / MaaS / 对象存储与云上部署；补跨回合档案、CI 远端验证。"
)

doc.save(ROOT / "docs" / "submission.docx")
print("ok")
