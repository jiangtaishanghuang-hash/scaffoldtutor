<script setup lang="ts">
/**
 * 空态插画（教师端 / 学生端共用）。
 *
 * 只画"这里本该有什么"，不画情绪化的人物，也不做循环动画——
 * 空态不是可操作对象，动起来会让人误以为可以点。
 * 颜色沿用语义 token 的浅色档（#DCEAF9 描边 / #eaf2fe 浅底 / #2878E5 重点）。
 */
withDefaults(
  defineProps<{
    variant: 'classes' | 'plans' | 'evaluations' | 'records' | 'search'
  }>(),
  {}
)
</script>

<template>
  <svg
    class="empty-art"
    viewBox="0 0 160 120"
    fill="none"
    aria-hidden="true"
    focusable="false"
    xmlns="http://www.w3.org/2000/svg"
  >
    <ellipse cx="80" cy="105" rx="50" ry="6" fill="#2878E5" opacity="0.09" />

    <!-- 班级名册：一张卡 + 两个头像 + 名单线 -->
    <g v-if="variant === 'classes'">
      <rect x="24" y="20" width="112" height="76" rx="10" fill="#F8FBFF" stroke="#DCEAF9" />
      <circle cx="50" cy="44" r="10" fill="#eaf2fe" stroke="#A0CFFF" />
      <path d="M45.5 44.5a4.5 4.5 0 1 0 9 0a4.5 4.5 0 1 0-9 0" fill="#A0CFFF" opacity="0.55" />
      <rect x="68" y="38" width="46" height="6" rx="3" fill="#D9ECFF" />
      <rect x="68" y="48" width="30" height="5" rx="2.5" fill="#EDF2F7" />
      <circle cx="50" cy="74" r="10" fill="#eaf2fe" stroke="#A0CFFF" />
      <path d="M45.5 74.5a4.5 4.5 0 1 0 9 0a4.5 4.5 0 1 0-9 0" fill="#A0CFFF" opacity="0.55" />
      <rect x="68" y="68" width="40" height="6" rx="3" fill="#D9ECFF" />
      <rect x="68" y="78" width="26" height="5" rx="2.5" fill="#EDF2F7" />
      <circle cx="124" cy="30" r="9" fill="#fff" stroke="#A0CFFF" />
      <path d="M124 26v8M120 30h8" stroke="#2878E5" stroke-width="1.8" stroke-linecap="round" />
    </g>

    <!-- 计划：清单卡，第一项已完成 -->
    <g v-else-if="variant === 'plans'">
      <rect x="30" y="18" width="100" height="80" rx="10" fill="#F8FBFF" stroke="#DCEAF9" />
      <circle cx="50" cy="40" r="8" fill="#2878E5" />
      <path d="M46.5 40l2.6 2.6 4.6-5" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
      <rect x="66" y="36" width="48" height="6" rx="3" fill="#D9ECFF" />
      <circle cx="50" cy="62" r="8" fill="#fff" stroke="#A0CFFF" />
      <circle cx="50" cy="62" r="2.6" fill="#A0CFFF" />
      <rect x="66" y="58" width="40" height="6" rx="3" fill="#EDF2F7" />
      <circle cx="50" cy="84" r="8" fill="#fff" stroke="#A0CFFF" />
      <circle cx="50" cy="84" r="2.6" fill="#A0CFFF" />
      <rect x="66" y="80" width="30" height="6" rx="3" fill="#EDF2F7" />
      <path d="M30 104h100" stroke="#DCEAF9" stroke-dasharray="4 5" stroke-linecap="round" />
    </g>

    <!-- 评价：带勾的评审板 -->
    <g v-else-if="variant === 'evaluations'">
      <rect x="34" y="22" width="92" height="76" rx="10" fill="#F8FBFF" stroke="#DCEAF9" />
      <rect x="62" y="16" width="36" height="12" rx="6" fill="#eaf2fe" stroke="#A0CFFF" />
      <rect x="48" y="44" width="52" height="6" rx="3" fill="#D9ECFF" />
      <rect x="48" y="58" width="64" height="5" rx="2.5" fill="#EDF2F7" />
      <rect x="48" y="70" width="44" height="5" rx="2.5" fill="#EDF2F7" />
      <circle cx="116" cy="76" r="12" fill="#fff" stroke="#67C23A" stroke-width="2" />
      <path d="M110 76l4.2 4.2 7.4-8.2" stroke="#67C23A" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
    </g>

    <!-- 学习记录：两张叠放卡 + 时钟 -->
    <g v-else-if="variant === 'records'">
      <rect x="46" y="24" width="78" height="68" rx="10" fill="#F1F7FF" stroke="#DCEAF9" transform="rotate(6 85 58)" />
      <rect x="30" y="26" width="78" height="68" rx="10" fill="#fff" stroke="#DCEAF9" />
      <rect x="42" y="42" width="42" height="6" rx="3" fill="#D9ECFF" />
      <rect x="42" y="56" width="54" height="5" rx="2.5" fill="#EDF2F7" />
      <rect x="42" y="68" width="36" height="5" rx="2.5" fill="#EDF2F7" />
      <circle cx="118" cy="42" r="13" fill="#fff" stroke="#A0CFFF" stroke-width="2" />
      <path d="M118 35v7l5 3" stroke="#2878E5" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
    </g>

    <!-- 搜索无结果：放大镜 + 空清单 -->
    <g v-else>
      <rect x="30" y="26" width="78" height="68" rx="10" fill="#F8FBFF" stroke="#DCEAF9" />
      <rect x="42" y="42" width="42" height="6" rx="3" fill="#D9ECFF" />
      <rect x="42" y="56" width="54" height="5" rx="2.5" fill="#EDF2F7" />
      <rect x="42" y="68" width="34" height="5" rx="2.5" fill="#EDF2F7" />
      <circle cx="112" cy="72" r="16" fill="#fff" stroke="#2878E5" stroke-width="2.4" />
      <path d="M124 84l10 10" stroke="#2878E5" stroke-width="2.4" stroke-linecap="round" />
      <path d="M105 72h14" stroke="#A0CFFF" stroke-width="1.8" stroke-linecap="round" />
    </g>
  </svg>
</template>

<style scoped>
.empty-art {
  display: block;
  width: 148px;
  height: auto;
}
</style>
