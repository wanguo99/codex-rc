<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ApiError, request } from './api'
import ChatItem from './ChatItem.vue'
import TurnActivity from './TurnActivity.vue'
import type { Item } from './types'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Row = { target: string; label: string; thread: Schema<'ThreadSummary'>; loaded: boolean | null }
const props = defineProps<{ deviceId: string }>()
const emit = defineEmits<{ fail: [error: unknown] }>()
const groups = ref<Schema<'CatalogGroup'>[]>([]),
  selectedTarget = ref(''),
  search = ref(''),
  query = ref('')
const filter = ref<'all' | 'attention' | 'archived'>('all')
const archived = computed(() => filter.value === 'archived')
const loading = ref(false),
  catalogError = ref(''),
  messageError = ref('')
const selected = ref<Row | null>(null),
  history = ref<Schema<'TargetTranscript'> | null>(null)
const historyBusy = ref(false),
  moreFor = ref(''),
  pane = ref<HTMLElement | null>(null)
const limits = ref<Schema<'LimitsResponse'> | null>(null)
const modelCatalog = ref<Schema<'ModelsResponse'> | null>(null),
  modelsOpen = ref(false)
const visible = computed(() =>
  groups.value.filter((g) => !selectedTarget.value || g.targetId === selectedTarget.value),
)
const rows = computed(() =>
  visible.value
    .flatMap((g) =>
      (g.page?.threads ?? []).map((thread) => ({
        target: g.targetId,
        label: g.label,
        thread,
        loaded: g.page!.loadedIds.includes(thread.id) ? true : g.page!.loadedComplete ? false : null,
      })),
    )
    .filter((r) => filter.value !== 'attention' || r.thread.needsAttention)
    .sort(
      (a, b) =>
        Number(b.thread.needsAttention) - Number(a.thread.needsAttention) ||
        (b.thread.lastInputAt ?? b.thread.updatedAt) - (a.thread.lastInputAt ?? a.thread.updatedAt) ||
        a.target.localeCompare(b.target) ||
        a.thread.id.localeCompare(b.thread.id),
    ),
)
const threadBase = computed(() =>
  selected.value
    ? path(selected.value.target) + '/threads/' + encodeURIComponent(selected.value.thread.id)
    : '',
)
let expandedCatalog = false
let hasOlder = false
let lastTranscriptRead = 0,
  lastQuotaRead = 0
let catalogRequest: AbortController | undefined, chatRequest: AbortController | undefined
let socket: WebSocket | undefined,
  timer: number | undefined,
  retry: number | undefined,
  active = true
