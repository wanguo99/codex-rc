<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import TurnActivity from './TurnActivity.vue'
import { request, type ApiSchema } from './api'
import type { ThreadSummary, Turn } from './types'
import type { ActivityPage, SessionDetails } from './domain/session'
const props = defineProps<{
  thread: ThreadSummary
  connected: boolean
  readOnly?: boolean
  turns?: Turn[]
  loadDetails?: (signal: AbortSignal) => Promise<SessionDetails>
  activityPage?: (turnId: string, cursor: string | null, signal: AbortSignal) => Promise<ActivityPage>
}>()
const children = ref<SessionDetails['children']>([]),
  goal = ref<SessionDetails['goal']>(null),
  error = ref(''),
  loading = ref(false)
const tab = ref<'goal' | 'overview' | 'usage' | 'activity'>('goal')
let controller: AbortController | null = null
onBeforeUnmount(() => controller?.abort())
async function load() {
  if (!props.connected || props.readOnly) return
  controller?.abort()
  const active = new AbortController()
  controller = active
  const id = props.thread.id
  loading.value = true
  error.value = ''
  if (props.loadDetails) {
    try {
      const result = await props.loadDetails(active.signal)
      if (active.signal.aborted) return
      children.value = result.children
      goal.value = result.goal
      if (result.unavailable) error.value = '部分详情在当前后台不可用。'
    } catch (e) {
      if (!active.signal.aborted) error.value = (e as Error).message
    } finally {
      if (!active.signal.aborted) loading.value = false
    }
    return
  }
  const prefix = `/api/v1/threads/${encodeURIComponent(id)}`
  const [childResult, goalResult] = await Promise.allSettled([
    request<ApiSchema<'ChildrenResponse'>>(prefix + '/children', undefined, 'GET', active.signal),
    request<ApiSchema<'GoalResponse'>>(prefix + '/goal', undefined, 'GET', active.signal),
  ])
  if (props.thread.id !== id || active.signal.aborted) return
  children.value = childResult.status === 'fulfilled' ? (childResult.value.items ?? []) : []
  goal.value = goalResult.status === 'fulfilled' ? goalResult.value.goal : null
  if (childResult.status === 'rejected' || goalResult.status === 'rejected')
    error.value = '部分详情在当前后台不可用。'
  loading.value = false
}
watch(
  [() => props.thread.id, () => props.connected, () => props.readOnly],
  () => {
    controller?.abort()
    children.value = []
    goal.value = null
    void load()
  },
  { immediate: true },
)
</script>
<template>
  <section class="thread-extra">
    <nav class="detail-tabs" aria-label="详情分区">
      <button class="outline" :aria-pressed="tab === 'goal'" @click="tab = 'goal'">目标/子会话</button
      ><button class="outline" :aria-pressed="tab === 'overview'" @click="tab = 'overview'">概览</button
      ><button class="outline" :aria-pressed="tab === 'usage'" @click="tab = 'usage'">模型/使用量</button
      ><button class="outline" :aria-pressed="tab === 'activity'" @click="tab = 'activity'">执行摘要</button>
    </nav>
    <div v-if="tab === 'overview'" class="muted small">
      <p>会话：{{ thread.id }}</p>
      <p>来源：{{ thread.source }} · {{ thread.status }}</p>
      <p>最后活动：{{ new Date(thread.updatedAt * 1000).toLocaleString() }}</p>
      <p>分叉功能：等待官方真实隔离验收，当前不可用。</p>
    </div>
    <div v-else-if="tab === 'usage'" class="muted small">
      <p>后续模型：{{ thread.model ?? '未知' }}</p>
      <p>当前轮次重路由：{{ thread.actualModel ?? '未知' }}</p>
      <p>上下文估计剩余：{{ thread.contextRemainingPercent ?? '未知' }}%</p>
      <p>手动上下文压缩：等待官方真实隔离验收，当前不可用。</p>
    </div>
    <div v-else-if="tab === 'activity'">
      <p class="muted small">仅已加载轮次，执行记录不代表当前宿主文件内容。</p>
      <TurnActivity
        v-for="turn in (turns ?? [])
          .filter((t) => t.hasActivity)
          .slice(-10)
          .reverse()"
        :key="turn.id"
        :thread-id="thread.id"
        :turn-id="turn.id"
        :connected="connected"
        :summary="true"
        :load-page="activityPage ? (cursor, signal) => activityPage!(turn.id, cursor, signal) : undefined"
        :cached-count="turn.cachedActivityCount"
      />
      <p v-if="!(turns ?? []).some((t) => t.hasActivity)" class="muted small">当前加载范围没有执行记录。</p>
    </div>
    <template v-else>
      <div class="extra-heading">
        <strong>任务目标与子会话</strong
        ><button class="outline" :disabled="loading || !connected || readOnly" @click="load">刷新</button>
      </div>
      <p v-if="readOnly" class="muted small">恢复会话后可读取实时任务与子会话信息。</p>
      <p v-else-if="error" class="muted small">{{ error }}</p>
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
      <p v-if="!children.length" class="muted small">无可见子会话</p></template
    >
  </section>
</template>
<style scoped>
.detail-tabs {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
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
