<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'
import type { TaskContext } from './TaskProgress.vue'
import type { ThreadSummary } from '../domain/session'
import PlanToolSettings from './PlanToolSettings.vue'
import PlanModeSwitch from './PlanModeSwitch.vue'

const props = defineProps<
  Pick<TaskContext, 'scope' | 'environment' | 'requestPlan' | 'mode'> & {
    thread: ThreadSummary
    receivedSteps: boolean
    busy: boolean
    writable: boolean
  }
>()

const sending = ref(false)
const releasing = ref(false)
const settings = useTemplateRef('settings')
defineExpose({ pending: computed(() => sending.value || releasing.value || settings.value?.pending) })
const sent = ref(false)
const result = ref('')
const lifetime = new AbortController()
onBeforeUnmount(() => lifetime.abort())
const request = computed(() =>
  props.busy || sending.value || sent.value || releasing.value ? undefined : props.requestPlan,
)
function hint() {
  if (props.thread.collaborationMode === 'plan') return '请先退出 Plan 模式再更新进度。'
  if (!props.requestPlan) return '请核对会话模式、待办和权限。'
  return props.thread.activeTurnId ? '向当前轮发送进度请求。' : '发送消息，新开一轮核对进度。'
}
async function update() {
  const send = request.value
  if (!send) return
  sending.value = true
  const next = props.thread.activeTurnId
    ? '从当前进度继续，每完成一个阶段就更新完整清单。'
    : '只核对进度，不启动开发。'
  try {
    result.value = await send(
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
    <div class="task-line plan-actions">
      <PlanModeSwitch
        v-if="mode"
        :thread="thread"
        :control="mode"
        :disabled="busy || sending || releasing || !writable"
      />
      <button type="button" class="outline" :disabled="!request" @click="update">
        {{ sending ? '正在发送…' : '更新工作计划' }}
      </button>
    </div>
    <p class="muted" role="status">{{ sent ? '已发送，等待 Codex 上报。' : result || hint() }}</p>
    <PlanToolSettings
      ref="settings"
      v-model:releasing="releasing"
      :scope="scope"
      :thread="scope.threadId === thread.id ? thread : undefined"
      :received-steps="receivedSteps"
      :label="environment"
      :disabled="!writable || busy || sending"
    />
  </section>
</template>
