<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ApiError, opaqueId, request } from './api'
import PendingCard from './PendingCard.vue'
import type { Answer, Pending } from './types'
import type { components } from './generated-central-api'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Operation = Schema<'OperationView'>
const props = defineProps<{
  targetId: string
  threadId: string
  epoch: string
  targetLabel: string
  title: string
  revision: number
  modal: boolean
  automatic?: boolean
}>()
const emit = defineEmits<{
  close: []
  changed: []
  fail: [error: unknown]
  shown: [keys: string[]]
}>()
const endpoint = '/api/v2/targets/' + encodeURIComponent(props.targetId)
const threadPath = endpoint + '/threads/' + encodeURIComponent(props.threadId)
const scope = new AbortController()
const view = ref<Schema<'InteractionView'> | null>(null)
const records = ref<Operation[]>([])
const loading = ref(true)
const busy = ref(false)
const readError = ref('')
const error = ref('')
const lostOperation = ref<string | null>(null)
const dialog = ref<HTMLElement | null>(null)
const pending = computed(() => (view.value?.pending ?? []) as unknown as Pending[])
const blocked = computed(
  () =>
    !!lostOperation.value ||
    records.value.some(
      (op) =>
        op.state === 'submitting' ||
        op.state === 'awaiting_confirmation' ||
        (op.state === 'unknown' && !op.reviewed),
    ),
)
const canAnswer = computed(
  () => !!view.value?.attached && !view.value.pendingUncertain && !blocked.value && !busy.value,
)
const unresolved = computed(() =>
  records.value.filter(
    (op) =>
      op.state === 'submitting' ||
      op.state === 'awaiting_confirmation' ||
      (op.state === 'unknown' && !op.reviewed),
  ),
)
let timer: number | undefined,
  reading = false,
  again = false
let firstFocus = true
let readGeneration = 0

