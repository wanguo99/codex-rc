<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import type { WorkspaceReader, PendingIndexSnapshot, WorkspaceEvent } from '../adapters/ports'
import type { EnvironmentCatalogResult, EnvironmentSummary } from '../domain/environment'
import {
  identityKey,
  sessionKey,
  type IdentityContext,
  type EnvironmentVersions,
  type SessionRef,
} from '../domain/scope'
import type { HistoryPage } from '../domain/session'
import ChatItem from '../ChatItem.vue'
import { ApiError } from '../api'

const props = defineProps<{ adapter: WorkspaceReader; identity: IdentityContext }>()
const emit = defineEmits<{ expired: []; logout: [] }>()
const environments = ref<EnvironmentSummary[]>([])
const catalog = ref<EnvironmentCatalogResult[]>([])
const pending = ref<PendingIndexSnapshot[]>([])
const versions = ref<EnvironmentVersions | null>(null)
const selected = ref<SessionRef | null>(null)
const transcript = ref<HistoryPage | null>(null)
const search = ref('')
const loading = ref(true)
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
        }))
      : [],
  ),
)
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
    const page = await props.adapter.readTranscript(ref, { archived: false }, ctl.signal)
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
  const query = search.value.trim()
  try {
    if (!(await verified(ctl.signal))) return
    const env = await props.adapter.listEnvironments(ctl.signal)
    if (!active || ctl.signal.aborted) return
    const allowed = new Set(env.filter((e) => e.manageable && e.connection === 'online').map((e) => e.target))
    let catalogError = ''
    let data: EnvironmentCatalogResult[]
    try {
      data = await props.adapter.loadCatalog(
        { search: query, archived: false },
        AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)]),
      )
    } catch (e) {
      if (ctl.signal.aborted) return
      if (e instanceof ApiError && [401, 403].includes(e.status)) throw e
      catalogError = (e as Error).message || '会话目录暂不可用'
      data = [...allowed].map((target) => ({ target, kind: 'unavailable' }))
    }
    if (!active || ctl.signal.aborted || query !== search.value.trim()) return
    const pages = data.filter((result) =>
      result.kind === 'ready' ? allowed.has(result.page.target) : allowed.has(result.target),
    )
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
    if (!active || ctl.signal.aborted || query !== search.value.trim() || !(await verified(ctl.signal)))
      return
    environments.value = env
    environmentLoaded.value = true
    catalog.value = pages.filter(
      (result) =>
        result.kind !== 'ready' ||
        !versions.value ||
        versions.value[result.page.target]?.epoch === result.page.epoch,
    )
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
      <aside class="reader-list">
        <form @submit.prevent="schedule">
          <input v-model="search" aria-label="搜索会话" placeholder="搜索会话" /><button class="outline">
            搜索
          </button>
        </form>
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
        <button
          v-for="row in refs"
          :key="sessionKey(row.target, row.epoch, row.threadId)"
          class="outline reader-row"
          :aria-pressed="current === row"
          @click="open(row)"
        >
          {{ row.thread.title }}<small v-if="adapter.environmentLabels">{{ label(row.target) }}</small>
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