function report(e: unknown, chat = false) {
  if (e instanceof ApiError && e.status === 401) emit('fail', e)
  const field = chat ? messageError : catalogError
  field.value = e instanceof Error ? e.message : '读取失败。'
}
function closeChat() {
  chatRequest?.abort()
  chatRequest = undefined
  selected.value = null
  history.value = null
  limits.value = null
  modelCatalog.value = null
  modelsOpen.value = false
  historyBusy.value = false
  hasOlder = false
  messageError.value = ''
}
async function refresh() {
  catalogRequest?.abort()
  const ctl = (catalogRequest = new AbortController())
  loading.value = true
  moreFor.value = ''
  try {
    const data = await request<Schema<'CatalogView'>>(
      '/api/v2/threads?' + new URLSearchParams({ search: query.value, archived: String(archived.value) }),
      undefined,
      'GET',
      ctl.signal,
    )
    if (ctl.signal.aborted) return
    groups.value = data.items
    catalogError.value = ''
    const current = selected.value
    if (current) {
      const peer = data.items.find((g) => g.targetId === current.target)
      if (!peer?.page || (history.value && peer.page.epoch !== history.value.epoch)) closeChat()
    }
  } catch (e) {
    if (!ctl.signal.aborted) {
      groups.value = []
      closeChat()
      report(e)
    }
  } finally {
    if (!ctl.signal.aborted) loading.value = false
  }
}
function find() {
  expandedCatalog = false
  query.value = search.value.trim()
  closeChat()
  void refresh()
}
watch(selectedTarget, closeChat)
watch(filter, find)
function path(target: string) {
  return '/api/v2/targets/' + encodeURIComponent(target)
}
async function more(g: Schema<'CatalogGroup'>) {
  if (!g.page?.nextCursor || moreFor.value || loading.value || !catalogRequest) return
  const ctl = catalogRequest
  moreFor.value = g.targetId
  try {
    const url =
      path(g.targetId) +
      '/threads?' +
      new URLSearchParams({
        search: query.value,
        archived: String(archived.value),
        cursor: g.page.nextCursor,
      })
    const page = await request<Schema<'TargetPage'>>(url, undefined, 'GET', ctl.signal)
    if (ctl.signal.aborted || page.epoch !== g.page.epoch) return
    expandedCatalog = true
    const threads = new Map([...g.page.threads, ...page.threads].map((t) => [t.id, t]))
    g.page = {
      ...page,
      threads: [...threads.values()],
      loadedIds: [...new Set([...g.page.loadedIds, ...page.loadedIds])],
      loadedComplete: g.page.loadedComplete && page.loadedComplete,
    }
  } catch (e) {
    if (!ctl.signal.aborted) report(e)
  } finally {
    if (!ctl.signal.aborted) moreFor.value = ''
  }
}
function followingLatest() {
  const box = pane.value
  return !hasOlder && !!box && box.scrollHeight - box.scrollTop - box.clientHeight < 60
}
async function readMessages(row: Row, older = false, updating = false) {
  if (updating && (historyBusy.value || !followingLatest() || Date.now() - lastTranscriptRead < 3000)) return
  lastTranscriptRead = Date.now()
  if (older && (historyBusy.value || !history.value?.nextCursor)) return
  if (!older && !updating) {
    closeChat()
    selected.value = row
  }
  chatRequest?.abort()
  const ctl = (chatRequest = new AbortController())
  const before = pane.value?.scrollHeight ?? 0
  historyBusy.value = true
  try {
    const cursor =
      '?' +
      new URLSearchParams({
        archived: String(archived.value),
        ...(older ? { cursor: history.value!.nextCursor! } : {}),
      })
    const data = await request<Schema<'TargetTranscript'>>(
      path(row.target) + '/threads/' + encodeURIComponent(row.thread.id) + '/transcript' + cursor,
      undefined,
      'GET',
      ctl.signal,
    )
    if (ctl.signal.aborted) return
    if (older && history.value?.epoch !== data.epoch) {
      closeChat()
      return
    }
    if (updating && !followingLatest()) return
    if (older && history.value) {
      hasOlder = true
      const turns = new Map<string, Schema<'TurnView'>>()
      for (const turn of [...data.turns, ...history.value.turns]) {
        const items = new Map([...(turns.get(turn.id)?.items ?? []), ...turn.items].map((i) => [i.id, i]))
        turns.set(turn.id, { ...turn, items: [...items.values()] })
      }
      history.value = { ...data, turns: [...turns.values()] }
    } else history.value = data
    messageError.value = ''
    await nextTick()
    if (!ctl.signal.aborted && pane.value) {
      if (older) pane.value.scrollTop += pane.value.scrollHeight - before
      else pane.value.scrollTop = pane.value.scrollHeight
    }
    if (!older && (!updating || Date.now() - lastQuotaRead >= 30000)) {
      lastQuotaRead = Date.now()
      void request<Schema<'LimitsResponse'>>(path(row.target) + '/limits', undefined, 'GET', ctl.signal)
        .then((data) => {
          if (!ctl.signal.aborted) limits.value = data
        })
        .catch(() => {})
    }
  } catch (e) {
    if (!ctl.signal.aborted) {
      if (e instanceof ApiError && [401, 403, 404, 409].includes(e.status)) closeChat()
      report(e, true)
    }
  } finally {
    if (!ctl.signal.aborted) historyBusy.value = false
  }
}
let lastTargets: Record<string, { epoch: string; revision: number }> = {}
async function showModels() {
  modelsOpen.value = !modelsOpen.value
  if (!modelsOpen.value || modelCatalog.value || !selected.value || !chatRequest) return
  const ctl = chatRequest
  try {
    const data = await request<Schema<'ModelsResponse'>>(
      threadBase.value + '/models?archived=' + archived.value,
      undefined,
      'GET',
      ctl.signal,
    )
    if (!ctl.signal.aborted) modelCatalog.value = data
  } catch (e) {
    if (!ctl.signal.aborted) report(e, true)
  }
}
function listen() {
  if (!active) return
  const stream = (socket = new WebSocket(
    (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/api/v2/events',
    ['codex-rc-v2', 'device.' + props.deviceId],
  ))
  stream.onmessage = (event) => {
    if (!active) return
    try {
      const data = JSON.parse(event.data)
      if (data.type !== 'targets.changed') return
      const current = selected.value
      if (
        current &&
        (!data.targets[current.target] ||
          (history.value && data.targets[current.target].epoch !== history.value.epoch))
      )
        closeChat()
      if (
        current &&
        selected.value &&
        lastTargets[current.target]?.revision !== data.targets[current.target]?.revision
      )
        void readMessages(current, false, true)
      groups.value = groups.value.filter(
        (g) => data.targets[g.targetId] && (!g.page || data.targets[g.targetId].epoch === g.page.epoch),
      )
      if (selectedTarget.value && !data.targets[selectedTarget.value]) selectedTarget.value = ''
      lastTargets = data.targets
      // Refresh by target after a snapshot changes. Keep older pages and the reader's position.
      if (!moreFor.value && !loading.value && !expandedCatalog) void refresh()
    } catch {}
  }
  stream.onclose = (event) => {
    if (!active) return
    catalogRequest?.abort()
    groups.value = []
    lastTargets = {}
    expandedCatalog = false
    loading.value = false
    closeChat()
    if (event.code === 1008) return
    retry = window.setTimeout(listen, 5000)
  }
}
onMounted(() => {
  void refresh()
  listen()
  timer = window.setInterval(() => {
    if (selected.value) void readMessages(selected.value, false, true)
    if (!loading.value && !moreFor.value && !selected.value && !expandedCatalog) void refresh()
  }, 30000)
})
onBeforeUnmount(() => {
  active = false
  clearTimeout(retry)
  clearInterval(timer)
  socket?.close()
  catalogRequest?.abort()
  closeChat()
})
</script>
<template>
  <h2>会话</h2>
  <form class="catalog-tools" @submit.prevent="find">
    <label
      >运行环境<select v-model="selectedTarget">
        <option value="">全部已连接环境</option>
        <option v-for="g in groups" :key="g.targetId" :value="g.targetId">{{ g.label }}</option>
      </select></label
    >
    <label
      >会话状态<select v-model="filter">
        <option value="all">全部</option>
        <option value="attention">待处理</option>
        <option value="archived">已归档</option>
      </select></label
    >
    <label>搜索会话<input v-model="search" type="search" maxlength="160" /></label
    ><button class="outline">查询</button>
  </form>
  <p v-if="catalogError" role="alert">{{ catalogError }}</p>
  <p v-if="!groups.length && !catalogError" class="muted">
    {{ loading ? '正在读取会话…' : '请先在运行环境中验证并连接设备。' }}
  </p>
  <div v-if="groups.length" class="catalog-layout" :class="{ reading: selected }">
    <aside aria-label="环境会话列表">
      <button
        v-for="r in rows"
        :key="r.target + '/' + r.thread.id"
        class="catalog-row"
        :aria-current="selected?.target === r.target && selected?.thread.id === r.thread.id"
        @click="readMessages(r)"
      >
        <strong>{{ r.thread.title }}</strong><small
          >{{ r.label }} ·
          {{
            r.thread.needsAttention
              ? '待处理'
              : archived
                ? '已归档'
                : r.loaded === true
                  ? '已加载'
                  : r.loaded === false
                    ? '历史会话'
                    : '状态待核对'
          }}</small
        >
      </button>
      <p v-if="!rows.length" class="muted">暂无匹配会话</p>
      <template v-for="g in visible" :key="g.targetId">
        <p v-if="!g.available" role="status">{{ g.label }} 暂时无法读取</p>
        <button v-if="g.page?.nextCursor" class="outline" :disabled="!!moreFor || loading" @click="more(g)">
          加载更多 · {{ g.label }}
        </button>
      </template>
    </aside>
    <section v-if="selected" class="catalog-chat">
      <header>
        <button class="outline" @click="closeChat">返回列表</button>
        <h3>{{ selected.thread.title }}</h3>
        <small
          >{{ selected.label }}
          <template v-if="selected.thread.model">· {{ selected.thread.model }}</template></small
        >
      </header>
      <button class="outline" :aria-expanded="modelsOpen" @click="showModels">可用模型</button>
      <p v-if="modelsOpen && modelCatalog">
        {{ modelCatalog.items.map((m) => m.displayName || m.model).join('、') || '当前环境未返回可用模型' }}
      </p>
      <div ref="pane" class="catalog-messages">
        <button
          v-if="history?.nextCursor"
          class="outline"
          :disabled="historyBusy"
          @click="readMessages(selected, true)"
        >
          较早消息
        </button>
        <template v-for="turn in history?.turns" :key="threadBase + '/' + history?.epoch + '/' + turn.id">
          <ChatItem
            v-for="item in turn.items"
            :key="item.id"
            :archived="archived"
            :thread-api-base="threadBase"
            :thread-id="selected.thread.id"
            :turn-id="turn.id"
            :item="item as Item"
            :actual-model="turn.actualModel"
          />
          <TurnActivity
            v-if="turn.hasActivity"
            :archived="archived"
            :thread-api-base="threadBase"
            :thread-id="selected.thread.id"
            :turn-id="turn.id"
            :connected="true"
            :cached-count="turn.cachedActivityCount"
          />
        </template>
        <p v-if="!history?.turns.length && !messageError" class="muted">
          {{ historyBusy ? '正在读取消息…' : '暂无文字消息' }}
        </p>
      </div>
      <footer v-if="limits?.available">
        额度用量
        <span v-for="limit in limits.items" :key="limit.id"
          >{{ limit.label }} <span v-for="w in limit.windows" :key="w.kind">{{ w.usedPercent }}% </span></span
        >
      </footer>
    </section>
  </div>
  <p v-if="messageError" role="alert">{{ messageError }}</p>
</template>
<style scoped>
.catalog-tools,
.catalog-chat header {
  display: flex;
  gap: 0.6rem;
  align-items: center;
  flex-wrap: wrap;
}
.catalog-tools label {
  display: grid;
  gap: 0.25rem;
  min-width: 0;
}
.catalog-tools input,
.catalog-tools select {
  font-size: 1rem;
  max-width: 100%;
}
.catalog-layout {
  display: grid;
  grid-template-columns: minmax(12rem, 1fr) minmax(0, 2fr);
  gap: 1rem;
  margin-top: 1rem;
}
.catalog-layout aside,
.catalog-messages {
  overflow: auto;
  max-height: 60dvh;
  min-width: 0;
}
.catalog-row {
  width: 100%;
  display: grid;
  gap: 0.2rem;
  padding: 0.65rem;
  text-align: left;
  background: transparent;
  color: inherit;
  border: 0;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}
.catalog-row[aria-current='true'] {
  box-shadow: inset 3px 0 var(--accent);
  background: var(--surface);
}
.catalog-chat {
  min-width: 0;
}
.catalog-chat header {
  overflow-wrap: anywhere;
}
.catalog-chat article {
  padding: 0.7rem 0;
  border-bottom: 1px solid var(--border);
}
.catalog-chat small,
.catalog-row small,
.catalog-chat footer {
  color: var(--muted);
}
@media (max-width: 680px) {
  .catalog-layout {
    display: block;
  }
  .reading aside {
    display: none;
  }
}
</style>
