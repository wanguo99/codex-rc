<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'
import { definitelyNotSent } from '../../shared/requestFailure'
import type { PlanReleasePort } from '../../ports/planTools'
import { usePlanTools } from './usePlanTools'
import { backdropDismiss } from '../../shared/browser/backdropDismiss'
import { operationSettled } from '../../domain/operation'
import type { EnvironmentScope } from '../../domain/scope'
import type { ThreadSummary } from '../../domain/session'

const props = defineProps<{
  scope: EnvironmentScope
  thread: ThreadSummary
  enabled: boolean
  disabled: boolean
}>()
const emit = defineEmits<{ lock: [locked: boolean] }>()
const scope = { ...props.scope, threadId: props.thread.id }
const { service, lifetime, current } = usePlanTools(props)
let api: PlanReleasePort
let inspection: AbortController | undefined
const busy = ref('')
const revision = ref('')
const apply = useTemplateRef<HTMLButtonElement>('apply')
const review = useTemplateRef<HTMLDialogElement>('review')
const dismiss = backdropDismiss(() => (revision.value = ''))
const feedback = useTemplateRef<HTMLElement>('feedback')
const receipt = ref('')
const released = ref(false)
const notice = ref('')
const interrupted = '会话或设置已变化，本次未提交。请重新核对。'
const reasons = {
  busy: '请等当前轮结束后再应用。',
  pending: '请先处理待交互请求，或等待排队消息处理完毕。',
  goal: '有活动目标，请等目标完成或暂停后再应用。原目标会保留。',
  waiting: '正在等待会话卸载。看到「恢复会话」后请手动恢复。',
  unavailable: '暂时无法核对会话，请稍后重试。',
  unsaved: '此会话尚无可恢复的历史记录。',
}
const blocked = computed(() => {
  const { thread } = props
  if (!thread.attached || thread.id !== scope.threadId || !current.value) return reasons.unavailable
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
watch(
  revision,
  (value) => {
    if (value) review.value?.showModal()
    else {
      review.value?.close()
      if (!busy.value) apply.value?.focus({ preventScroll: true })
    }
  },
  { flush: 'post' },
)
watch(
  [notice, busy, released, receipt],
  () => {
    if (!busy.value && !revision.value) feedback.value?.scrollIntoView({ block: 'nearest' })
  },
  { flush: 'post' },
)
watch(
  [blocked, () => props.disabled, () => props.thread.goalRevision, () => props.enabled],
  ([reason, , goal], [previous, , oldGoal]) => {
    if (inspection || revision.value) {
      inspection?.abort()
      revision.value = ''
      notice.value = interrupted
    } else if (notice.value !== interrupted && (reason !== previous || goal !== oldGoal)) {
      notice.value = ''
    }
  },
)
onBeforeUnmount(() => {
  inspection?.abort()
  emit('lock', false)
})

async function inspect() {
  if (!service || props.disabled || locked.value || blocked.value || lifetime.signal.aborted) return
  busy.value = '正在核对会话…'
  notice.value = ''
  const read = (inspection = new AbortController())
  try {
    api ??= await service.release()
    if (read.signal.aborted) return
    const view = await api.inspect(scope, read.signal)
    if (read.signal.aborted || props.disabled || blocked.value) return
    if (view.pendingOperationId) receipt.value = view.pendingOperationId
    else if (view.state !== 'ready') notice.value = reasons[view.state] ?? reasons.unavailable
    else if (view.enabled !== props.enabled) notice.value = '设置已变化，请收起后重新展开计划工具设置。'
    else revision.value = view.revision!
  } catch {
    if (!read.signal.aborted) notice.value = reasons.unavailable
  } finally {
    inspection = undefined
    busy.value = ''
  }
}

async function submit() {
  const { signal } = lifetime
  const id = receipt.value
  const expected = revision.value
  if (
    !current.value ||
    signal.aborted ||
    busy.value ||
    (!id && (!expected || props.disabled || blocked.value))
  )
    return
  notice.value = ''
  busy.value = id ? '正在核对结果…' : '正在暂停订阅…'
  revision.value = ''
  try {
    const record = id
      ? await api.check(scope, id, signal)
      : await api.release(scope, expected, (key) => {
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
  <template v-if="service">
    <p v-if="released && current" ref="feedback" role="status">
      已暂停本会话的 RC 订阅。卸载后请点「恢复会话」手动恢复。
    </p>
    <template v-else-if="receipt && !busy && current">
      <p ref="feedback" role="status">应用结果待核对，请勿重复提交。</p>
      <code>{{ receipt }}</code>
      <button type="button" class="outline" @click="submit">核对结果</button>
    </template>
    <template v-else>
      <p ref="feedback" role="status">
        {{ busy || blocked || notice || '其他终端如已打开同一会话，请先退出。核对通过后还需确认应用。' }}
      </p>
      <button
        ref="apply"
        type="button"
        class="outline"
        aria-haspopup="dialog"
        :disabled="disabled || !!blocked || !!busy"
        @click="inspect"
      >
        应用到原会话
      </button>
    </template>
    <dialog
      ref="review"
      class="release-review"
      aria-label="确认应用计划工具"
      @keydown.esc.stop
      @cancel.prevent="revision = ''"
      v-on="dismiss"
    >
      <section v-if="revision" class="dialog">
        <div class="dialog-body" tabindex="0">
          <h3>确认应用计划工具</h3>
          <strong dir="auto">{{ thread.title }}</strong>
          <p>请先在其他终端退出同一会话。桌面客户端或共用此 SSH 的其他 RC 账号也可能阻止卸载。</p>
          <p>
            计划工具已保存为「{{ enabled ? '开启' : '关闭' }}」。确认后，本账号所有 RC
            页面将暂停订阅这一条会话，保留原目标。
          </p>
          <p>卸载会关闭本会话的 MCP 连接，工具临时状态可能丢失。</p>
          <p>卸载后请点「恢复会话」。手动恢复时才会读取新设置。</p>
          <p class="muted">通常需等待约 60 秒。约 75 秒后若仍未卸载，RC 会恢复监控。</p>
        </div>
        <footer class="dialog-footer tool-actions">
          <button type="button" class="outline" autofocus @click="revision = ''">取消</button>
          <button type="button" class="primary" :disabled="disabled || !!blocked" @click="submit">
            确认应用
          </button>
        </footer>
      </section>
    </dialog>
  </template>
</template>

<style scoped>
.release-review {
  width: min(420px, 100% - 24px);
  max-width: none;
  max-height: none;
  margin: auto;
  padding: 0;
  background: transparent;
  border: 0;
}
.release-review::backdrop {
  background: var(--backdrop);
}
.release-review .dialog-body {
  display: grid;
  gap: 10px;
  padding: 16px;
  line-height: 1.55;
}
h3 {
  margin: 0;
  font-size: 18px;
}
.dialog-footer {
  flex: none;
  padding: 12px 16px;
}
</style>
