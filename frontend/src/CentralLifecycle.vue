<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ApiError, opaqueId, request } from './api'
import { copyText } from './markdown'
import { terminalResumeCommand } from './terminalResume'
import type { components } from './generated-central-api'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Operation = Schema<'OperationView'>
type Target = { id: string; label: string; epoch: string }
type ManagedRow = { target: string; epoch: string; thread: Schema<'ThreadSummary'> }
type Action = 'create' | 'rename' | 'archive' | 'unarchive' | 'delete'
const props = defineProps<{
  targets: Target[]
  initialTarget: string
  row: ManagedRow | null
  archived: boolean
  pinned?: boolean
  hidden?: boolean
  preferenceBusy?: boolean
}>()
const emit = defineEmits<{
  close: []
  completed: [operation: Operation]
  fail: [error: unknown]
  pin: []
  hide: []
  copied: []
}>()
const targetId = ref(props.row?.target ?? props.initialTarget ?? '')
if (!targetId.value && props.targets.length === 1) targetId.value = props.targets[0].id
const target = computed(() => props.targets.find((item) => item.id === targetId.value))
const name = ref(props.row?.thread.title ?? '')
const action = ref<Action | null>(props.row ? null : 'create')
const directory = ref(''),
  paths = ref<string[]>([]),
  cursor = ref<string | null>(null)
const records = ref<Operation[]>([])
const loading = ref(false),
  busy = ref(false),
  loaded = ref(false),
  error = ref('')
