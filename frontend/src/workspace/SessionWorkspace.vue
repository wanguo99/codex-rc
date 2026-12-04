<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { WorkspaceReader, PendingIndexSnapshot, WorkspaceEvent } from '../adapters/ports'
import type { CatalogPage, EnvironmentCatalogResult, EnvironmentSummary } from '../domain/environment'
import {
  identityKey,
  scopeKey,
  sessionKey,
  type IdentityContext,
  type EnvironmentVersions,
  type SessionRef,
} from '../domain/scope'
import type { HistoryPage } from '../domain/session'
import ChatItem from '../ChatItem.vue'
import { ApiError } from '../api'
import { filterAndSortRows, sections, type Filter } from '../domain/catalog'
import { SORT_OPTIONS, type SortMode } from '../sessionSorting'
import GroupHeader from '../GroupHeader.vue'

const props = defineProps<{ adapter: WorkspaceReader; identity: IdentityContext }>()
const emit = defineEmits<{ expired: []; logout: [] }>()
const environments = ref<EnvironmentSummary[]>([])
const catalog = ref<EnvironmentCatalogResult[]>([])
const pending = ref<PendingIndexSnapshot[]>([])
const versions = ref<EnvironmentVersions | null>(null)
const selected = ref<SessionRef | null>(null)
const transcript = ref<HistoryPage | null>(null)
const search = ref('')
const query = ref('')
const filter = ref<Filter>('all')
const targetFilter = ref('')
const view = ref<'flat' | 'directory'>('flat')
const sort = ref<SortMode>('recent')
const collapsed = ref(new Set<string>())
const list = ref<HTMLElement | null>(null)
const pageCounts = new Map<string, number>()
const inputTimes = new Map<string, number>()
const emptyPreference = { pins: [], manualOrder: [], seen: {} }
const archived = computed(() => filter.value === 'archived')
const catalogQuery = computed(() => ({ search: query.value, archived: archived.value }))
const loading = ref(true)
const refreshing = ref(false)
const environmentLoaded = ref(false)
const error = ref('')
const transcriptError = ref('')
const chat = ref<HTMLElement | null>(null)
let active = true
let refreshScope: AbortController | undefined
let chatScope: AbortController | undefined
let refreshTimer: number | undefined
let interval: number | undefined
let unsubscribe: (() => void) | undefined
let refreshAgain = false
const refs = computed(() =>
  catalog.value.flatMap((result) =>
    result.kind === 'ready'
      ? result.page.rows.map((thread) => ({
          target: result.page.target,
          epoch: result.page.epoch,
          threadId: thread.id,
          thread,
          label: label(result.page.target),
          loaded: result.page.loadedIds.includes(thread.id)
            ? true
            : result.page.loadedComplete
              ? false
              : null,
        }))
      : [],
  ),
)
function inputTime(row: (typeof refs.value)[number]) {
  return (
    row.thread.lastInputAt ??
    inputTimes.get(sessionKey(row.target, row.epoch, row.threadId)) ??
    row.thread.recencyAt ??
    0
  )
}
const visibleRows = computed(() =>
  filterAndSortRows(
    refs.value,
    filter.value,
    targetFilter.value,
    () => emptyPreference,
    inputTime,
    sort.value,
  ),
)
const groups = computed(() => sections(visibleRows.value, view.value, sort.value, inputTime))
const pageable = computed(() =>
  catalog.value.flatMap((r) =>
    r.kind === 'ready' && r.page.nextCursor && (!targetFilter.value || targetFilter.value === r.page.target)
      ? [r.page]
      : [],
  ),
)
function submitSearch() {
  query.value = search.value.trim()
  schedule()
}
function loadMore(page: CatalogPage) {
  if (refreshScope || !page.nextCursor) return
  const key = scopeKey(page)
  pageCounts.set(key, (pageCounts.get(key) ?? 1) + 1)
  void refresh()
}
watch(
  [query, archived],
  () => {
    pageCounts.clear()
    catalog.value = []
    schedule()
  },
  { flush: 'sync' },
)
watch(
  archived,
  () => {
    chatScope?.abort()
    selected.value = null
    transcript.value = null
  },
  { flush: 'sync' },
)
watch([view, sort, filter, targetFilter], () => list.value?.scrollTo(0, 0))
watch(view, (mode) => {
  sort.value = mode === 'directory' ? 'directory' : 'recent'
})
const current = computed(() =>
  refs.value.find(
    (row) =>
      selected.value &&
      sessionKey(row.target, row.epoch, row.threadId) ===
        sessionKey(selected.value.target, selected.value.epoch, selected.value.threadId),
  ),
)
const visiblePending = computed(() =>
  pending.value.flatMap((index) =>
    index.items.map((item) => ({
      ...item,
      target: index.target,
      epoch: index.epoch,
      complete: index.complete,
    })),
  ),
)
function label(target: string) {
  return environments.value.find((env) => env.target === target)?.label ?? target
}
function expire() {
  if (!active) return
  active = false
  refreshScope?.abort()
  chatScope?.abort()
  unsubscribe?.()
  emit('expired')
}
async function verified(signal: AbortSignal) {
  const auth = await props.adapter.identity(signal)
  if (!active || signal.aborted) return false
  if (
    !auth.identity ||
    auth.mustChangePassword ||
    identityKey(auth.identity) !== identityKey(props.identity)
  ) {
    expire()
    return false
  }
  return true
}
function report(e: unknown) {
  if (e instanceof ApiError && [401, 403].includes(e.status)) expire()
  else error.value = (e as Error).message
}
async function open(ref: SessionRef, keep = false) {
  chatScope?.abort()
  const ctl = (chatScope = new AbortController())
  selected.value = { target: ref.target, epoch: ref.epoch, threadId: ref.threadId }
  if (!keep) transcript.value = null
  transcriptError.value = ''
  try {
    const page = await props.adapter.readTranscript(ref, { archived: archived.value }, ctl.signal)
    if (!active || ctl.signal.aborted || !(await verified(ctl.signal))) return
    transcript.value = page
    if (!keep) {
      await nextTick()
      chat.value?.scrollTo(0, chat.value.scrollHeight)
    }
  } catch (e) {
    if (active && !ctl.signal.aborted) {
      if (e instanceof ApiError && [401, 403].includes(e.status)) expire()
      else transcriptError.value = (e as Error).message
    }
  }
}
async function refresh() {
  if (!active) return
  if (refreshScope) {
    refreshAgain = true
    return
  }
  const ctl = (refreshScope = new AbortController())
  refreshing.value = true
  const requested = catalogQuery.value
  const queryStillCurrent = () =>
    requested.search === catalogQuery.value.search && requested.archived === catalogQuery.value.archived
  try {
    if (!(await verified(ctl.signal))) return
    const env = await props.adapter.listEnvironments(ctl.signal)
    if (!active || ctl.signal.aborted) return
    const allowed = new Set(env.filter((e) => e.manageable && e.connection === 'online').map((e) => e.target))
    let catalogError = ''
    let data: EnvironmentCatalogResult[]
    try {
      data = await props.adapter.loadCatalog(
        requested,
        AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)]),
      )
    } catch (e) {
      if (ctl.signal.aborted) return
      if (e instanceof ApiError && [401, 403].includes(e.status)) throw e
      catalogError = (e as Error).message || '会话目录暂不可用'
      data = [...allowed].map((target) => ({ target, kind: 'unavailable' }))
    }
    if (!active || ctl.signal.aborted || !queryStillCurrent()) return
    let pages = data.filter((result) =>
      result.kind === 'ready' ? allowed.has(result.page.target) : allowed.has(result.target),
    )
    // Read only the depth explicitly requested for each environment.
    const pageFailures: string[] = []
    const completedDepths = new Map<string, number>()
    pages = await Promise.all(
      pages.map(async (result): Promise<EnvironmentCatalogResult> => {
        if (result.kind !== 'ready') return result
        let page = result.page
        const count = pageCounts.get(scopeKey(page)) ?? 1
        let depth = 1
        const seen = new Set<string>()
        const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)])
        try {
          for (let i = 1; i < count && page.nextCursor; i++) {
            const cursor = page.nextCursor
            if (seen.has(cursor)) throw new Error('会话分页未推进')
            seen.add(cursor)
            const next = await props.adapter.readCatalogPage(page, requested, cursor, signal)
            if (next.target !== page.target || next.epoch !== page.epoch || next.nextCursor === cursor)
              throw new Error('会话分页已变化')
            page = {
              ...page,
              rows: [...new Map([...next.rows, ...page.rows].map((row) => [row.id, row])).values()],
              nextCursor: next.nextCursor,
              loadedIds: [...new Set([...page.loadedIds, ...next.loadedIds])],
              loadedComplete: page.loadedComplete && next.loadedComplete,
            }
            depth++
          }
        } catch (e) {
          if (e instanceof ApiError && [401, 403].includes(e.status)) throw e
          pageFailures.push(label(page.target) + '：历史目录暂不可用')
        }
        completedDepths.set(scopeKey(page), depth)
        return { kind: 'ready', page }
      }),
    )
    if (!active || ctl.signal.aborted || !queryStillCurrent()) return
    const scopes = new Map(
      pages.flatMap((r) =>
        r.kind === 'ready' ? [[r.page.target, { target: r.page.target, epoch: r.page.epoch }] as const] : [],
      ),
    )
    for (const [target, version] of Object.entries(versions.value ?? {}))
      if (allowed.has(target)) scopes.set(target, { target, epoch: version.epoch })
    const indexes = await Promise.allSettled(
      [...scopes.values()].map((scope) => props.adapter.readPendingIndex(scope, ctl.signal)),
    )
    if (!active || ctl.signal.aborted || !queryStillCurrent() || !(await verified(ctl.signal))) return
    if (!active || ctl.signal.aborted || !queryStillCurrent()) return
    environments.value = env
    environmentLoaded.value = true
    catalog.value = pages.filter(
      (result) =>
        result.kind !== 'ready' ||
        !versions.value ||
        versions.value[result.page.target]?.epoch === result.page.epoch,
    )
    const live = new Set(catalog.value.flatMap((r) => (r.kind === 'ready' ? [scopeKey(r.page)] : [])))
    pageCounts.clear()
    for (const [key, depth] of completedDepths) if (live.has(key)) pageCounts.set(key, depth)
    for (const row of refs.value)
      inputTimes.set(sessionKey(row.target, row.epoch, row.threadId), inputTime(row))
    for (const key of inputTimes.keys()) {
      const [target, epoch] = JSON.parse(key) as [string, string, string]
      if (!live.has(scopeKey({ target, epoch }))) inputTimes.delete(key)
    }
    pending.value = [...scopes.values()].flatMap((scope, index) => {
      const version = versions.value?.[scope.target]
      if (versions.value && version?.epoch !== scope.epoch) return []
      const result = indexes[index]
      if (
        result.status === 'fulfilled' &&
        result.value.complete &&
        (!version || result.value.revision >= version.revision)
      )
        return [result.value]
      const previous = pending.value.find(
        (item) => item.target === scope.target && item.epoch === scope.epoch,
      )
      return previous ? [{ ...previous, complete: false }] : []
    })
    error.value = [
      catalogError,
      ...pageFailures,
      indexes.some((result) => result.status === 'rejected') ? '部分待办暂不可用' : '',
    ]
      .filter(Boolean)
      .join(' · ')
    const chosen = selected.value
    if (chosen) {
      if (!allowed.has(chosen.target) || scopes.get(chosen.target)?.epoch !== chosen.epoch) {
        chatScope?.abort()
        selected.value = null
        transcript.value = null
      } else if (current.value) void open(chosen, true)
    }
  } catch (e) {
    if (active && !ctl.signal.aborted) report(e)
  } finally {
    if (refreshScope === ctl) {
      refreshScope = undefined
      refreshing.value = false
      loading.value = false
      if (refreshAgain) {
        refreshAgain = false
        schedule()
      }
    }
  }
}
function schedule() {
  if (!active || refreshTimer !== undefined) return
  refreshTimer = window.setTimeout(() => {
    refreshTimer = undefined
    void refresh()
  }, 250)
}
function event(event: WorkspaceEvent) {
  if (event.kind === 'versions') {
    versions.value = event.versions
    const chosen = selected.value
    if (chosen && event.versions[chosen.target]?.epoch !== chosen.epoch) {
      chatScope?.abort()
      selected.value = null
      transcript.value = null
    }
    pending.value = pending.value.filter((index) => event.versions[index.target]?.epoch === index.epoch)
    catalog.value = catalog.value.filter(
      (r) => r.kind !== 'ready' || event.versions[r.page.target]?.epoch === r.page.epoch,
    )
  } else {
    versions.value = null
    pending.value = pending.value.map((index) => ({ ...index, complete: false }))
  }
  schedule()
}
onMounted(() => {
  unsubscribe = props.adapter.subscribe(props.identity, event)
  void refresh()
  interval = window.setInterval(schedule, 10000)
})
onBeforeUnmount(() => {
  active = false
  refreshScope?.abort()
  chatScope?.abort()
  unsubscribe?.()
  clearTimeout(refreshTimer)
  clearInterval(interval)
})
</script>
<template>
  <main class="unified-reader">
    <header>
      <strong>Codex RC</strong><button class="outline" @click="emit('logout')">退出登录</button>
    </header>
    <div class="reader-columns">
      <aside ref="list" class="reader-list">
        <form @submit.prevent="submitSearch">
          <input v-model="search" aria-label="搜索会话" placeholder="搜索会话" /><button class="outline">
            搜索
          </button>
        </form>
        <div class="reader-filters">
          <select v-model="filter" aria-label="会话状态">
            <option value="all">全部会话</option>
            <option value="attention">待交互</option>
            <option value="active">运行中</option>
            <option value="idle">空闲</option>
            <option value="unloaded">未加载</option>
            <option value="attached">已连接</option>
            <option value="error">异常</option>
            <option value="source-cli">CLI</option>
            <option value="source-other">其他来源</option>
            <option value="archived">已归档</option>
          </select>
          <select v-model="view" aria-label="会话分组">
            <option value="flat">不分组</option>
            <option value="directory">按目录</option>
          </select>
          <select v-model="sort" aria-label="排序方式">
            <option
              v-for="option in SORT_OPTIONS.filter((o) => o.id !== 'manual')"
              :key="option.id"
              :value="option.id"
            >
              {{ option.label }}
            </option>
          </select>
          <select v-if="adapter.environmentLabels" v-model="targetFilter" aria-label="运行环境">
            <option value="">全部环境</option>
            <option v-for="env in environments" :key="env.target" :value="env.target">{{ env.label }}</option>
          </select>
        </div>
        <p v-if="loading" role="status">正在加载会话…</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="environmentLoaded && !environments.length">尚未登记运行环境</p>
        <div v-for="env in environments" :key="env.target">
          <small v-if="adapter.environmentLabels">{{ env.label }} · {{ env.connection }}</small>
          <p v-if="env.connection !== 'online'">运行环境暂不可用</p>
          <p v-else-if="catalog.some((r) => r.kind === 'unavailable' && r.target === env.target)">
            会话暂不可用
          </p>
          <p
            v-else-if="
              catalog.some((r) => r.kind === 'ready' && r.page.target === env.target && !r.page.rows.length)
            "
          >
            没有匹配的会话
          </p>
        </div>
        <template v-for="group in groups" :key="group.id">
          <GroupHeader
            v-if="view === 'directory'"
            :label="(adapter.environmentLabels ? group.label + ' · ' : '') + (group.cwd || '未知目录')"
            :path="group.cwd"
            :count="group.rows.length"
            :pending="group.rows.filter((r) => r.thread.needsAttention).length"
            :collapsed="collapsed.has(group.id)"
            :selected="group.rows.some((r) => current === r)"
            :foldable="true"
            @toggle="collapsed.has(group.id) ? collapsed.delete(group.id) : collapsed.add(group.id)"
          />
          <template v-if="view === 'flat' || !collapsed.has(group.id)">
            <button
              v-for="row in group.rows"
              :key="sessionKey(row.target, row.epoch, row.threadId)"
              class="outline reader-row"
              :aria-pressed="current === row"
              @click="open(row)"
            >
              {{ row.thread.title }}<small v-if="adapter.environmentLabels">{{ label(row.target) }}</small>
            </button>
          </template>
        </template>
        <button
          v-for="page in pageable"
          :key="scopeKey(page)"
          class="outline reader-row"
          :disabled="refreshing"
          @click="loadMore(page)"
        >
          加载更多会话<span v-if="adapter.environmentLabels"> · {{ label(page.target) }}</span>
        </button>
      </aside>
      <section class="reader-chat" aria-label="对话">
        <h2 v-if="current">{{ current.thread.title }}</h2>
        <div ref="chat" class="reader-transcript">
          <p v-if="!selected" class="muted">选择会话查看最近消息</p>
          <p v-if="transcriptError" class="error" role="alert">{{ transcriptError }}</p>
          <template v-for="turn in transcript?.turns ?? []" :key="turn.id">
            <ChatItem v-for="item in turn.items" :key="item.id" :item="item" />
          </template>
        </div>
        <section v-if="visiblePending.length" aria-label="待处理交互" class="reader-attention">
          <strong>待处理交互</strong>
          <p v-for="item in visiblePending" :key="sessionKey(item.target, item.epoch, item.threadId)">
            {{ item.title }}<span v-if="adapter.environmentLabels"> · {{ label(item.target) }}</span> ·
            {{ item.pendingCount }} 条待处理<span v-if="!item.complete">（待核对）</span>
          </p>
        </section>
      </section>
    </div>
  </main>
</template>
<style scoped>
.unified-reader {
  height: 100dvh;
  display: flex;
  flex-direction: column;
  background: var(--surface);
}
header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px;
  border-bottom: 1px solid var(--border);
}
.reader-columns {
  min-height: 0;
  flex: 1;
  display: grid;
  grid-template-columns: minmax(220px, 30%) minmax(0, 1fr);
}
.reader-list {
  padding: 10px;
  overflow: auto;
  border-right: 1px solid var(--border);
}
.reader-list form {
  display: flex;
  gap: 6px;
  margin-bottom: 12px;
}
.reader-list form input {
  min-width: 0;
  width: 100%;
}
.reader-row {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  width: 100%;
  margin: 5px 0;
  text-align: left;
}
.reader-filters {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.reader-filters select {
  width: 100%;
  min-width: 0;
}
.reader-chat {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 12px;
}
.reader-transcript {
  flex: 1;
  min-height: 0;
  overflow: auto;
}
.reader-attention {
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
@media (max-width: 640px) {
  .reader-columns {
    grid-template-columns: minmax(100px, 40%) minmax(0, 1fr);
  }
  .reader-list,
  .reader-chat {
    padding: 6px;
  }
}
</style>
