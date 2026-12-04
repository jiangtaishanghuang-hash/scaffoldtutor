<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { showToast } from 'vant'
import 'vant/es/toast/style'
import { apiClient } from '@/api/client'
import { generatePlan, type PlanMaterial } from '@/api/planVersions'
import { useAuthStore } from '@/stores/auth'
import { rememberTurn } from '@/stores/recentTurns'

const TOPIC_MAX_LENGTH = 500
const MATERIALS_MAX_LINES = 12
const REF_MAX_LENGTH = 64
const TITLE_MAX_LENGTH = 200

const router = useRouter()
const auth = useAuthStore()
const topic = ref('')
const materialsText = ref('')
const submitting = ref(false)
const generating = ref(false)
const ready = ref(false)
const requireApproval = ref(false)

const parsed = computed(() => parseMaterials(materialsText.value))
const materialsError = computed(() => parsed.value.error)
const materials = computed(() => parsed.value.items)

/**
 * 资料格式：每行 `node_ref | 名称`。
 * 只在客户端做形状校验——白名单约束仍由后端校验器把关，前端不充当保险。
 */
function parseMaterials(raw: string): { items: PlanMaterial[]; error: string | null } {
  const items: PlanMaterial[] = []
  const seen = new Set<string>()
  for (const line of raw.split(/\r?\n/)) {
    const text = line.trim()
    if (text === '') {
      continue
    }
    const separator = text.indexOf('|')
    if (separator <= 0) {
      return { items: [], error: `这一行缺少 node_ref：${text.slice(0, 24)}` }
    }
    const nodeRef = text.slice(0, separator).trim()
    const title = text.slice(separator + 1).trim()
    if (nodeRef === '' || title === '') {
      return { items: [], error: '每行都要有 node_ref 和名称，用 | 分隔' }
    }
    if (nodeRef.length > REF_MAX_LENGTH || title.length > TITLE_MAX_LENGTH) {
      return { items: [], error: 'node_ref 或名称超出长度限制' }
    }
    if (seen.has(nodeRef)) {
      return { items: [], error: `node_ref 重复：${nodeRef}` }
    }
    seen.add(nodeRef)
    items.push({ nodeRef, title })
  }
  if (items.length > MATERIALS_MAX_LINES) {
    return { items: [], error: `一次最多 ${MATERIALS_MAX_LINES} 个知识点` }
  }
  return { items, error: null }
}

function toLogin(): void {
  void router.replace({ path: '/login', query: { redirect: '/task-board' } })
}

// 回合归属必须来自服务端签发的身份：后端会校验 payload.student_id
// 与登录用户一致，前端不允许再自报学号。
onMounted(async () => {
  if (auth.principal !== null) {
    ready.value = true
    return
  }
  const result = await auth.loadPrincipal()
  if (result.ok && result.data) {
    if (result.data.role === 'teacher') {
      showToast('教师账号请前往教师端')
      void router.replace('/teacher/classes')
      return
    }
    ready.value = true
    return
  }
  toLogin()
})

function validate(): string | null {
  const trimmed = topic.value.trim()
  if (trimmed === '') {
    return '请输入学习主题'
  }
  if (trimmed.length > TOPIC_MAX_LENGTH) {
    return '主题过长，请精简后重试'
  }
  return null
}

async function createTurn(subject: string): Promise<string | null> {
  const principal = auth.principal
  if (principal === null) {
    toLogin()
    return null
  }
  const result = await apiClient.createTurn({
    studentId: principal.userId,
    topic: subject,
    requirePlanApproval: requireApproval.value
  })
  if (result.ok && result.data) {
    rememberTurn(result.data.turnId, subject)
    return result.data.turnId
  }
  if (result.status === 401) {
    auth.clear()
    toLogin()
    return null
  }
  showToast(result.error?.message ?? '服务暂不可用，请稍后重试')
  return null
}

async function onSubmit(): Promise<void> {
  const error = validate()
  if (error) {
    showToast(error)
    return
  }
  if (submitting.value) {
    return
  }
  submitting.value = true
  try {
    const turnId = await createTurn(topic.value.trim())
    if (turnId !== null) {
      void router.push(`/stream/${turnId}`)
    }
  } finally {
    submitting.value = false
  }
}

/**
 * 资料 → 计划：先建回合，再请求生成计划，成功后直接进入学习页。
 * 后端在模型不可用时会按资料顺序生成线性计划（planSource = 'materials'），
 * 所以没配密钥也能演示完整链路，只是入口处会提示"资料模式"。
 */