const lost = ref<string | null>(null)
const verifiedScope = ref('')
const selectedScope = computed(() =>
  target.value ? JSON.stringify([target.value.id, target.value.epoch]) : '',
)
const dialog = ref<HTMLElement | null>(null)
let ctl: AbortController | undefined
const originalEpoch = props.row?.epoch
const stale = computed(() => !target.value || (!!originalEpoch && target.value.epoch !== originalEpoch))
const blocked = computed(
  () =>
    !!lost.value ||
    records.value.some(
      (op) =>
        op.state === 'submitting' ||
        op.state === 'awaiting_confirmation' ||
        (op.state === 'unknown' && !op.reviewed),
    ),
)
const unsafeRemove = computed(() => {
  const thread = props.row?.thread
  return !thread || thread.status === 'active' || thread.needsAttention || thread.pendingUncertain
})
const ready = computed(
  () =>
    loaded.value &&
    verifiedScope.value === selectedScope.value &&
    !loading.value &&
    !busy.value &&
    !blocked.value &&
    !stale.value,
)
const labels: Record<Action, string> = {
  create: '新建会话',
  rename: '重命名',
  archive: '归档',
  unarchive: '恢复归档',
  delete: '永久删除',
}
const base = computed(() => '/api/v2/targets/' + encodeURIComponent(targetId.value))
const recordPath = computed(
  () =>
    base.value +
    '/operations' +
    (props.row ? '?' + new URLSearchParams({ threadId: props.row.thread.id }) : ''),
)
function failure(e: unknown) {
  if (e instanceof ApiError && e.status === 401) emit('fail', e)
  error.value = e instanceof Error ? e.message : '操作失败，请稍后核对。'
}
const copying = ref(false)
let copyRequest: AbortController | undefined
async function copyResume() {
  const row = props.row
  if (!row || copying.value || busy.value || stale.value) return
  const scope = (copyRequest = new AbortController()),
    identity = selectedScope.value
  copying.value = true
  try {
    const status = await request<Schema<'ConnectionStatus'>>(
      base.value + '/status',
      undefined,
      'GET',
      scope.signal,
    )
    if (scope.signal.aborted) return
    if (
      selectedScope.value !== identity ||
      stale.value ||
      status.targetId !== row.target ||
      status.binding?.targetId !== row.target ||
      !status.binding.socketPath
    )
      throw new Error('运行环境已变化或 Socket 路径不可用，请重新打开。')
    const command = terminalResumeCommand(row.thread.id, status.binding.socketPath)
    const ok = await copyText(command)
    if (scope.signal.aborted || selectedScope.value !== identity || stale.value) return
    if (ok) {
      emit('copied')
      emit('close')
    } else window.prompt('请在该运行环境的终端使用此命令，手动复制：', command)
  } catch (e) {
    if (!scope.signal.aborted) failure(e)
  } finally {
    copying.value = false
    if (copyRequest === scope) copyRequest = undefined
  }
}
async function readDirectories(signal: AbortSignal, next?: string) {
  const epoch = target.value?.epoch,
    id = targetId.value
  const result = await request<Schema<'DirectoryCandidates'>>(
    base.value + '/directories' + (next ? '?' + new URLSearchParams({ cursor: next }) : ''),
    undefined,
    'GET',
    signal,
  )
  if (signal.aborted) return
  if (result.targetId !== id || result.epoch !== epoch || target.value?.epoch !== epoch)
    throw new Error('运行环境连接已变化，请重新打开。')
  if (next && result.nextCursor === next) throw new Error('目录分页未推进。')
  paths.value = [...new Set([...paths.value, ...result.paths])].sort((a, b) => a.localeCompare(b))
  cursor.value = result.nextCursor
}
async function load(reset = false) {
  ctl?.abort()
  const scope = (ctl = new AbortController())
  loaded.value = false
  verifiedScope.value = ''
  const requestedScope = selectedScope.value
  loading.value = false
  error.value = ''
  if (reset) {
    paths.value = []
    cursor.value = null
    directory.value = ''
    records.value = []
    lost.value = null
  }
  if (stale.value) return
  loading.value = true
  try {
    const list = await request<Schema<'OperationList'>>(recordPath.value, undefined, 'GET', scope.signal)
    if (scope.signal.aborted) return
    records.value = list.items
    if (
      lost.value &&
      records.value.some((r) => r.operationId.replaceAll('-', '') === lost.value?.replaceAll('-', ''))
    )
      lost.value = null
    if (!props.row && (reset || !paths.value.length)) await readDirectories(scope.signal)
    if (!scope.signal.aborted && requestedScope === selectedScope.value) {
      verifiedScope.value = requestedScope
      loaded.value = true
    }
  } catch (e) {
    if (!scope.signal.aborted) failure(e)
  } finally {
    if (!scope.signal.aborted) loading.value = false
  }
}
async function more() {
  if (!cursor.value || loading.value || !ctl || stale.value) return
  const scope = ctl
  loading.value = true
  try {
    await readDirectories(scope.signal, cursor.value)
  } catch (e) {
    if (!scope.signal.aborted) failure(e)
  } finally {
    if (!scope.signal.aborted) loading.value = false
  }
}
async function perform() {
  const op = action.value,
    selected = target.value
  if (!ready.value || !op || !selected) return
  if (op === 'create' && !paths.value.includes(directory.value)) return
  if (op === 'rename' && !name.value.trim()) return
  if ((op === 'archive' || op === 'delete') && unsafeRemove.value) return
  const id = opaqueId(),
    row = props.row
  busy.value = true
  error.value = ''
  let endpoint = base.value + '/threads'
  const fields: Record<string, unknown> = { operationId: id, connectionEpoch: selected.epoch }
  if (op === 'create') fields.cwd = directory.value
  else if (row) {
    endpoint += '/' + encodeURIComponent(row.thread.id)
    if (op !== 'delete') endpoint += '/' + op
    if (op === 'rename') Object.assign(fields, { name: name.value.trim(), archived: props.archived })
    if (op === 'delete') Object.assign(fields, { confirmId: row.thread.id, archived: props.archived })
  } else return
  try {
    const result = await request<Operation>(endpoint, fields, op === 'delete' ? 'DELETE' : 'POST')
    if (
      result.operationId.replaceAll('-', '') !== id.replaceAll('-', '') ||
      result.action !== op ||
      result.targetId !== selected.id ||
      (row && result.threadId !== row.thread.id) ||
      (result.state === 'confirmed' && !result.threadId)
    )
      throw new Error('操作结果范围不匹配，请在原终端核对。')
    records.value = [result, ...records.value.filter((r) => r.operationId !== result.operationId)]
    if (result.state === 'confirmed') {
      if (selected.epoch !== target.value?.epoch || selected.id !== target.value?.id) {
        loaded.value = false
        error.value = '操作已确认，但连接已变化，请关闭窗口后刷新会话列表。'
        return
      }
      emit('completed', result)
      return
    }
    error.value =
      result.state === 'rejected'
        ? '操作未执行。请核对会话状态、工作目录和连接后重试。'
        : '操作结果待核对，请勿重复提交。'
  } catch (e) {
    if (!(e instanceof ApiError) || e.status === 0 || e.status >= 500) lost.value = id
    failure(e)
  } finally {
    busy.value = false
  }
}
async function review(op: Operation) {
  if (busy.value || !window.confirm('确认已在原终端核对本次操作结果？')) return
  busy.value = true
  try {
    const result = await request<Operation>(
      base.value + '/operations/' + encodeURIComponent(op.operationId) + '/review',
      {},
    )
    records.value = records.value.map((r) => (r.operationId === result.operationId ? result : r))
    error.value = ''
  } catch (e) {
    failure(e)
  } finally {
    busy.value = false
  }
}
function reviewLost() {
  if (lost.value && window.confirm('已在原终端核对，确认允许新的人工操作？')) lost.value = null
}
function keyboard(e: KeyboardEvent) {
  if (e.key === 'Escape' && !busy.value) {
    e.preventDefault()
    emit('close')
  }
  if (e.key !== 'Tab' || !dialog.value) return
  const focusable = [
    ...dialog.value.querySelectorAll<HTMLElement>(
      'button:not(:disabled), input:not(:disabled), select:not(:disabled)',
    ),
  ].filter((el) => el.getClientRects().length)
  if (!focusable.length) {
    e.preventDefault()
    dialog.value.focus()
  } else if (
    e.shiftKey &&
    (document.activeElement === focusable[0] || document.activeElement === dialog.value)
  ) {
    e.preventDefault()
    focusable.at(-1)?.focus()
  } else if (!e.shiftKey && document.activeElement === focusable.at(-1)) {
    e.preventDefault()
    focusable[0].focus()
  }
}
watch(
  () => [targetId.value, target.value?.epoch],
  (now, old) => {
    if (busy.value) {
      loaded.value = false
      return
    }
    if (old?.[0] !== now[0] || old?.[1] !== now[1]) void load(true)
  },
)
onMounted(async () => {
  void load(true)
  await nextTick()
  dialog.value?.focus()
})
onBeforeUnmount(() => {
  ctl?.abort()
  copyRequest?.abort()
})
</script>

