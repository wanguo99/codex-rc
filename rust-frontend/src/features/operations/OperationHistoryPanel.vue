<script setup lang="ts">
import { backdropDismiss } from '../../shared/browser/backdropDismiss'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useDialogFocus } from '../../shared/accessibility/dialogFocus'
import { operationKey, previousWins } from '../../domain/operation'
import type {
  CommandRecord,
  OperationHistoryItem,
  OperationHistoryPage,
  OperationHistoryQuery,
  OperationState,
} from '../../domain/operation'

const props = defineProps<{
  targets: { target: string; label: string }[]
  initialTarget: string
  initialThread?: string
  loadPage: (
    target: string,
    query: OperationHistoryQuery,
    signal: AbortSignal,
  ) => Promise<OperationHistoryPage & { applyReceipts?(): void }>
  known: (target: string, threadId?: string) => OperationHistoryItem[]
  review: (item: OperationHistoryItem, signal: AbortSignal) => Promise<CommandRecord>
}>()
const emit = defineEmits<{ close: [] }>()
const { trap } = useDialogFocus()
const target = ref(props.initialTarget || (props.targets.length === 1 ? props.targets[0].target : ''))
const threadOnly = ref(!!props.initialThread)
const threadId = computed(() =>
  target.value === props.initialTarget && threadOnly.value ? props.initialThread : undefined,
)
const state = ref<OperationState | ''>('')
const enteredId = ref('')
const lookupId = ref('')
const cursor = ref<string | null>(null)
const visited = new Set<string>()
const rows = ref<OperationHistoryItem[]>([])
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const lifetime = new AbortController()
let read: AbortController | undefined
const labels: Record<OperationState, string> = {
  submitting: '提交中',
  awaiting_confirmation: '等待确认',
  confirmed: '已确认',
  rejected: '已拒绝',
  unknown: '结果未知',
}
const actions: Record<string, string> = {
  create: '新建会话',
  resume: '恢复会话',
  rename: '重命名',
  archive: '归档',
  unarchive: '恢复归档',
  delete: '永久删除',
  message: '发送消息',
  interrupt: '停止任务',
  interaction: '人工交互',
  settings: '模型设置',
  permissions: '权限模式',
  goal: '任务目标',
  plan_tool: '计划工具设置',
  plan_release: '应用计划工具到原会话',
  queue_add: '加入队列',
  queue_update: '编辑队列',
  queue_delete: '移除队列消息',
  queue_reorder: '调整队列顺序',
  queue_start: '启动队列',
}
const allowed = computed(() => props.targets.some((item) => item.target === target.value))
const key = (item: OperationHistoryItem) =>
  JSON.stringify([item.target, item.action === 'create' ? null : item.threadId, operationKey(item.id)])
