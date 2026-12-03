<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ComposerInput from './ComposerInput.vue'
import { ApiError, opaqueId, request } from './api'
import type { components } from './generated-central-api'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Operation = Schema<'OperationView'>
type ThreadAction = 'resume' | 'message' | 'interrupt'
const props = defineProps<{
  targetId: string
  threadId: string
  epoch: string
  revision: number
  loaded: boolean | null
  draft: string
  inlineInteractions?: boolean
}>()
const templates = defineModel<string[]>('templates', { required: true })
const emit = defineEmits<{
  changed: []
  updateDraft: [target: string, epoch: string, thread: string, value: string]
  fail: [error: unknown]
  outgoing: [operation: { id: string; text: string; startedAtMs: number; expectedTurnId: string | null }]
  result: [id: string, state: Operation['state']]
  reviewed: [id: string]
  interaction: [event: MouseEvent]
}>()
const draft = computed({
  get: () => props.draft,
  set: (value) => emit('updateDraft', props.targetId, props.epoch, props.threadId, value),
})
const base = '/api/v2/targets/' + encodeURIComponent(props.targetId)
const threadPath = base + '/threads/' + encodeURIComponent(props.threadId)
const control = ref<Schema<'ControlView'> | null>(null)
const operations = ref<Operation[]>([])
const busy = ref(false),
  error = ref(''),
  readError = ref(''),
  showRecords = ref(false)
const lostOperation = ref<string | null>(null)
const scope = new AbortController()
let loading = false,
  refreshAgain = false,
  timer: number | undefined
