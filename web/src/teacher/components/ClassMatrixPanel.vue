<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  fetchClassMatrix,
  type ClassMatrix,
  type MatrixCell
} from '@/api/classMatrix'

const props = defineProps<{ classId: string }>()

const DAY_OPTIONS = [7, 14, 30] as const

const days = ref<number>(7)
const matrix = ref<ClassMatrix | null>(null)
const loading = ref(false)
const errorText = ref('')

function cellText(cell: MatrixCell): string {
  const parts: string[] = []
  if (cell.hints > 0) {
    parts.push(`提示 ${cell.hints}`)
  }
  if (cell.failed > 0) {
    parts.push(`未过 ${cell.failed}`)
  }
  if (cell.completed > 0) {
    parts.push(`完成 ${cell.completed}`)
  }
  if (cell.submissions > 0) {
    parts.push(`提交 ${cell.submissions}`)
  }
  return parts.length === 0 ? '·' : parts.join(' / ')
}

/** 卡点重的格子加底色：只按"提示 + 未通过"判断，不用完成数掩盖。 */
function cellWeight(cell: MatrixCell): string {
  const stuck = cell.hints + cell.failed
  if (stuck >= 4) {
    return 'matrix__cell--hot'
  }
  if (stuck >= 2) {
    return 'matrix__cell--warm'
  }
  return ''
}

async function load(): Promise<void> {
  loading.value = true
  errorText.value = ''
  const result = await fetchClassMatrix(props.classId, days.value)
  loading.value = false
  if (!result.ok) {
    matrix.value = null
    errorText.value = result.error?.message ?? '加载失败，请稍后重试'
    return
  }
  const data = result.data
  if (!data) {
    matrix.value = null
    errorText.value = '没有拿到矩阵数据'
    return
  }
  matrix.value = data
}

async function switchDays(value: number): Promise<void> {
  if (days.value === value) {
    return
  }
  days.value = value
  await load()
}

onMounted(load)
</script>

<template>
  <section class="matrix">
    <header class="matrix__head">
      <h3 class="matrix__title">学生 × 知识点</h3>
      <div class="matrix__tabs">
        <button
          v-for="option in DAY_OPTIONS"
          :key="option"
          type="button"
          class="matrix__tab"
          :class="{ 'matrix__tab--active': option === days }"
          @click="switchDays(option)"
        >
          {{ option }} 天
        </button>
      </div>
    </header>

    <p class="matrix__desc">
      行是全班学生（没有记录也占一行），列是课程知识点；格子只数提示、未通过、完成与提交物。
      卡点重的格子加底色，判断依据是"提示 + 未通过"，不拿完成数对冲。
    </p>

    <p v-if="errorText !== ''" class="matrix__state">{{ errorText }}</p>
    <p v-else-if="loading" class="matrix__state">加载中…</p>
    <p v-else-if="matrix === null || matrix.students.length === 0" class="matrix__state">
      这个班还没有学生。
    </p>
    <div v-else class="matrix__scroll">
      <table class="matrix__table">
        <thead>
          <tr>
            <th class="matrix__name">学生</th>
            <th v-for="node in matrix.nodes" :key="node.nodeRef" :title="node.title">
              {{ node.nodeRef }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="student in matrix.students" :key="student.studentId">
            <th class="matrix__name">{{ student.displayName }}</th>
            <td
              v-for="cell in student.cells"
              :key="cell.nodeRef"
              class="matrix__cell"
              :class="cellWeight(cell)"
            >
              {{ cellText(cell) }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="matrix !== null" class="matrix__foot">
      窗口 {{ matrix.startDate }} ~ {{ matrix.endDate }}；窗口右端取本班最后一条事件所在日。
    </p>
  </section>
</template>

<style scoped>
.matrix {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid #ebedf0;
  border-radius: 12px;
  background: #fff;
}

.matrix__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.matrix__title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.matrix__tabs {
  display: flex;
  gap: 6px;
}

.matrix__tab {
  padding: 4px 10px;
  border: 1px solid #dcdfe6;
  border-radius: 999px;
  background: #fff;
  color: #646566;
  font-size: 12px;
  cursor: pointer;
}

.matrix__tab--active {
  border-color: #2563eb;
  color: #2563eb;
}

.matrix__desc {
  margin: 8px 0 10px;
  color: #646566;
  font-size: 13px;
  line-height: 1.6;
}

.matrix__state {
  margin: 0;
  color: #969799;
  font-size: 13px;
}

.matrix__scroll {
  overflow-x: auto;
}

.matrix__table {
  border-collapse: collapse;
  font-size: 12px;
  white-space: nowrap;
}

.matrix__table th,
.matrix__table td {
  padding: 6px 10px;
  border-bottom: 1px solid #f2f3f5;
  text-align: left;
}

.matrix__name {
  position: sticky;
  left: 0;
  background: #fafbfc;
  font-weight: 500;
}

.matrix__cell {
  color: #374151;
}

.matrix__cell--warm {
  background: #fff7e8;
}

.matrix__cell--hot {
  background: #ffece8;
  color: #c0392b;
  font-weight: 600;
}

.matrix__foot {
  margin: 10px 0 0;
  color: #969799;
  font-size: 12px;
}
</style>
