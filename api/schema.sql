-- 结构版本基线：用于契约同步与结构冲突检测（非业务数据）
CREATE TABLE IF NOT EXISTS schema_meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- 回合
CREATE TABLE IF NOT EXISTS turns (
  turn_id      TEXT PRIMARY KEY,
  student_id   TEXT NOT NULL,
  topic        TEXT NOT NULL CHECK (length(trim(topic)) > 0),
  status       TEXT NOT NULL DEFAULT 'DRAFT'
               CHECK (status IN ('DRAFT', 'READY', 'RUNNING', 'PENDING_GATE', 'DONE', 'FAILED')),
  seq          INTEGER NOT NULL DEFAULT 0 CHECK (seq >= 0),
  plan_version INTEGER,
  client_request_id TEXT,
  -- 计划级人工门禁：1 = PLAN_VALIDATED 后停在 PENDING_GATE，等教师放行。
  require_plan_approval INTEGER NOT NULL DEFAULT 0
                CHECK (require_plan_approval IN (0, 1)),
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
);

-- 步骤（本卡不写业务值）
CREATE TABLE IF NOT EXISTS steps (
  step_id    TEXT PRIMARY KEY,
  turn_id    TEXT NOT NULL REFERENCES turns(turn_id),
  node_ref   TEXT,
  status     TEXT NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'DONE')),
  order_no   INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (turn_id, order_no)
);

-- 事件（审计与流式的共同基础）
CREATE TABLE IF NOT EXISTS events (
  event_id   TEXT PRIMARY KEY,
  turn_id    TEXT NOT NULL REFERENCES turns(turn_id),
  type       TEXT NOT NULL
             CHECK (type IN ('TURN_CREATED', 'PLAN_VALIDATED', 'STEP_STARTED',
                             'STEP_COMPLETED', 'GATE_RESOLVED', 'TURN_FAILED',
                             'STEP_CREATED', 'GATE_CREATED', 'HINT_SHOWN',
                             'GATE_REJECTED', 'STEP_FAILED',
                             'EVALUATION_INVALIDATED', 'HINT_REJECTED',
                             'WORK_SUBMITTED', 'ASSESSMENT', 'PATH_ADJUSTED',
                             'PLAN_GATE_REJECTED')),
  payload    TEXT NOT NULL,
  seq        INTEGER NOT NULL CHECK (seq >= 0),
  created_at TEXT NOT NULL,
  UNIQUE (turn_id, seq)
);

-- KP 过关判定（只对配置了 mastery spec 的 node_ref 生效；不改步骤状态）
CREATE TABLE IF NOT EXISTS mastery_checks (
  check_id   TEXT PRIMARY KEY,
  turn_id    TEXT NOT NULL REFERENCES turns(turn_id),
  order_no   INTEGER NOT NULL CHECK (order_no >= 1),
  node_ref   TEXT NOT NULL CHECK (length(trim(node_ref)) > 0),
  answers    TEXT NOT NULL CHECK (json_valid(answers)),
  result     TEXT NOT NULL CHECK (json_valid(result)),
  status     TEXT NOT NULL CHECK (status IN ('PASSED', 'FAILED')),
  created_at TEXT NOT NULL
);

-- 闸门（本卡仅保证初始待闸门）
CREATE TABLE IF NOT EXISTS gates (
  gate_id      TEXT PRIMARY KEY,
  turn_id      TEXT NOT NULL REFERENCES turns(turn_id),
  state        TEXT NOT NULL DEFAULT 'PENDING_GATE',
  submitted_at TEXT,
  payload_ref  TEXT,
  order_no     INTEGER NOT NULL DEFAULT 0,
  -- STEP = 步骤间思考闸门；PLAN_APPROVAL = 计划级人工门禁。
  gate_kind    TEXT NOT NULL DEFAULT 'STEP'
               CHECK (gate_kind IN ('STEP', 'PLAN_APPROVAL')),
  CHECK (submitted_at IS NOT NULL OR state = 'PENDING_GATE')
);