const history = computed(() => {
  if (!allowed.value) return []
  const knownItems = new Map(props.known(target.value, threadId.value).map((item) => [key(item), item]))
  // Local receipts may refine a returned row, never expand the server's result set.
  const items = new Map<string, OperationHistoryItem>()
  for (const item of rows.value) {
    const known = knownItems.get(key(item))
    const preserve = known && item.action === known.action && previousWins(known, item)
    items.set(
      key(item),
      preserve
        ? { ...item, ...known, threadId: known.resourceId ?? item.threadId }
        : { ...known, ...item, id: known?.id ?? item.id },
    )
  }
  return [...items.values()].filter((item) => lookupId.value || !state.value || state.value === item.state)
})
async function refresh(more = false) {
  if (more && (!cursor.value || loading.value)) return
  read?.abort()
  if (!more) {
    rows.value = []
    cursor.value = null
    visited.clear()
  }
  loading.value = false
  error.value = ''
  if (!allowed.value) return
  const controller = (read = new AbortController())
  const signal = AbortSignal.any([controller.signal, lifetime.signal, AbortSignal.timeout(15000)])
  const requested: OperationHistoryQuery = lookupId.value
    ? { operationId: lookupId.value }
    : {
        threadId: threadId.value,
        state: state.value || undefined,
        cursor: more ? (cursor.value ?? undefined) : undefined,
      }
  const requestedTarget = target.value
  loading.value = true
  try {
    const page = await props.loadPage(requestedTarget, requested, signal)
    if (controller.signal.aborted || !allowed.value || requestedTarget !== target.value) return
    if (
      requested.cursor &&
      page.nextCursor &&
      (requested.cursor === page.nextCursor || visited.has(page.nextCursor))
    )
      throw new Error('操作记录分页未推进。')
    page.applyReceipts?.()
    if (requested.cursor) visited.add(requested.cursor)
    rows.value = more
      ? [...new Map([...rows.value, ...page.items].map((item) => [key(item), item])).values()]
      : page.items
    cursor.value = page.nextCursor
  } catch (e) {
    if (!controller.signal.aborted && !lifetime.signal.aborted) error.value = (e as Error).message
  } finally {
    if (read === controller) loading.value = false
  }
}
async function reconcile(item: OperationHistoryItem) {
  if (
    busy.value ||
    !allowed.value ||
    item.target !== target.value ||
    item.state !== 'unknown' ||
    item.reviewed
  )
    return
  if (!window.confirm('确认已在原终端核对该操作的实际结果？核对不会再次提交操作。')) return
  busy.value = true
  error.value = ''
  try {
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    const result = await props.review(item, signal)
    if (lifetime.signal.aborted || !allowed.value || item.target !== target.value) return
    rows.value = rows.value.map((entry) => (key(entry) === key(item) ? { ...entry, ...result } : entry))
  } catch (e) {
    if (!lifetime.signal.aborted) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
watch(
  () => props.targets,
  (targets) => {
    if (!targets.some((item) => item.target === target.value))
      target.value = targets.length === 1 ? targets[0].target : ''
  },
)
function clearLookup() {
  enteredId.value = ''
  lookupId.value = ''
}
watch(target, clearLookup)
watch([target, threadId, state, allowed, lookupId], () => void refresh(), { immediate: true })
onBeforeUnmount(() => {
  lifetime.abort()
  read?.abort()
})

const backdropEvents = backdropDismiss(() => !busy.value && emit('close'))
</script>

<template>
  <div class="modal-scrim" v-on="backdropEvents">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      :aria-label="initialThread ? '会话操作记录' : '操作记录'"
      @keydown="trap"
      @keydown.esc.stop="!busy && emit('close')"
    >
      <header class="dialog-header">
        <h2>操作记录</h2>
        <button
          class="dialog-close icon-btn"
          aria-label="关闭操作记录"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body">
        <div class="history-controls">
          <select v-model="target" aria-label="操作记录连接" :disabled="busy">
            <option value="">选择连接</option>
            <option v-for="item in targets" :key="item.target" :value="item.target">{{ item.label }}</option>
          </select>
          <select v-model="state" aria-label="操作状态" :disabled="busy">
            <option value="">全部状态</option>
            <option v-for="(label, id) in labels" :key="id" :value="id">{{ label }}</option>
          </select>
          <label v-if="initialThread && target === initialTarget"
            ><input v-model="threadOnly" type="checkbox" :disabled="busy" />仅当前会话</label
          >
          <button class="outline" :disabled="!allowed || loading || busy" @click="refresh()">
            刷新操作记录
          </button>
        </div>
        <form v-if="allowed" class="history-controls" @submit.prevent="lookupId = enteredId.trim()">
          <input
            v-model="enteredId"
            aria-label="操作 ID"
            placeholder="操作 ID"
            maxlength="36"
            pattern="([a-fA-F0-9]{32}|[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12})"
            :disabled="busy"
          />
          <button class="outline" :disabled="busy || !enteredId.trim()" type="submit">按 ID 查询</button>
          <button v-if="lookupId" class="outline" type="button" :disabled="busy" @click="clearLookup">
            返回列表
          </button>
        </form>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="allowed && !loading && !history.length" class="muted">暂无操作记录。</p>
        <p v-if="history.some((item) => item.state === 'unknown' && !item.reviewed)" class="muted small">
          结果未知的操作会阻止同一会话的后续操作。确认原终端中的实际结果后，点击「已在原终端核对」。核对本身不会重新执行操作。
        </p>
        <article v-for="item in history" :key="key(item)" class="operation-history-item">
          <code>{{ item.id }}</code>
          <span>{{ labels[item.state] }}{{ item.reviewed ? ' · 已人工核对' : '' }}</span>
          <small v-if="item.action" class="muted">{{ actions[item.action] ?? item.action }}</small>
          <small v-if="!threadId && item.threadId" class="muted">{{ item.threadId }}</small>
          <button
            v-if="item.state === 'unknown' && !item.reviewed"
            class="outline"
            :disabled="busy"
            @click="reconcile(item)"
          >
            已在原终端核对
          </button>
        </article>
        <button v-if="cursor" class="outline" :disabled="loading || busy" @click="refresh(true)">
          加载更多操作
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.history-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.operation-history-item {
  display: grid;
  gap: 6px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}
</style>
