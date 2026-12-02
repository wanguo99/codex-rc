<script setup lang="ts">
import { ref, watch } from 'vue'
import { request } from './api'
import type { ThreadSummary } from './types'
const props = defineProps<{ thread: ThreadSummary; connected: boolean }>()
interface Child {
  id: string
  parentId?: string
  title: string
  role?: string
  status?: string
}
interface Goal {
  objective: string
  status: string
  tokenBudget?: number
  tokensUsed?: number
  timeUsedSeconds?: number
}
const children = ref<Child[]>([]),
  goal = ref<Goal | null>(null),
  error = ref(''),
  loading = ref(false)
async function load() {
  if (!props.connected) return
  const id = props.thread.id
  loading.value = true
  error.value = ''
  const prefix = `/api/v1/threads/${encodeURIComponent(id)}`
  const [childResult, goalResult] = await Promise.allSettled([
    request<{ items: Child[] }>(prefix + '/children'),
    request<{ goal: Goal | null }>(prefix + '/goal'),
  ])
  if (props.thread.id !== id) return
  children.value = childResult.status === 'fulfilled' ? (childResult.value.items ?? []) : []
  goal.value = goalResult.status === 'fulfilled' ? goalResult.value.goal : null
  if (childResult.status === 'rejected' || goalResult.status === 'rejected')
    error.value = '部分详情在当前后台不可用。'
  loading.value = false
}
watch(
  () => [props.thread.id, props.connected],
  () => {
    children.value = []
    goal.value = null
    void load()
  },
  { immediate: true },
)
</script>
<template>
  <section class="thread-extra">
    <div class="extra-heading">
      <strong>任务目标与子会话</strong
      ><button class="outline" :disabled="loading || !connected" @click="load">刷新</button>
    </div>
    <p v-if="error" class="muted small">{{ error }}</p>
    <div v-if="goal" class="goal-card">
      <p>{{ goal.objective }}</p>
      <small
        >{{ goal.status }} · {{ goal.tokensUsed?.toLocaleString() ?? '—' }} Token<span
          v-if="goal.tokenBudget"
        >
          / {{ goal.tokenBudget.toLocaleString() }}</span
        ></small
      >
    </div>
    <p v-else class="muted small">未报告任务目标</p>
    <div v-for="child in children" :key="child.id" class="child-row">
      <span>↳ {{ child.title }}</span
      ><small>{{ child.role ?? 'Agent' }} · {{ child.status ?? '未知' }}</small>
    </div>
    <p v-if="!children.length" class="muted small">无可见子会话</p>
  </section>
</template>
<style scoped>
.thread-extra {
  grid-column: 1/-1;
  padding-top: 10px;
  border-top: 1px solid var(--border);
  max-height: 260px;
  overflow: auto;
}
.extra-heading,
.child-row {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}
.goal-card {
  padding: 10px;
  background: var(--surface-soft);
  border-radius: 8px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
