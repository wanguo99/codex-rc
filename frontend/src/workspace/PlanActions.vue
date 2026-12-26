<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { TaskContext } from './TaskProgress.vue'
import type { ThreadSummary } from '../domain/session'
import PlanToolSettings from './PlanToolSettings.vue'

const props = defineProps<
  Pick<TaskContext, 'scope' | 'environment' | 'requestPlan'> & {
    thread: ThreadSummary
    busy: boolean
    writable: boolean
  }
>()

const sending = ref(false)
const sent = ref(false)
const result = ref('')
const lifetime = new AbortController()
onBeforeUnmount(() => lifetime.abort())
const hint = computed(() => {
  if (sending.value) return '正在核对本轮状态…'
  if (props.thread.collaborationMode === 'plan') return '请先退出 Plan 模式再更新步骤。'
  if (!props.requestPlan) return '请核对会话模式、待处理请求和权限。'
  return props.thread.activeTurnId
    ? '向当前轮发送补充指令，请 Codex 更新步骤。'
    : '将发送一条消息，开启新一轮核对进度。'
})
async function update() {
  if (!props.requestPlan || sending.value || props.busy || sent.value) return
  sending.value = true
  const next = props.thread.activeTurnId
    ? '从当前进度继续，每完成一阶段就同步更新。'
    : '只核对进度，不启动开发。'
  try {
    result.value = await props.requestPlan(
      props.scope,
      '请按本会话确认的方案和实际进度，调用原生 update_plan 创建或更新工作计划。已完成标为 completed，当前一步为 in_progress，其余为 pending。保留 Goal，不重做已完成的工作。' +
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
  <section class="task-card" aria-label="更新执行步骤">
    <button type="button" class="outline" :disabled="busy || sending || sent || !requestPlan" @click="update">
      {{ sending ? '正在发送…' : '更新工作计划' }}
    </button>
    <p class="muted" role="status">{{ sent ? '已发送请求。步骤以 Codex 实际上报为准。' : result || hint }}</p>
    <PlanToolSettings :scope="scope" :label="environment" :disabled="!writable" />
  </section>
</template>
