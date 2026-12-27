<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { TaskContext } from './TaskProgress.vue'
import type { ThreadSummary } from '../domain/session'
import PlanToolSettings from './PlanToolSettings.vue'

const props = defineProps<
  Pick<TaskContext, 'scope' | 'environment' | 'requestPlan'> & {
    thread: ThreadSummary
    receivedSteps: boolean
    busy: boolean
    writable: boolean
  }
>()

const sending = ref(false)
const releasing = ref(false)
const sent = ref(false)
const result = ref('')
const lifetime = new AbortController()
onBeforeUnmount(() => lifetime.abort())
const hint = computed(() => {
  if (sending.value) return '正在核对本轮状态…'
  if (props.thread.collaborationMode === 'plan') return '请先退出 Plan 模式再更新阶段进度。'
  if (!props.requestPlan) return '请核对会话模式、待处理请求和权限。'
  return props.thread.activeTurnId
    ? '向当前轮发送更新进度的补充指令。'
    : '将发送一条消息，开启新一轮核对进度。'
})
async function update() {
  if (!props.requestPlan || sending.value || props.busy || sent.value || releasing.value) return
  sending.value = true
  const next = props.thread.activeTurnId
    ? '从当前进度继续，每完成一个阶段就更新完整清单。'
    : '只核对进度，不启动开发。'
  try {
    result.value = await props.requestPlan(
      props.scope,
      '请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。' +
        next +
        '工具不可用时请说明并在对话中列出进度。',
      lifetime.signal,
    )
    sent.value = !result.value
  } finally {
    sending.value = false
  }
}
watch(
  () => props.thread.planRevision,
  () => {
    if (!sending.value) {
      sent.value = false
      result.value = ''
    }
  },
)
</script>
<template>
  <section class="task-card" aria-label="更新阶段进度">
    <button
      type="button"
      class="outline"
      :disabled="busy || sending || sent || releasing || !requestPlan"
      @click="update"
    >
      {{ sending ? '正在发送…' : '更新工作计划' }}
    </button>
    <p class="muted" role="status">{{ sent ? '已发送请求。进度以 Codex 实际上报为准。' : result || hint }}</p>
    <PlanToolSettings
      v-model:releasing="releasing"
      :scope="scope"
      :thread="scope.threadId === thread.id ? thread : undefined"
      :received-steps="receivedSteps"
      :label="environment"
      :disabled="!writable || busy || sending"
    />
  </section>
</template>
