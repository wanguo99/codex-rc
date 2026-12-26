<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { definitelyNotSent } from '../api'
import { checkPlanRelease, readPlanRelease, releasePlan } from '../adapters/planRelease'
import { operationSettled } from '../domain/operation'
import type { EnvironmentScope } from '../domain/scope'
import type { ThreadSummary } from '../domain/session'

const props = defineProps<{
  scope: EnvironmentScope
  thread: ThreadSummary
  enabled: boolean
  disabled: boolean
}>()
const emit = defineEmits<{ lock: [locked: boolean] }>()
const scope = { ...props.scope, threadId: props.thread.id }
const lifetime = new AbortController()
let inspection: AbortController | undefined
const busy = ref('')
const revision = ref('')
const receipt = ref('')
const released = ref(false)
const notice = ref('')
const reasons = {
  busy: '请等当前轮结束后再应用。',
  pending: '请先处理待交互请求，或等待排队消息处理完毕。',
  goal: '有活动目标，请等目标完成后再应用，无需手动停止。',
  waiting: '正在等待会话卸载，卸载后请手动恢复。',
  unavailable: '暂时无法核对会话，请稍后重试。',
  unsaved: '此会话尚无可恢复的历史记录。',
}
const blocked = computed(() => {
  const { thread } = props
  if (
    !thread.attached ||
    thread.id !== scope.threadId ||
    props.scope.target !== scope.target ||
    props.scope.epoch !== scope.epoch
  )
    return reasons.unavailable
  if (
    thread.pendingCount ||
    thread.needsAttention ||
    thread.pendingUncertain ||
    thread.blockingAttention ||
    thread.flags.length
  )
    return reasons.pending
  if (thread.status !== 'idle' || thread.activeTurnId) return reasons.busy
  return ''
})
const locked = computed(() => !!(busy.value || revision.value || receipt.value || released.value))
watch(locked, (value) => emit('lock', value))
watch([blocked, () => props.disabled, () => props.thread.goalRevision, () => props.enabled], () => {
  inspection?.abort()
  revision.value = ''
  notice.value = ''
})
onBeforeUnmount(() => {
  lifetime.abort()
  inspection?.abort()
  emit('lock', false)
})

async function inspect() {
  if (props.disabled || locked.value || blocked.value || lifetime.signal.aborted) return
  busy.value = '正在核对会话…'
  notice.value = ''
  const read = (inspection = new AbortController())
  try {
    const view = await readPlanRelease(scope, read.signal)
    if (read.signal.aborted || props.disabled || blocked.value) return
    if (view.pendingOperationId) receipt.value = view.pendingOperationId
    else if (view.state !== 'ready') notice.value = reasons[view.state] ?? reasons.unavailable
    else if (view.enabled !== props.enabled) notice.value = '设置已变化，请收起后重新展开计划工具设置。'
    else revision.value = view.revision!
  } catch {
    if (!read.signal.aborted) notice.value = reasons.unavailable
  } finally {
    busy.value = ''
  }
}

async function submit() {
  const { signal } = lifetime
  const id = receipt.value
  const expected = revision.value
  if (signal.aborted || busy.value || (!id && (!expected || props.disabled || blocked.value))) return
  busy.value = id ? '正在核对结果…' : '正在暂停订阅…'
  revision.value = ''
  try {
    const record = id
      ? await checkPlanRelease(scope, id, signal)
      : await releasePlan(scope, expected, (key) => {
          receipt.value = key
        })
    if (signal.aborted || !operationSettled(record)) return
    receipt.value = ''
    released.value = record.state === 'confirmed'
    if (!released.value)
      notice.value =
        record.state === 'rejected' ? '未能暂停订阅，请重新核对会话。' : '已人工核对，请重新检查会话状态。'
  } catch (error) {
    if (!id && definitelyNotSent(error)) receipt.value = ''
    if (!receipt.value) notice.value = '未能暂停订阅，请重新核对会话。'
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <p v-if="busy" role="status">{{ busy }}</p>
  <p v-else-if="released" role="status">已暂停本会话的 RC 订阅。卸载后请手动恢复原会话。</p>
  <template v-else-if="receipt">
    <p role="status">应用结果待核对，请勿重复提交。</p>
    <code>{{ receipt }}</code>
    <button type="button" class="outline" @click="submit">核对结果</button>
  </template>
  <template v-else-if="revision">
    <p>
      计划工具已保存为「{{ enabled ? '开启' : '关闭' }}」。原会话不能热更新，确认后本账号所有 RC
      页面将暂停订阅这一条会话。
    </p>
    <p>卸载会关闭本会话的 MCP 连接，工具临时状态可能丢失。卸载后请手动恢复原会话。</p>
    <p>其他终端可能延迟卸载。约 2 分钟后若仍在使用，RC 会恢复监控。无需停止目标或强制断开。</p>
    <div class="tool-actions">
      <button type="button" class="outline" @click="revision = ''">取消</button>
      <button type="button" class="primary" :disabled="disabled || !!blocked" @click="submit">
        确认应用
      </button>
    </div>
  </template>
  <template v-else>
    <button type="button" class="outline" :disabled="disabled || !!blocked" @click="inspect">
      应用到原会话
    </button>
    <p v-if="blocked || notice" role="status">{{ blocked || notice }}</p>
  </template>
</template>
