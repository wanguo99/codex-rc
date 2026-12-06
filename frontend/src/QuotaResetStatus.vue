<script setup lang="ts">
import { computed } from 'vue'
import { quotaResetSummary, type Limits } from './domain/usage'

const props = defineProps<{ limits: Limits | null; stale: boolean }>()
const summary = computed(() => quotaResetSummary(props.limits))
</script>
<template>
  <span
    class="status-control quota-reset-control"
    :title="'额度重置时间（浏览器本地时间）：' + summary.detail + (stale ? ' · 上次读取' : '')"
  >
    重置 {{ summary.compact }}<template v-if="stale"> · 旧</template>
  </span>
</template>