-- 记忆（强制可溯源）
CREATE TABLE IF NOT EXISTS memory (
  memory_id  TEXT PRIMARY KEY,
  student_id TEXT NOT NULL,
  content    TEXT NOT NULL CHECK (length(trim(content)) > 0),
  source_ref TEXT NOT NULL CHECK (length(trim(source_ref)) > 0),
  created_at TEXT NOT NULL
);

-- 知识卡片（scope 为检索前权限下推预留）
CREATE TABLE IF NOT EXISTS kb_cards (
  card_id    TEXT PRIMARY KEY,
  kb_id      TEXT NOT NULL,
  title      TEXT NOT NULL CHECK (length(trim(title)) > 0),
  content    TEXT NOT NULL CHECK (length(trim(content)) > 0),
  scope      TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- 索引：面向后续查询（不减损本卡功能）
CREATE INDEX IF NOT EXISTS idx_turns_student  ON turns(student_id);
CREATE INDEX IF NOT EXISTS idx_steps_turn     ON steps(turn_id);
CREATE INDEX IF NOT EXISTS idx_events_turn_seq ON events(turn_id, seq);
CREATE INDEX IF NOT EXISTS idx_gates_turn     ON gates(turn_id);
CREATE INDEX IF NOT EXISTS idx_mastery_turn_step
    ON mastery_checks(turn_id, order_no, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_events_turn_type_created
    ON events(turn_id, type, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS ux_gates_turn_order
    ON gates(turn_id, order_no)
    WHERE order_no > 0;
CREATE INDEX IF NOT EXISTS idx_memory_student ON memory(student_id);
CREATE INDEX IF NOT EXISTS idx_kb_cards_scope ON kb_cards(kb_id, scope);

-- 建回合幂等键：同一学生同一请求键只允许一个回合（NULL 不参与唯一）
CREATE UNIQUE INDEX IF NOT EXISTS idx_turns_student_request
    ON turns(student_id, client_request_id)
    WHERE client_request_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS classes (
  class_id   TEXT PRIMARY KEY,
  name       TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 64),
  teacher_id TEXT NOT NULL CHECK (length(trim(teacher_id)) > 0),
  created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_classes_teacher ON classes(teacher_id);

CREATE TABLE IF NOT EXISTS accounts (
  user_id         TEXT PRIMARY KEY,
  username        TEXT NOT NULL UNIQUE CHECK (length(username) BETWEEN 3 AND 64),
  display_name    TEXT NOT NULL CHECK (length(trim(display_name)) BETWEEN 1 AND 64),
  role            TEXT NOT NULL CHECK (role IN ('student', 'teacher')),
  class_id        TEXT NOT NULL REFERENCES classes(class_id),
  password_digest TEXT NOT NULL CHECK (length(password_digest) > 0),
  session_epoch   INTEGER NOT NULL DEFAULT 0 CHECK (session_epoch >= 0),
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_accounts_class ON accounts(class_id);
CREATE INDEX IF NOT EXISTS idx_accounts_role  ON accounts(role);
-- 计划版本（追加式：内容写入后不可更新，只允许状态迁移）
CREATE TABLE IF NOT EXISTS plan_versions (
  version_id    TEXT PRIMARY KEY,
  turn_id       TEXT NOT NULL REFERENCES turns(turn_id),
  version       INTEGER NOT NULL CHECK (version >= 1),
  status        TEXT NOT NULL
                CHECK (status IN ('pending', 'applied', 'superseded')),
  source        TEXT NOT NULL
                CHECK (source IN ('initial', 'suggest', 'direct', 'rollback')),
  plan_content  TEXT NOT NULL CHECK (length(plan_content) > 0),
  content_state TEXT NOT NULL DEFAULT 'complete'
                CHECK (content_state IN ('complete', 'metadata_only')),
  reason        TEXT,
  created_by    TEXT NOT NULL CHECK (length(trim(created_by)) > 0),
  created_at    TEXT NOT NULL,
  applied_at    TEXT,
  superseded_by INTEGER CHECK (superseded_by IS NULL OR superseded_by >= 1),
  rebased_from  INTEGER CHECK (rebased_from IS NULL OR rebased_from >= 1),
  UNIQUE (turn_id, version),
  CHECK (status <> 'applied'    OR applied_at IS NOT NULL),
  CHECK (status <> 'superseded' OR superseded_by IS NOT NULL),
  CHECK (source NOT IN ('direct', 'rollback')
         OR (reason IS NOT NULL AND length(trim(reason)) BETWEEN 1 AND 500))
);

CREATE INDEX IF NOT EXISTS idx_plan_versions_turn
  ON plan_versions(turn_id, version DESC);

-- 知识库（归属教师不可转移；唯一性由部分唯一索引承担，表内不写 UNIQUE）
CREATE TABLE IF NOT EXISTS kb_libraries (
  kb_id            TEXT PRIMARY KEY,
  owner_teacher_id TEXT NOT NULL,
  name             TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 100),
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  deleted_at       TEXT,
  idempotency_key  TEXT,
  CHECK (length(kb_id) BETWEEN 1 AND 64),
  CHECK (length(trim(owner_teacher_id)) > 0)
);

-- 知识库可见范围（权限唯一事实来源；主键即去重）
CREATE TABLE IF NOT EXISTS kb_library_scopes (
  kb_id    TEXT NOT NULL,
  class_id TEXT NOT NULL,
  PRIMARY KEY (kb_id, class_id),
  CHECK (length(trim(kb_id)) > 0),
  CHECK (length(trim(class_id)) > 0)
);

-- 越权留痕（与目标弱引用；枚举须与 api/kb/constants.py 严格一致）
CREATE TABLE IF NOT EXISTS kb_denied_events (
  event_id     TEXT PRIMARY KEY,
  event_type   TEXT NOT NULL CHECK (event_type = 'KB_ACCESS_DENIED'),
  subject_id   TEXT NOT NULL CHECK (length(trim(subject_id)) > 0),
  subject_role TEXT NOT NULL CHECK (subject_role IN ('student', 'teacher')),
  target_kind  TEXT NOT NULL CHECK (target_kind IN ('kb', 'card')),
  target_id    TEXT NOT NULL CHECK (length(trim(target_id)) > 0),
  reason       TEXT NOT NULL
               CHECK (reason IN ('out_of_scope', 'not_published', 'owner_mismatch', 'unknown')),
  entry        TEXT NOT NULL CHECK (length(trim(entry)) > 0),
  created_at   TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_kb_libraries_owner_name
  ON kb_libraries (owner_teacher_id, name)
  WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_kb_libraries_owner_idem
  ON kb_libraries (owner_teacher_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_kb_libraries_owner
  ON kb_libraries (owner_teacher_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_kb_scopes_class
  ON kb_library_scopes (class_id, kb_id);
CREATE INDEX IF NOT EXISTS idx_kb_denied_subject
  ON kb_denied_events (subject_id, created_at);
CREATE INDEX IF NOT EXISTS idx_kb_denied_target
  ON kb_denied_events (target_kind, target_id);

CREATE UNIQUE INDEX IF NOT EXISTS ux_plan_versions_single_pending
  ON plan_versions(turn_id) WHERE status = 'pending';

-- 成果检验（T20）：AI 草稿与教师终审共用一张表，靠 state 区分。
-- 不可变事实：invalidated 之后不再参与教师列表；confirmed 之后只允许读。
CREATE TABLE IF NOT EXISTS evaluations (
  evaluation_id      TEXT PRIMARY KEY,
  turn_id            TEXT NOT NULL REFERENCES turns(turn_id),
  state              TEXT NOT NULL
                     CHECK (state IN ('draft', 'confirmed', 'invalidated')),
  source             TEXT NOT NULL CHECK (source IN ('ai', 'teacher')),
  score              INTEGER CHECK (score IS NULL OR (score BETWEEN 0 AND 100)),
  comment            TEXT,
  feedback           TEXT,
  evidence_refs      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(evidence_refs)),
  evidence_pins      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(evidence_pins)),
  invalidated_reason TEXT,
  -- B4 批改差异率：AI 起草时的分数快照，终审不再覆盖它，差异因此可复算。
  ai_score           INTEGER CHECK (ai_score IS NULL
                                    OR (ai_score BETWEEN 0 AND 100)),
  -- 降级草稿（B2）：熔断 OPEN / 证据类失败时走规则预批改，不调模型、评分留空。
  degraded           INTEGER NOT NULL DEFAULT 0 CHECK (degraded IN (0, 1)),
  degrade_reason     TEXT,
  evidence_hit_rate  REAL CHECK (evidence_hit_rate IS NULL
                                 OR (evidence_hit_rate >= 0 AND evidence_hit_rate <= 1)),
  created_by         TEXT NOT NULL CHECK (length(trim(created_by)) > 0),
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  confirmed_by       TEXT,
  confirmed_at       TEXT,
  CHECK (state <> 'confirmed'
         OR (score IS NOT NULL AND confirmed_at IS NOT NULL
             AND confirmed_by IS NOT NULL)),
  CHECK (state <> 'invalidated' OR invalidated_reason IS NOT NULL),
  -- 降级草稿必须带原因；草稿态不允许带评分，终审后可由教师填分。
  CHECK (degraded = 0 OR degrade_reason IS NOT NULL),
  CHECK (degraded = 0 OR state <> 'draft' OR score IS NULL)
);

CREATE INDEX IF NOT EXISTS idx_evaluations_turn_state
  ON evaluations(turn_id, state);
CREATE INDEX IF NOT EXISTS idx_evaluations_state_created
  ON evaluations(state, created_at DESC);

-- 证据熔断（T23）：按班级（scope_id）记录引用校验成败，state 即熔断器状态。
CREATE TABLE IF NOT EXISTS evaluation_breakers (
  scope_id      TEXT PRIMARY KEY CHECK (length(trim(scope_id)) > 0),
  state         TEXT NOT NULL DEFAULT 'CLOSED'
                CHECK (state IN ('CLOSED', 'HALF_OPEN', 'OPEN')),
  failure_count INTEGER NOT NULL DEFAULT 0 CHECK (failure_count >= 0),
  success_count INTEGER NOT NULL DEFAULT 0 CHECK (success_count >= 0),
  opened_at     TEXT,
  updated_at    TEXT NOT NULL,
  CHECK (state <> 'OPEN' OR opened_at IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_evaluation_breakers_state
  ON evaluation_breakers(state);

-- 学生提交物（M2）：正文只在这里，事件里只存引用与体量。
-- 证据目录会把它们编成 E 编号，批改才能引用"学生自己写的东西"。
CREATE TABLE IF NOT EXISTS submissions (
  submission_id  TEXT PRIMARY KEY CHECK (length(trim(submission_id)) > 0),
  turn_id        TEXT NOT NULL REFERENCES turns(turn_id),
  student_id     TEXT NOT NULL,
  node_ref       TEXT,
  content        TEXT NOT NULL CHECK (length(content) BETWEEN 1 AND 4000),
  content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64),
  char_count     INTEGER NOT NULL CHECK (char_count BETWEEN 1 AND 4000),
  created_at     TEXT NOT NULL,
  supersedes_id  TEXT REFERENCES submissions(submission_id)
);

CREATE INDEX IF NOT EXISTS idx_submissions_turn_created
  ON submissions(turn_id, created_at);/* 历史残留，勿恢复：本段为早期插入失误的原文，可用的 assessments DDL 在注释结束之后。
\r
-- 前测/自评：每个 (回合, 知识点) 只保留最新一次判定，避免重复提交把证据堆成噪声。
CREATE TABLE IF NOT EXISTS assessments (
  assessment_id TEXT PRIMARY KEY CHECK (length(trim(assessment_id)) > 0),
  turn_id       TEXT NOT NULL REFERENCES turns(turn_id),
  student_id    TEXT NOT NULL,
  node_ref      TEXT NOT NULL CHECK (length(trim(node_ref)) > 0),
  level         TEXT NOT NULL
                CHECK (level IN ('mastered', 'needs_review', 'unknown')),
  correct_count INTEGER NOT NULL CHECK (correct_count >= 0),
  total_count   INTEGER NOT NULL CHECK (total_count >= 1),
  answers       TEXT NOT NULL CHECK (json_valid(answers)),
  created_at    TEXT NOT NULL,
  CHECK (correct_count <= total_count)
);
\r
CREATE UNIQUE INDEX IF NOT EXISTS ux_assessments_turn_node
  ON assessments(turn_id, node_ref);
\r
CREATE INDEX IF NOT EXISTS idx_assessments_turn_created
  ON assessments(turn_id, created_at); HISTORIC-BLOCK-END */

-- 路径调整：与 plan_version 分开存（见 docs/PLAN-个性化学习路径.md §9.4）。
-- 计划版本回答"内容是什么"，调整记录回答"为什么跳过/复习"；
-- 合成一张表会让回滚语义变模糊：回滚计划不该连带撤销教师对路径的判断。
CREATE TABLE IF NOT EXISTS path_adjustments (
  adjustment_id    TEXT PRIMARY KEY CHECK (length(trim(adjustment_id)) > 0),
  turn_id          TEXT NOT NULL REFERENCES turns(turn_id),
  version          INTEGER NOT NULL CHECK (version >= 1),
  state            TEXT NOT NULL
                   CHECK (state IN ('proposed', 'approved', 'rejected')),
  actions          TEXT NOT NULL CHECK (json_valid(actions)),
  summary_snapshot TEXT NOT NULL CHECK (json_valid(summary_snapshot)),
  preference_snapshot TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(preference_snapshot)),
  created_by       TEXT NOT NULL,
  created_at       TEXT NOT NULL,
  decided_by       TEXT,
  decided_at       TEXT,
  note             TEXT,
  CHECK (state = 'proposed' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_path_adjustments_turn_version
  ON path_adjustments(turn_id, version);
CREATE INDEX IF NOT EXISTS idx_path_adjustments_turn_state
  ON path_adjustments(turn_id, state, created_at);

CREATE TABLE IF NOT EXISTS assessments (
  assessment_id TEXT PRIMARY KEY CHECK (length(trim(assessment_id)) > 0),
  turn_id       TEXT NOT NULL REFERENCES turns(turn_id),
  student_id    TEXT NOT NULL,
  node_ref      TEXT NOT NULL CHECK (length(trim(node_ref)) > 0),
  level         TEXT NOT NULL
                CHECK (level IN ('mastered', 'needs_review', 'unknown')),
  correct_count INTEGER NOT NULL CHECK (correct_count >= 0),
  total_count   INTEGER NOT NULL CHECK (total_count >= 1),
  answers       TEXT NOT NULL CHECK (json_valid(answers)),
  created_at    TEXT NOT NULL,
  CHECK (correct_count <= total_count)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_assessments_turn_node
  ON assessments(turn_id, node_ref);
CREATE INDEX IF NOT EXISTS idx_assessments_turn_created
  ON assessments(turn_id, created_at);

-- 学生显式学习偏好：只保存呈现方式、单次时长和当前目标，不存推断画像。
CREATE TABLE IF NOT EXISTS user_preferences (
  user_id           TEXT PRIMARY KEY REFERENCES accounts(user_id) ON DELETE CASCADE,
  explanation_style TEXT NOT NULL DEFAULT 'step_by_step'
                    CHECK (explanation_style IN ('examples_first', 'step_by_step', 'concise')),
  session_minutes   INTEGER NOT NULL DEFAULT 15
                    CHECK (session_minutes IN (15, 30, 45)),
  learning_goal     TEXT NOT NULL DEFAULT ''
                    CHECK (length(learning_goal) <= 500),
  habit_text        TEXT NOT NULL DEFAULT ''
                    CHECK (length(habit_text) <= 1000),
  habit_factors     TEXT NOT NULL DEFAULT '[]'
                    CHECK (json_valid(habit_factors)),
  updated_at        TEXT NOT NULL
);
