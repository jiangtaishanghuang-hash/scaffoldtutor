<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { chatWithTutor, type TutorChatMessage } from '@/api/tutor'

const props = defineProps<{ turnId: string; planTitle?: string }>()

interface ChatBubble extends TutorChatMessage {
  id: number
}

const messages = ref<ChatBubble[]>([])
const input = ref('')
const busy = ref(false)
const errorMessage = ref('')
const nodeLabel = ref('')
const planVersion = ref<number | null>(null)
const suggestions = ref<string[]>([
  '先解释当前知识点',
  '用一个生活例子说明',
  '给我一道检查题'
])
const listRef = ref<HTMLElement | null>(null)
let nextId = 1

const SUPERSCRIPTS: Record<string, string> = {
  '0': '⁰',
  '1': '¹',
  '2': '²',
  '3': '³',
  '4': '⁴',
  '5': '⁵',
  '6': '⁶',
  '7': '⁷',
  '8': '⁸',
  '9': '⁹',
  n: 'ⁿ',
  '+': '⁺',
  '-': '⁻'
}

/** 模型偶尔把公式包成代码块/LaTeX；这里统一成学生能读的 Unicode 文本。 */
function formatTutorText(text: string): string {
  let out = text
    .split('```').join('')
    .replace(/`([^`]+)`/g, '$1')
    .split('$').join('')
    .split('<=').join('≤')
    .split('>=').join('≥')
    .split('!=').join('≠')
    .split('sqrt(').join('√(')
  for (const [exp, sup] of Object.entries(SUPERSCRIPTS)) {
    out = out.split(`^${exp}`).join(sup)
  }
  return out
}

async function scrollToBottom(): Promise<void> {
  await nextTick()
  const el = listRef.value
  if (el) {
    el.scrollTop = el.scrollHeight
  }
}

async function send(text?: string): Promise<void> {
  const message = (text ?? input.value).trim()
  if (!message || busy.value || props.turnId === '') {
    return
  }
  const history = messages.value
    .slice(-8)
    .map(({ role, content }) => ({ role, content }))
  messages.value.push({ id: nextId++, role: 'user', content: message })
  input.value = ''
  errorMessage.value = ''
  busy.value = true
  await scrollToBottom()

  const result = await chatWithTutor(props.turnId, { message, history })
  busy.value = false
  if (!result.ok || !result.data) {
    errorMessage.value =
      result.error?.message ?? 'AI 助手暂时不可用，请稍后再问一次。'
    return
  }

  const data = result.data
  messages.value.push({ id: nextId++, role: 'assistant', content: data.reply })
  nodeLabel.value = data.nodeTitle || data.nodeRef
  planVersion.value = data.planVersion
  if (data.suggestions.length > 0) {
    suggestions.value = data.suggestions
  }
  await scrollToBottom()
}
</script>

<template>
  <section class="tutor">
    <header class="tutor__head">
      <div>
        <p class="tutor__eyebrow">
          {{ props.planTitle ? `计划 · ${props.planTitle}` : '基于当前计划' }}
        </p>
        <h2 class="tutor__title">AI 学习助手</h2>
      </div>
      <span v-if="planVersion" class="tutor__badge" :title="nodeLabel">
        v{{ planVersion }}<template v-if="nodeLabel"> · {{ nodeLabel }}</template>
      </span>
    </header>
    <p class="tutor__intro">
      不问“答案是什么”，先问“这一步为什么”。助手会结合当前节点、先修关系和步骤状态回答。
    </p>

    <div ref="listRef" class="tutor__list" aria-live="polite">
      <div v-if="messages.length === 0" class="tutor__empty">
        <p class="tutor__empty-title">从一个具体卡点开始</p>
        <p class="tutor__empty-hint">
          比如“为什么要先学图像”，或者“这一步和上一节有什么关系”。
        </p>
      </div>
      <div
        v-for="message in messages"
        :key="message.id"
        class="tutor__bubble"
        :class="`tutor__bubble--${message.role}`"
      >
        <span class="tutor__role">{{ message.role === 'user' ? '我' : 'AI' }}</span>
        <p class="tutor__text">{{ formatTutorText(message.content) }}</p>
      </div>
      <div v-if="busy" class="tutor__bubble tutor__bubble--assistant">
        <span class="tutor__role">AI</span>
        <p class="tutor__text tutor__text--muted">正在结合当前计划组织讲解…</p>
      </div>
    </div>

    <p v-if="errorMessage" class="tutor__error">{{ errorMessage }}</p>

    <div v-if="messages.length === 0 || !busy" class="tutor__suggestions">
      <button
        v-for="item in suggestions"
        :key="item"
        type="button"
        class="tutor__chip"
        :disabled="busy"
        @click="send(item)"
      >
        {{ item }}
      </button>
    </div>

    <form class="tutor__composer" @submit.prevent="send()">
      <textarea
        v-model="input"
        class="tutor__input"
        rows="2"
        maxlength="2000"
        placeholder="问一个和当前步骤有关的问题…"
        :disabled="busy"
        @keydown.enter.exact.prevent="send()"
      />
      <button class="tutor__send" type="submit" :disabled="busy || !input.trim()">
        {{ busy ? '思考中' : '发送' }}
      </button>
    </form>
    <p class="tutor__disclaimer">助手不替代教师判断，也不直接代写当前提交物。</p>
  </section>
</template>

<style scoped>
.tutor {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid rgba(15, 23, 42, 0.08);
  border-radius: 18px;
  background: #fff;
}
.tutor__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.tutor__head > div {
  min-width: 0;
}
.tutor__eyebrow {
  margin: 0 0 4px;
  overflow: hidden;
  color: #0f766e;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tutor__title {
  margin: 0;
  color: #0f172a;
  font-size: 19px;
  line-height: 1.3;
}
.tutor__badge {
  max-width: 56%;
  flex: none;
  overflow: hidden;
  padding: 4px 8px;
  border-radius: 999px;
  background: #ecfdf5;
  color: #0f766e;
  font-size: 11px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tutor__intro {
  margin: 0;
  color: #64748b;
  font-size: 12px;
  line-height: 1.65;
}
.tutor__list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 360px;
  overflow-y: auto;
  padding: 4px 2px;
}
.tutor__empty {
  padding: 18px 14px;
  border-radius: 14px;
  background: #f8fafc;
  text-align: center;
}
.tutor__empty-title {
  margin: 0 0 6px;
  color: #334155;
  font-size: 13px;
  font-weight: 700;
}
.tutor__empty-hint {
  margin: 0;
  color: #94a3b8;
  font-size: 12px;
  line-height: 1.6;
}
.tutor__bubble {
  max-width: 88%;
  padding: 10px 12px;
  border-radius: 14px;
}
.tutor__bubble--user {
  align-self: flex-end;
  background: #0f766e;
  color: #fff;
}
.tutor__bubble--assistant {
  align-self: flex-start;
  background: #f1f5f9;
  color: #0f172a;
}
.tutor__role {
  display: block;
  margin-bottom: 4px;
  font-size: 10px;
  font-weight: 700;
  opacity: 0.7;
}
.tutor__text {
  margin: 0;
  white-space: pre-wrap;
  font-size: 13px;
  line-height: 1.7;
}
.tutor__text--muted {
  color: #64748b;
}
.tutor__error {
  margin: 0;
  padding: 8px 10px;
  border-radius: 10px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12px;
}
.tutor__suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.tutor__chip {
  padding: 7px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 999px;
  background: #fff;
  color: #334155;
  font-size: 12px;
  cursor: pointer;
}
.tutor__chip:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.tutor__composer {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.tutor__input {
  width: 100%;
  box-sizing: border-box;
  resize: vertical;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  color: #0f172a;
  font: inherit;
  font-size: 13px;
  line-height: 1.6;
}
.tutor__input:focus {
  outline: 2px solid rgba(15, 118, 110, 0.2);
  border-color: #0f766e;
}
.tutor__send {
  align-self: flex-end;
  padding: 8px 18px;
  border: 0;
  border-radius: 999px;
  background: #0f766e;
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}
.tutor__send:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.tutor__disclaimer {
  margin: 0;
  color: #94a3b8;
  font-size: 11px;
  line-height: 1.5;
}
</style>