function fail(e: unknown, reading = false) {
  if (scope.signal.aborted) return
  if (e instanceof ApiError && e.status === 401) emit('fail', e)
  if (reading || busy.value) {
    view.value = null
    readError.value = e instanceof Error ? e.message : '读取待处理请求失败。'
  } else error.value = e instanceof Error ? e.message : '交互操作失败。'
}
function matches(op: Operation, id?: string) {
  return (
    op.targetId === props.targetId &&
    op.threadId === props.threadId &&
    (!id || op.operationId.replaceAll('-', '') === id.replaceAll('-', ''))
  )
}
async function load() {
  if (scope.signal.aborted) return
  if (reading) {
    again = true
    return
  }
  reading = true
  const generation = readGeneration
  try {
    const [next, recent] = await Promise.all([
      request<Schema<'InteractionView'>>(threadPath + '/interactions', undefined, 'GET', scope.signal),
      request<Schema<'OperationList'>>(
        endpoint + '/operations?' + new URLSearchParams({ threadId: props.threadId }),
        undefined,
        'GET',
        scope.signal,
      ),
    ])
    if (scope.signal.aborted || generation !== readGeneration) return
    if (
      next.targetId !== props.targetId ||
      next.threadId !== props.threadId ||
      next.epoch !== props.epoch ||
      recent.items.some((op) => !matches(op))
    )
      throw new Error('运行环境连接已变化，请重新打开。')
    view.value = next
    records.value = recent.items
    readError.value = ''
    if (lostOperation.value && recent.items.some((op) => matches(op, lostOperation.value!)))
      lostOperation.value = null
    emit(
      'shown',
      pending.value.map((item) => item.key),
    )
    if (props.modal && !next.needsAttention && !pending.value.length && !blocked.value && !busy.value) {
      emit('close')
      return
    }
    if (firstFocus && props.modal && !props.automatic && next.attached && pending.value.length) {
      firstFocus = false
      await nextTick()
      if (
        !scope.signal.aborted &&
        dialog.value &&
        (dialog.value === document.activeElement || !dialog.value.contains(document.activeElement))
      )
        dialog.value?.querySelector<HTMLElement>('.option-list, .question')?.focus({ preventScroll: true })
    } else if (props.modal && props.automatic) {
      await nextTick()
      if (!scope.signal.aborted && dialog.value && !dialog.value.contains(document.activeElement))
        dialog.value.focus({ preventScroll: true })
    }
  } catch (e) {
    if (generation === readGeneration) fail(e, true)
  } finally {
    loading.value = false
    reading = false
    if (again && !busy.value && !scope.signal.aborted) {
      again = false
      void load()
    }
  }
}
async function perform(action: 'resume' | 'interaction', key?: string, answer?: Answer) {
  if (busy.value || blocked.value || !view.value) return
  if (action === 'interaction' && (!canAnswer.value || !key || !answer)) return
  if (action === 'resume' && view.value.attached) return
  const id = opaqueId()
  busy.value = true
  readGeneration++
  error.value = ''
  const url =
    action === 'resume'
      ? threadPath + '/resume'
      : threadPath + '/interactions/' + encodeURIComponent(key!) + '/responses'
  try {
    const result = await request<Operation>(url, {
      operationId: id,
      connectionEpoch: props.epoch,
      ...(answer ?? {}),
    })
    if (scope.signal.aborted) return
    if (!matches(result, id) || result.action !== action) {
      lostOperation.value = id
      throw new Error('操作确认响应不完整，请核对原终端。')
    }
    records.value = [result, ...records.value.filter((op) => op.operationId !== result.operationId)]
    if (result.state === 'rejected') error.value = '请求已变化或选项不可用，未执行操作。'
    else if (result.state === 'unknown') error.value = '操作结果未知，请在原终端核对。'
    emit('changed')
  } catch (e) {
    if (scope.signal.aborted) return
    if (!(e instanceof ApiError) || e.status === 0 || e.status >= 500) lostOperation.value = id
    fail(e)
  } finally {
    if (!scope.signal.aborted) {
      busy.value = false
      void load()
    }
  }
}
async function review(op: Operation) {
  if (busy.value || !window.confirm('确认已在原终端核对这次操作的实际结果？')) return
  busy.value = true
  readGeneration++
  try {
    const result = await request<Operation>(
      endpoint + '/operations/' + encodeURIComponent(op.operationId) + '/review',
      {},
    )
    if (scope.signal.aborted) return
    if (!matches(result, op.operationId)) throw new Error('操作记录已变化，请刷新。')
    records.value = records.value.map((item) => (item.operationId === result.operationId ? result : item))
    emit('changed')
  } catch (e) {
    fail(e)
  } finally {
    if (!scope.signal.aborted) {
      busy.value = false
      void load()
    }
  }
}
function reviewMissing() {
  if (!lostOperation.value || busy.value || !window.confirm('已在原终端核对，确认允许新的人工操作？')) return
  lostOperation.value = null
  error.value = ''
  void load()
}
function close() {
  if (!busy.value) emit('close')
}
function keyboard(event: KeyboardEvent) {
  if (!props.modal) return
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    close()
  } else if (event.key === 'Tab') {
    const focusable = Array.from(
      dialog.value?.querySelectorAll<HTMLElement>(
        'button:not(:disabled),input:not(:disabled),[tabindex="0"]',
      ) ?? [],
    ).filter((el) => el.getClientRects().length)
    if (!focusable.length) {
      event.preventDefault()
      return
    }
    if (
      event.shiftKey &&
      (document.activeElement === focusable[0] || document.activeElement === dialog.value)
    ) {
      event.preventDefault()
      focusable.at(-1)?.focus()
    } else if (!event.shiftKey && document.activeElement === focusable.at(-1)) {
      event.preventDefault()
      focusable[0].focus()
    }
  }
}
watch(
  () => props.revision,
  () => void load(),
)
onMounted(async () => {
  if (props.modal) {
    await nextTick()
    dialog.value?.focus({ preventScroll: true })
  }
  void load()
  timer = window.setInterval(() => {
    if (!busy.value) void load()
  }, 3000)
})
onBeforeUnmount(() => {
  scope.abort()
  clearInterval(timer)
})
</script>
<template>
  <div
    :class="modal ? 'modal-scrim central-interaction-scrim' : 'central-inline-interaction'"
    @click.self="modal && close()"
  >
    <section
      ref="dialog"
      :class="modal ? 'dialog central-interaction-dialog' : 'central-interaction-inline'"
      :role="modal ? 'dialog' : 'group'"
      :aria-modal="modal ? true : undefined"
      aria-label="待处理交互"
      :tabindex="modal ? -1 : undefined"
      @keydown="keyboard"
    >
      <header v-if="modal" class="dialog-header">
        <div>
          <h2>待处理交互</h2>
          <p class="muted small">{{ targetLabel }} · {{ title }}</p>
        </div>
        <button class="dialog-close icon-btn" aria-label="关闭待处理交互" :disabled="busy" @click="close">
          ×
        </button>
      </header>
      <div :class="modal ? 'dialog-body' : 'central-interaction-content'">
        <p v-if="readError" class="error" role="alert">{{ readError }}</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="loading" class="muted small">正在读取实际交互请求…</p>
        <template v-if="view">
          <template v-if="!view.attached">
            <p class="muted small">尚未接入该会话。接入/恢复只建立共享会话，不会自动开始任务或响应请求。</p>
            <button class="outline" :disabled="busy || blocked" @click="perform('resume')">
              接入/恢复会话
            </button>
          </template>
          <p v-else-if="view.pendingUncertain" class="muted small">
            后台正在重新同步，请等待或在原终端处理。
          </p>
          <template v-else>
            <PendingCard
              v-for="(item, index) in pending"
              :key="item.key"
              :request="item"
              :index="index"
              :total="pending.length"
              :disabled="!canAnswer"
              @answer="perform('interaction', item.key, $event)"
            />
            <p v-if="!pending.length" class="muted small">
              {{ view.needsAttention ? '后台尚未提供实际请求，请稍候或在原终端处理。' : '没有待处理请求。' }}
            </p>
          </template>
        </template>
        <div v-for="op in unresolved" :key="op.operationId" class="central-interaction-record">
          <span>{{
            op.state === 'awaiting_confirmation'
              ? '已提交，等待 Codex 确认'
              : op.state === 'unknown'
                ? '操作结果未知，请在原终端核对'
                : '操作提交中'
          }}</span>
          <button v-if="op.state === 'unknown'" class="outline" :disabled="busy" @click="review(op)">
            已核对
          </button>
        </div>
        <div v-if="lostOperation" class="central-interaction-record">
          <span>连接异常，操作送达情况未知。请在原终端核对。</span>
          <button class="outline" :disabled="busy" @click="reviewMissing">已核对</button>
        </div>
      </div>
      <footer v-if="modal" class="dialog-footer">
        <small class="muted">仅手动操作才会提交响应</small>
        <button class="outline" :disabled="busy" @click="close">关闭</button>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.central-interaction-dialog .dialog-header,
.central-interaction-dialog .dialog-footer {
  flex: none;
}
.central-interaction-dialog .dialog-body,
.central-interaction-content {
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.central-interaction-record {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin-top: 8px;
  font-size: 12px;
}
.central-inline-interaction {
  min-width: 0;
  max-height: min(42vh, 320px);
  overflow: auto;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.central-interaction-dialog .dialog-body {
  overflow-wrap: anywhere;
}
@media (max-width: 760px) {
  .central-interaction-scrim {
    padding: 6px;
  }
  .central-interaction-dialog .dialog-header,
  .central-interaction-dialog .dialog-body,
  .central-interaction-dialog .dialog-footer {
    padding: 8px 10px;
  }
}
</style>