<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section
      ref="dialog"
      class="dialog central-lifecycle"
      role="dialog"
      aria-modal="true"
      :aria-label="row ? '会话管理' : '新建会话'"
      tabindex="-1"
      @keydown="keyboard"
    >
      <header class="dialog-header">
        <h2>{{ row ? '会话管理' : '新建会话' }}</h2>
        <button
          class="dialog-close icon-btn"
          aria-label="关闭会话管理"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body">
        <template v-if="!row">
          <label
            >运行环境
            <select v-model="targetId" :disabled="busy || !!lost">
              <option value="">选择运行环境</option>
              <option v-for="item in targets" :key="item.id" :value="item.id">{{ item.label }}</option>
            </select>
          </label>
          <label
            >工作目录
            <select v-model="directory" :disabled="busy || loading || !paths.length || stale">
              <option value="">选择已授权工作目录</option>
              <option v-for="path in paths" :key="path" :value="path">{{ path }}</option>
            </select>
          </label>
          <div class="lifecycle-actions">
            <button v-if="cursor" class="outline" :disabled="busy || loading" @click="more">
              加载更多目录
            </button>
            <button class="outline" :disabled="busy || loading || stale || !!lost" @click="load(true)">
              刷新目录
            </button>
          </div>
          <p class="small muted">
            {{
              target && !paths.length && !loading
                ? '暂无可用目录，需要在该环境的 Codex 账号中已有工作目录记录。'
                : '使用所选环境的原生默认配置创建空白会话，不会自动发送消息。'
            }}
          </p>
        </template>
        <template v-else>
          <strong>{{ row.thread.title }}</strong>
          <p class="small muted">{{ target?.label }} · {{ row.thread.cwd }}</p>
          <div class="lifecycle-actions">
            <button
              class="outline"
              v-if="!archived"
              aria-label="复制终端恢复命令"
              title="复制对应运行环境的 Socket 和会话 ID，在该环境终端手动执行"
              :disabled="copying || busy || stale"
              @click="copyResume"
            >
              {{ copying ? '正在复制…' : '复制恢复命令' }}
            </button>
            <button class="outline" :disabled="busy || preferenceBusy || stale" @click="emit('pin')">
              {{ pinned ? '取消置顶' : '置顶' }}
            </button>
            <button class="outline" :disabled="busy || preferenceBusy || stale" @click="emit('hide')">
              {{ hidden ? '恢复显示' : '隐藏会话' }}
            </button>
            <button class="outline" :disabled="!ready" @click="action = 'rename'">重命名</button>
            <button
              v-if="!archived"
              class="outline"
              :disabled="!ready || unsafeRemove"
              @click="action = 'archive'"
            >
              归档
            </button>
            <button v-else class="outline" :disabled="!ready" @click="action = 'unarchive'">恢复归档</button>
            <button class="outline danger-text" :disabled="!ready || unsafeRemove" @click="action = 'delete'">
              永久删除
            </button>
          </div>
          <label v-if="action === 'rename'"
            >新名称<input v-model="name" maxlength="120" :disabled="busy"
          /></label>
          <p v-if="action === 'delete'" class="danger-text">确认永久删除此会话？删除后无法恢复。</p>
          <p v-else-if="action === 'archive'">确认归档此会话？可从已归档列表恢复。</p>
          <p v-else-if="action === 'unarchive'">确认恢复此已归档会话？不会自动启动任务。</p>
        </template>
        <p v-if="stale && targetId" class="error" role="alert">运行环境已断开或连接已变化，请重新打开。</p>
        <p v-if="loading" class="muted small" role="status">正在核对环境与操作记录…</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <div v-if="lost || blocked || records.length || (error && !loaded)" class="lifecycle-records">
          <button class="outline" :disabled="busy || loading || stale" @click="load()">刷新操作记录</button>
          <p v-if="lost" class="small" role="status">
            未取得操作 {{ lost }} 的确认，请核对原终端。
            <button class="outline" :disabled="busy" @click="reviewLost">已核对</button>
          </p>
          <div v-for="op in records.slice(0, 10)" :key="op.operationId" class="small lifecycle-record">
            {{ labels[op.action as Action] ?? op.action }} ·
            {{
              {
                submitting: '提交中',
                awaiting_confirmation: '等待确认',
                confirmed: '已确认',
                rejected: '已拒绝',
                unknown: '结果未知',
              }[op.state]
            }}
            <button
              v-if="op.state === 'unknown' && !op.reviewed"
              class="outline"
              :disabled="busy"
              @click="review(op)"
            >
              已核对
            </button>
            <span v-else-if="op.reviewed" class="muted"> · 已人工核对</span>
          </div>
        </div>
      </div>
      <footer class="dialog-footer">
        <button class="outline" :disabled="busy" @click="emit('close')">关闭</button>
        <button
          v-if="action"
          class="primary"
          :disabled="
            !ready ||
            (action === 'create' && !directory) ||
            (action === 'rename' && !name.trim()) ||
            ((action === 'archive' || action === 'delete') && unsafeRemove)
          "
          @click="perform"
        >
          {{ busy ? '提交中…' : action === 'create' ? '创建会话' : '确认' + labels[action] }}
        </button>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.central-lifecycle {
  width: min(100%, 32rem);
}
.central-lifecycle .dialog-body {
  display: grid;
  gap: 10px;
  overflow-wrap: anywhere;
}
.central-lifecycle label {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.central-lifecycle input,
.central-lifecycle select {
  max-width: 100%;
  width: 100%;
  font-size: 16px;
}
.lifecycle-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.lifecycle-records {
  display: grid;
  gap: 6px;
  border-top: 1px solid var(--border);
  padding-top: 8px;
}
.lifecycle-record {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
</style>