const blocked = computed(
  () =>
    !!lostOperation.value ||
    operations.value.some(
      (op) =>
        op.state === 'submitting' ||
        op.state === 'awaiting_confirmation' ||
        (op.state === 'unknown' && !op.reviewed),
    ),
)
const thread = computed(() => control.value?.thread)
const canSend = computed(
  () =>
    !!thread.value?.attached &&
    thread.value.canSend &&
    !thread.value.needsAttention &&
    !thread.value.pendingUncertain &&
    !blocked.value &&
    !busy.value &&
    (thread.value.status === 'idle' || (thread.value.status === 'active' && !!thread.value.activeTurnId)),
)
function failure(e: unknown) {
  if (scope.signal.aborted) return
  if (e instanceof ApiError && e.status === 401) emit('fail', e)
  error.value = e instanceof Error ? e.message : '操作失败。'
}
async function load() {
  if (scope.signal.aborted) return
  if (loading) {
    refreshAgain = true
    return
  }
  loading = true
  try {
    const [value, records] = await Promise.all([
      request<Schema<'ControlView'>>(threadPath + '/control', undefined, 'GET', scope.signal),
      request<Schema<'OperationList'>>(
        base + '/operations?' + new URLSearchParams({ threadId: props.threadId }),
        undefined,
        'GET',
        scope.signal,
      ),
    ])
    if (scope.signal.aborted) return
    if (
      value.epoch !== props.epoch ||
      value.targetId !== props.targetId ||
      value.thread.id !== props.threadId
    ) {
      control.value = null
      throw new Error('连接已变化，请重新打开会话。')
    }
    control.value = value
    readError.value = ''
    operations.value = records.items
    const recovered = records.items.find((op) => op.operationId === lostOperation.value)
    if (recovered) {
      lostOperation.value = null
      emit('result', recovered.operationId, recovered.state)
    }
  } catch (e) {
    if (!scope.signal.aborted) {
      control.value = null
      if (e instanceof ApiError && e.status === 401) emit('fail', e)
      readError.value = e instanceof Error ? e.message : '读取操作状态失败。'
    }
  } finally {
    loading = false
    if (refreshAgain && !scope.signal.aborted) {
      refreshAgain = false
      void load()
    }
  }
}
async function perform(
  action: ThreadAction,
  fields: Record<string, unknown>,
  text?: string,
  clearDraft = false,
) {
  if (!control.value || busy.value || blocked.value) return
  const id = opaqueId()
  busy.value = true
  error.value = ''
  const before = draft.value
  if (action === 'message' && text) {
    emit('outgoing', {
      id,
      text,
      startedAtMs: Date.now(),
      expectedTurnId: thread.value?.activeTurnId ?? null,
    })
    if (clearDraft) draft.value = ''
  }
  const path = threadPath + { resume: '/resume', message: '/messages', interrupt: '/interrupt' }[action]
  try {
    const result = await request<Operation>(path, {
      operationId: id,
      connectionEpoch: props.epoch,
      ...fields,
    })
    if (scope.signal.aborted) return
    if (
      result.targetId !== props.targetId ||
      result.threadId !== props.threadId ||
      result.operationId.replaceAll('-', '') !== id.replaceAll('-', '')
    ) {
      lostOperation.value = id
      throw new Error('操作确认响应不完整，请核对操作记录。')
    }
    operations.value = [result, ...operations.value.filter((op) => op.operationId !== result.operationId)]
    emit('result', id, result.state)
    if (result.state === 'confirmed') emit('changed')
    else {
      error.value =
        result.state === 'rejected' ? '当前会话状态已变化，操作未执行。' : '操作结果尚未确认，请核对原终端。'
      if (result.state === 'rejected' && clearDraft && !draft.value) draft.value = before
      if (
        result.state === 'unknown' ||
        result.state === 'submitting' ||
        result.state === 'awaiting_confirmation'
      )
        showRecords.value = true
    }
  } catch (e) {
    if (scope.signal.aborted) return
    if (!(e instanceof ApiError) || e.status === 0 || e.status >= 500) {
      lostOperation.value = id
      showRecords.value = true
      emit('result', id, 'unknown')
    } else {
      emit('result', id, 'rejected')
      if (clearDraft && !draft.value) draft.value = before
    }
    failure(e)
  } finally {
    if (!scope.signal.aborted) {
      control.value = null
      busy.value = false
      void load()
    }
  }
}
function send(template?: string) {
  const text = (template ?? draft.value).trim()
  if (!canSend.value || !text || text.length > 16000) return
  void perform(
    'message',
    { text, expectedTurnId: thread.value?.activeTurnId ?? null },
    text,
    template === undefined,
  )
}
function composerKey(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && canSend.value) {
    e.preventDefault()
    if (!e.repeat) send()
  }
}
function interrupt() {
  if (!thread.value?.activeTurnId || !window.confirm('确认中断这个环境中的当前任务？')) return
  void perform('interrupt', { expectedTurnId: thread.value.activeTurnId })
}
async function review(op: Operation) {
  if (busy.value || !window.confirm('确认已在原终端核对这次操作的实际结果？')) return
  busy.value = true
  error.value = ''
  try {
    const result = await request<Operation>(
      base + '/operations/' + encodeURIComponent(op.operationId) + '/review',
      {},
    )
    if (!scope.signal.aborted)
      operations.value = operations.value.map((item) =>
        item.operationId === result.operationId ? result : item,
      )
  } catch (e) {
    failure(e)
  } finally {
    if (!scope.signal.aborted) {
      busy.value = false
      void load()
    }
  }
}
function clearUnrecorded() {
  if (!lostOperation.value || busy.value || !window.confirm('已在原终端核对，确认允许新的人工操作？')) return
  emit('reviewed', lostOperation.value)
  lostOperation.value = null
  error.value = ''
}
watch(blocked, (value) => {
  if (value) showRecords.value = true
})
watch(
  () => props.revision,
  () => {
    void load()
  },
)
onMounted(() => {
  void load()
  timer = window.setInterval(() => {
    if (!busy.value) void load()
  }, 5000)
})
onBeforeUnmount(() => {
  scope.abort()
  clearInterval(timer)
})
</script>
<template>
  <section class="central-control" aria-label="会话操作">
    <p v-if="readError" class="muted small" role="status">{{ readError }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <template v-if="thread">
      <button
        v-if="!thread.attached"
        class="primary"
        :disabled="busy || blocked"
        @click="perform('resume', {})"
      >
        {{ loaded ? '接入会话' : '恢复原会话' }}
      </button>
      <template v-else>
        <button
          v-if="thread.needsAttention && !inlineInteractions"
          class="outline"
          @click="emit('interaction', $event)"
        >
          查看待处理交互
        </button>
        <ComposerInput
          v-model="draft"
          v-model:templates="templates"
          :disabled="!thread.canSend || blocked"
          :can-send-template="canSend"
          :placeholder="thread.needsAttention ? '等待交互后发送' : 'Enter 发送 · Shift+Enter 换行'"
          @send-template="send"
          @keydown="composerKey"
        >
          <template #send>
            <button type="button" class="primary send" :disabled="!canSend || !draft.trim()" @click="send()">
              {{ thread.status === 'active' ? '补充' : '发送' }}
            </button>
          </template>
        </ComposerInput>
        <button v-if="thread.activeTurnId" class="outline" :disabled="busy || blocked" @click="interrupt">
          中断任务
        </button>
      </template>
    </template>
    <p v-else class="muted small" role="status">正在核对会话操作状态…</p>
    <button class="outline" :aria-expanded="showRecords" @click="showRecords = !showRecords">操作记录</button>
    <div v-if="showRecords" class="central-operation-records">
      <button type="button" class="outline" @click="load">刷新记录</button>
      <p v-if="lostOperation" role="status" class="small">
        操作 {{ lostOperation }} 尚未取得服务器确认，请核对原终端。
        <button type="button" class="outline" :disabled="busy" @click="clearUnrecorded">已核对</button>
      </p>
      <div v-for="op in operations" :key="op.operationId" class="central-operation-row">
        <div>
          {{
            {
              resume: '接入/恢复',
              message: '发送消息',
              interrupt: '中断任务',
              interaction: '人工交互',
              create: '新建会话',
              rename: '重命名',
              archive: '归档',
              unarchive: '恢复归档',
              delete: '永久删除',
            }[op.action]
          }}
          ·
          {{
            {
              submitting: '提交中',
              awaiting_confirmation: '等待 Codex 确认',
              confirmed: '已确认',
              rejected: '已拒绝',
              unknown: '结果未知',
            }[op.state]
          }}
          <small class="muted">{{ new Date(op.updatedAt * 1000).toLocaleString() }}</small>
        </div>
        <small class="muted mono">{{ op.operationId }}</small>
        <button
          v-if="op.state === 'unknown' && !op.reviewed"
          class="outline"
          :disabled="busy"
          @click="review(op)"
        >
          已核对
        </button>
        <small v-else-if="op.reviewed" class="muted">已人工核对</small>
      </div>
      <p v-if="!operations.length && !lostOperation" class="muted small">暂无操作记录</p>
    </div>
  </section>
</template>
<style scoped>
.central-control {
  margin-top: 0.65rem;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  justify-items: start;
  gap: 0.4rem;
}
.central-control :deep(.composer-input),
.central-control p,
.central-operation-records {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
}
.central-control :deep(.composer-input textarea) {
  display: block;
  width: 100%;
  box-sizing: border-box;
  min-height: 36px;
  max-height: 160px;
  padding: 6px;
  font-size: 1rem;
  resize: none;
  color: var(--text);
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 6px;
}
.central-operation-records {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.6rem;
  display: grid;
  gap: 0.5rem;
  overflow-wrap: anywhere;
}
.central-operation-row {
  border-top: 1px solid var(--border);
  display: grid;
  gap: 0.3rem;
  padding-top: 0.4rem;
}
.central-operation-row button {
  justify-self: start;
}
.central-operation-row small {
  display: block;
}
</style>