async function onGenerateFromMaterials(): Promise<void> {
  if (generating.value) {
    return
  }
  if (materialsError.value !== null) {
    showToast(materialsError.value)
    return
  }
  const items = materials.value
  if (items.length === 0) {
    showToast('先粘贴课程资料，每行一个知识点')
    return
  }
  generating.value = true
  try {
    const first = items[0]
    const subject = `围绕「${first.title}」的学习计划`.slice(0, TOPIC_MAX_LENGTH)
    const turnId = await createTurn(subject)
    if (turnId === null) {
      return
    }
    const goal =
      `按课程资料顺序掌握：${items.map((item) => item.title).join('、')}`.slice(0, 2000)
    const result = await generatePlan(turnId, goal, items)
    if (result.ok && result.data) {
      showToast(
        result.data.planSource === 'materials'
          ? `已按资料生成 ${result.data.nodeCount} 步计划（资料模式）`
          : `模型已生成 ${result.data.nodeCount} 步计划`
      )
    } else if (result.error?.code === 'PLAN_WHITELIST_MISSING') {
      showToast('课程白名单未配置，请先让教师配置 PLAN_NODE_WHITELIST')
    } else {
      showToast(result.error?.message ?? '计划生成失败，可在学习页重试')
    }
    void router.push(`/stream/${turnId}`)
  } finally {
    generating.value = false
  }
}
</script>

<template>
  <section class="page">
    <div class="page__intro">
      <h2 class="page__heading">任务台</h2>
      <p class="page__desc">粘贴课程资料生成计划，或直接输入一个学习主题。</p>
    </div>

    <div class="card card--plain">
      <label class="approval__label">
        <input v-model="requireApproval" type="checkbox" />
        <span>计划生成后先由教师放行（人工门禁）</span>
      </label>
      <p class="card__hint">
        勾选后回合停在「待确认」，教师放行才展开执行图；不勾选则生成后直接开始。默认关闭。
      </p>
    </div>

    <div class="card">
      <h3 class="card__title">AI 课程资料生成学习计划</h3>
      <p class="card__desc">粘贴课程大纲、单元知识点或作业要求，多个知识点用换行分隔。</p>
      <van-field
        v-model="materialsText"
        type="textarea"
        rows="6"
        autosize
        placeholder="每行格式：node_ref | 名称&#10;例如：kp-2.1 | 二次函数基础"
      />
      <p v-if="materialsError" class="card__error">{{ materialsError }}</p>
      <p v-else-if="materials.length > 0" class="card__ok">
        已识别 {{ materials.length }} 个知识点
      </p>
      <p class="card__hint">
        有模型密钥时由模型排布顺序与依赖；未配置时按粘贴顺序生成线性计划，并在学习页标注「资料模式」。
      </p>
      <van-button
        type="primary"
        block
        round
        :loading="generating"
        :disabled="!ready"
        loading-text="生成中…"
        @click="onGenerateFromMaterials"
      >
        生成计划
      </van-button>
    </div>

    <div class="card card--plain">
      <h3 class="card__title">或者直接输入学习主题</h3>
      <van-field
        v-model="topic"
        type="textarea"
        rows="3"
        autosize
        :maxlength="TOPIC_MAX_LENGTH"
        show-word-limit
        placeholder="例如：机器学习基础"
      />
      <van-button
        type="primary"
        plain
        block
        round
        :loading="submitting"
        :disabled="!ready"
        loading-text="提交中…"
        @click="onSubmit"
      >
        开始学习
      </van-button>
    </div>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 100%;
  box-sizing: border-box;
  padding: 16px;
}
.page__heading {
  margin: 0 0 8px;
  font-size: 20px;
  color: #323233;
}
.page__desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: #969799;
}
.card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid #ebedf0;
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 6px 18px rgba(50, 50, 51, 0.06);
}
.card--plain {
  background: #fafafa;
  box-shadow: none;
}
.card__title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #323233;
}
.card__desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: #646566;
}
.card__error {
  margin: 0;
  font-size: 13px;
  color: #ee0a24;
}
.card__ok {
  margin: 0;
  font-size: 13px;
  color: #07c160;
}
.card__hint {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: #969799;
}
.approval__label {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
  color: #323233;
  cursor: pointer;
}
.approval__label input {
  width: 18px;
  height: 18px;
  accent-color: #1989fa;
}
</style>
