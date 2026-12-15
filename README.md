# ScaffoldTutor —— 可审计、可回滚的教学计划生成系统

面向高校项目制课程的人机协同学习系统：学生提交模糊需求，模型生成**结构化**学习计划（节点 + 依赖 + 前置约束），教师可**驳回留言**或**代改**生成新版本；每一步都可回滚、可追溯。可选开启**计划级人工放行**：生成后先停在待确认，教师放行才展开执行图，不让模型自行开跑。

> 与"聊天式学习助手"的区别：计划是**可校验的数据结构**（Pydantic schema + 依赖环检测 + 三层校验），不是一段文本；教师的一次驳回会留下**版本链**，可 compare、可回滚；对外接口有**机器可校验的契约**（`api-contract.yaml`），不是口头承诺。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.11+、FastAPI 0.159、Pydantic v2、sqlite3（标准库，无 ORM） |
| 前端 | Vue 3.5、Vant 4、Pinia、Vue Router（hash 模式）、Vite 5、PWA |
| 流式 | SSE（`text/event-stream`，帧由 `api/sse_codec.py` 编解码） |
| 质量 | pytest（918 条：917 passed + 1 skipped）、ruff、OpenAPI 3.1 契约校验、import-linter/mypy（待接入） |

## 目录结构

```
api/             HTTP 层：路由、schema、错误体、SSE 编解码、鉴权
scheduler/       回合状态机：迁移表 + 守卫 + 同事务写事件
plan/            计划生成：schema、校验器、生成器、prompt、模型客户端
plan_version/    计划版本：快照、比对、回滚、钩子
agents/          AgentUnit：manifest、schema 强校验、调用记录
context/         ContextManager：消息装配、预算、摘要
lightweight/     轻量化：stage 路由、结果缓存、负缓存、SSE 演示
infra/           唯一 IO 入口（sqlite 连接）与唯一 HTTP 传输
web/             Vue 前端（学生端 / 教师端）
config/          模型路由配置
workflows/ skills/  阶段与提示阶梯的声明式配置
tests/           918 条测试（917 passed + 1 skipped）
api-contract.yaml   61 条路径 / 74 个 operation 的 OpenAPI 契约（有守卫测试）
```

## 快速开始

### 1. 后端

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # Linux/macOS 用 .venv/bin/pip

# 必需环境变量
export AUTH_COOKIE_SECRET="至少32字节的随机串，例如用下面这行生成"
python -c "import secrets;print(secrets.token_urlsafe(32))"
export AUTH_SEED_PASSWORD="ChangeMe!2026"         # 本机演示口令；首次建库时播种，生产请更换
export DB_PATH="./dev.db"                          # 不设则用 app.db

.venv/Scripts/python -m uvicorn api.main:app --reload --port 8000
```

首次启动会自动建表并播种演示账号（已存在则跳过）：两个班级 一班/二班；`teacher1`/`teacher2`（各带一个班）、`student1`–`student4`（每班两人），密码统一取自 `AUTH_SEED_PASSWORD`。

健康检查：`curl http://127.0.0.1:8000/health` → `{"status":"ok","storage":"ready"}`。

> **生产部署必须置 `AUTH_COOKIE_SECURE=1`。** 本地演示走 HTTP，默认 `0`；若通过 HTTPS 对外提供服务而仍是 `0`，会话 Cookie 会以明文传输。启动日志会对 `0` 给出告警。
>
> 存储初始化失败时进程仍会启动（便于诊断），但 `/health` 返回 **503 `STORAGE_UNAVAILABLE`**——用 HTTP 探针的部署系统会正确判定不可用。

### 2. 前端

```bash
cd web
npm install
npm run dev        # http://127.0.0.1:5173，已配 /api 与 /health 代理到 8000
```

学生端入口 `/`，教师端 `/teacher`（教师账号登录后从"我的"页进入）。生产构建：`npm run build`（含类型检查与密钥扫描）。

Docker 同一套前端拆两个入口：学生端 `http://127.0.0.1:8080`，教师端 `http://127.0.0.1:8081`。这只是入口分离，**Cookie 不按端口隔离**；同一浏览器同时登录教师/学生仍需不同域名或子域。

## 主链路（3 分钟可走完）

1. 学生登录 → 任务台 → 输入模糊需求（如"我想学 PLC 正反转控制，两周"）→ 建回合（`POST /api/turns`，带 `Idempotency-Key` 防双击重复建；可勾选"计划需教师放行"）
2. 生成计划 → 结构化节点与依赖 → 三层校验通过后落库（`PLAN_VALIDATED` 事件）；勾选放行的回合停在 `PENDING_GATE`，步骤区为空
3. 学生可驳回并留言 → 教师端代改 v2 → `POST /api/turns/{id}/plan/approve` 放行 → 回合 `READY`，执行图首次展开
4. 学生执行节点 → 状态机推进（`STEP_STARTED` / `STEP_COMPLETED`）；未勾选放行的回合生成后直接 `READY`
5. 教师可回滚到 v1（只改版本指针，不重建已开始的执行图）→ 全程可在 `/api/turns/{id}/events` 追溯

流式演示（轻量化链路）：`GET /api/turns/{turn_id}/stream/lightweight?stage=plan&query=...&schema_name=...`。

## 质量与验证

```bash
.venv/Scripts/python -m pytest -q --basetemp=.pytest-tmp     # 917 passed, 1 skipped
.venv/Scripts/ruff.exe check --no-cache .                    # All checks passed
.venv/Scripts/python -m pytest tests/test_api_contract.py -q --basetemp=.pytest-tmp   # 契约守卫
```

- `api-contract.yaml` 与代码路由/模型**双向比对**：少一个端点、多一个字段都会跑红。
- `tests/test_lightweight_guards.py` 守住分层与"业务文件零漂移"（改动业务文件需重跑 `scripts/lightweight_snapshot.py`）。

## 配置

| 文件 | 作用 |
|---|---|
| `config/model_routing.json` | stage → tier → model_id 的路由；禁止任何凭证字段 |
| `workflows/plan.yaml`、`skills/hint.yaml` | 阶段集合与提示阶梯（顶层 `stages:` 是唯一来源） |
| `.env.example` | 16 个 `LW_*` 轻量化开关（缓存、负缓存、流式分片等） |

## 已知限制

- `config/model_routing.json` 的 `tiers` 已填 `glm-4-flash`；若改回 `"unset"`/空串/拼错，轻量化端点会明确返回 `ROUTE_CONFIG_INVALID`（这是设计：宁可报错也不猜模型）。注意它**优先于** `PLAN_MODEL_ID`，填错会让原本能跑的链路变 `MODEL_UNAVAILABLE`。
- 轻量化基线采用**桩模型回调**（固定 20 ms），只证明编排与缓存生效，**不是真实性能基线**；真实数据需接上模型后重跑。
- 计划级人工放行为**可选开关**（建回合时 `require_plan_approval=true`）；默认回合生成后直接 `READY`。**步骤级** gate 仍未启用。
- 路径调整是**建议 + 教师批准后落地**（`pathplan/`）：批准会创建新计划版本，未开始回合重建执行图，checkpoint 保留主线；学生端目前仍会看到待确认建议（已知限制）。
- 真实模型基线只有 5 次样本，尚不足以作为性能统计；桩模型基线 20 ms 不代表真实性能。
- 知识库（T11）、移动端适配等仍待后续迭代；热力图、AI 预批改、周报已实现。

## 许可证

Apache License 2.0，见 `LICENSE`。
