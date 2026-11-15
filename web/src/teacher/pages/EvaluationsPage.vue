<script setup lang="ts">
import { showToast } from 'vant'
import 'vant/es/toast/style'

const placeholders = [
  {
    key: 'pending',
    title: '待批成果列表',
    desc: '查看学生已提交、待教师评价的成果',
    owner: 'T20'
  },
  {
    key: 'draft',
    title: 'AI 草稿',
    desc: '查看系统生成的评价草稿',
    owner: 'T23'
  },
  {
    key: 'review',
    title: '教师终审',
    desc: '由教师确认评分与评语后定稿',
    owner: 'T20 / T23'
  }
]

function onPlaceholder(): void {
  showToast('功能开发中，敬请期待')
}
</script>

<template>
  <section class="evaluations">
    <p class="evaluations__desc">
      成果评价用于对学生的阶段性成果进行评价，具体能力归属 T20 / T23
      <span class="evaluations__tag">待后续任务实现</span>
    </p>
    <div class="evaluations__placeholders">
      <button
        v-for="entry in placeholders"
        :key="entry.key"
        type="button"
        class="evaluations__placeholder"
        @click="onPlaceholder"
      >
        <span class="evaluations__placeholder-title">
          {{ entry.title }}
        </span>
        <span class="evaluations__placeholder-desc">{{ entry.desc }}</span>
        <span class="evaluations__placeholder-note">
          {{ entry.owner }} · 待后续任务实现
        </span>
      </button>
    </div>
  </section>
</template>

<style scoped>
.evaluations {
  display: flex;
  flex-direction: column;
  gap: 24px;
}
.evaluations__desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: #969799;
}
.evaluations__tag {
  margin-left: 8px;
  padding: 2px 8px;
  font-size: 12px;
  color: #96801a;
  background: #fdf6ec;
  border-radius: 10px;
}
.evaluations__placeholders {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 16px;
}
.evaluations__placeholder {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 20px;
  font: inherit;
  text-align: left;
  cursor: pointer;
  background: #fff;
  border: 1px dashed #dcdee0;
  border-radius: 8px;
}
.evaluations__placeholder:hover {
  border-color: #1989fa;
}
.evaluations__placeholder-title {
  font-size: 14px;
  font-weight: 600;
  color: #323233;
}
.evaluations__placeholder-desc {
  font-size: 13px;
  line-height: 1.5;
  color: #646566;
}
.evaluations__placeholder-note {
  font-size: 12px;
  color: #969799;
}
</style>