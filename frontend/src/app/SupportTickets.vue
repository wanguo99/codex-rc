<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { opaqueId, request } from '../api'
import type { components } from '../generated-central-api'
import WorkspacePanel from '../workspace/WorkspacePanel.vue'
import WorkspaceTabs from '../workspace/WorkspaceTabs.vue'
import GitHubIcon from '../GitHubIcon.vue'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Ticket = Schema<'SupportSummary'>
type Detail = Schema<'SupportDetail'>
type Event = Schema<'SupportEvent'>
type Action = Schema<'SupportTransition'>['action']
type Tab = 'mine' | 'all' | 'create'
const props = defineProps<{ mobile: boolean; username: string; admin: boolean }>()
const emit = defineEmits<{ close: []; locked: [boolean] }>()
const scope = ref<Tab>('mine')
const tabs = computed<{ id: Tab; label: string }[]>(() => [
  { id: 'mine', label: '我的工单' },
  ...(props.admin ? [{ id: 'all' as const, label: '工单处理' }] : []),
  { id: 'create', label: '提交工单' },
])
const endpoint = '/api/v2/support/tickets'
const packageBuild = import.meta.env.VITE_CODEX_RC_BUILD
const statuses = { open: '待受理', in_progress: '处理中', resolved: '已解决', closed: '已关闭' }
const categories = {
  account: '账号',
  connection: '设备连接',
  session: '会话使用',
  feature: '功能建议',
  other: '其他',
}
const priorities = { low: '低', normal: '普通', high: '高', urgent: '紧急' }
const actionLabels = { claim: '受理工单', resolve: '标记已解决', close: '关闭工单', reopen: '重新打开' }
const status = ref<'' | Ticket['status']>('')
const priorityFilter = ref<'' | Ticket['priority']>('')
const assigned = ref<'' | 'me' | 'unassigned'>('')
const list = ref<Ticket[]>([])
const page = ref(0)
const pageSize = 30
const more = ref(false)
const selected = ref<Detail | null>(null)
const history = ref<Event[]>([])
const historyMore = ref(false)
const busy = ref(false)
const writing = ref(false)
const error = ref('')
const reply = ref('')
const title = ref('')
const description = ref('')
const category = ref<Ticket['category']>('other')
const priority = ref<Ticket['priority']>('normal')
const createId = ref(opaqueId())
const lifetime = new AbortController()
const side = computed(() => (scope.value === 'all' && props.admin ? 'support' : 'requester'))
const actions = computed<Action[]>(() => {
  const ticket = selected.value
  if (!ticket) return []
  if (ticket.status === 'closed') return ['reopen']
  if (side.value === 'requester') return ticket.status === 'resolved' ? ['close', 'reopen'] : ['close']
  if (ticket.status === 'open') return ['claim']
  if (ticket.status === 'in_progress') return ticket.handler === props.username ? ['resolve'] : ['claim']
  return ['close', 'reopen']
})
function actionLabel(action: Action) {
  return action === 'claim' && selected.value?.status === 'in_progress' ? '接手工单' : actionLabels[action]
}
function eventLabel(event: Event) {
  return event.kind === 'reply'
    ? ''
    : { claim: '受理 / 接手了工单', resolve: '标记为已解决', close: '关闭了工单', reopen: '重新打开了工单' }[
        event.kind
      ]
}
function date(value: number) {
  return new Date(value * 1000).toLocaleString()
}
function readSignal() {
  return AbortSignal.any([lifetime.signal, AbortSignal.timeout(18000)])
}
async function run(fn: () => Promise<void>, write = false) {
  if (busy.value) return
  busy.value = true
  writing.value = write
  error.value = ''
  try {
    await fn()
  } catch (err) {
    if (!lifetime.signal.aborted) error.value = err instanceof Error ? err.message : '工单操作失败，请重试。'
  } finally {
    busy.value = false
    writing.value = false
  }
}
watch(writing, (value) => emit('locked', value), { flush: 'sync' })
async function loadList(nextPage = page.value) {
  if (scope.value === 'create') return
  const query = new URLSearchParams({
    scope: scope.value,
    limit: String(pageSize),
    offset: String(nextPage * pageSize),
  })
  if (status.value) query.set('status', status.value)
  if (priorityFilter.value) query.set('priority', priorityFilter.value)
  if (scope.value === 'all' && assigned.value) query.set('assigned', assigned.value)
  const result = await request<Schema<'SupportPage'>>(endpoint + '?' + query, undefined, 'GET', readSignal())
  if (lifetime.signal.aborted) return
  list.value = result.items
  page.value = nextPage
  more.value = result.hasMore
}
async function detail(id: string) {
  const result = await request<Detail>(endpoint + '/' + id, undefined, 'GET', readSignal())
  const records = await request<Schema<'SupportHistory'>>(
    endpoint + '/' + id + '/history?before=' + (result.revision + 1),
    undefined,
    'GET',
    readSignal(),
  )
  if (lifetime.signal.aborted) return
  selected.value = result
  history.value = records.items
  historyMore.value = records.hasMore
}
function back() {
  selected.value = null
  history.value = []
  reply.value = ''
  error.value = ''
}
function selectTab(tab: Tab) {
  if (busy.value || tab === scope.value) return
  back()
  scope.value = tab
  page.value = 0
  status.value = ''
  priorityFilter.value = ''
  assigned.value = ''
  list.value = []
  more.value = false
  if (tab !== 'create') void run(loadList)
}
function filterList() {
  list.value = []
  more.value = false
  page.value = 0
  void run(loadList)
}
function changePage(delta: number) {
  void run(() => loadList(page.value + delta))
}
function openTicket(id: string) {
  reply.value = ''
  void run(() => detail(id))
}
function refresh() {
  void run(() => (selected.value ? detail(selected.value.id) : loadList()))
}
function loadEarlier() {
  const ticket = selected.value
  const first = history.value[0]
  if (!ticket || !first) return
  void run(async () => {
    const result = await request<Schema<'SupportHistory'>>(
      endpoint + '/' + ticket.id + '/history?before=' + first.revision,
      undefined,
      'GET',
      readSignal(),
    )
    if (lifetime.signal.aborted) return
    history.value = [...result.items, ...history.value]
    historyMore.value = result.hasMore
  })
}
function submit() {
  if (!title.value.trim() || !description.value.trim()) return
  void run(async () => {
    const body: Schema<'SupportCreate'> = {
      requestId: createId.value,
      title: title.value.trim(),
      description: description.value.trim(),
      category: category.value,
      priority: priority.value,
    }
    const ticket = await request<Detail>(endpoint, body, 'POST', lifetime.signal)
    if (lifetime.signal.aborted) return
    title.value = ''
    description.value = ''
    category.value = 'other'
    priority.value = 'normal'
    createId.value = opaqueId()
    scope.value = 'mine'
    status.value = ''
    priorityFilter.value = ''
    assigned.value = ''
    page.value = 0
    selected.value = ticket
    history.value = []
    historyMore.value = false
    await loadList()
    await detail(ticket.id)
  }, true)
}
function sendReply() {
  const ticket = selected.value
  if (!ticket || !reply.value.trim()) return
  void run(async () => {
    const body: Schema<'SupportReply'> = {
      revision: ticket.revision,
      body: reply.value.trim(),
      side: side.value,
    }
    const result = await request<Detail>(
      endpoint + '/' + ticket.id + '/replies',
      body,
      'POST',
      lifetime.signal,
    )
    if (lifetime.signal.aborted) return
    reply.value = ''
    selected.value = result
    await detail(ticket.id)
    await loadList()
  }, true)
}
function transition(action: Action) {
  const ticket = selected.value
  if (!ticket) return
  void run(async () => {
    const body: Schema<'SupportTransition'> = { revision: ticket.revision, action, side: side.value }
    const result = await request<Detail>(
      endpoint + '/' + ticket.id + '/transition',
      body,
      'POST',
      lifetime.signal,
    )
    if (lifetime.signal.aborted) return
    selected.value = result
    await detail(ticket.id)
    await loadList()
  }, true)
}
onMounted(() => void run(loadList))
onBeforeUnmount(() => {
  lifetime.abort()
  emit('locked', false)
})
</script>

<template>
  <WorkspacePanel
    title="工单中心"
    :data-package-build="packageBuild"
    close-label="关闭工单中心"
    :mobile="mobile"
    :busy="writing"
    @close="emit('close')"
  >
    <template #tabs>
      <div class="support-navigation">
        <WorkspaceTabs
          label="工单导航"
          :tabs="tabs"
          :active="scope"
          controls="support-panel"
          :disabled="busy"
          @select="selectTab"
        />
        <a
          class="support-github-link"
          href="https://github.com/wanguo99/codex-rc/issues/new/choose"
          target="_blank"
          rel="noopener noreferrer"
          aria-label="GitHub 提 Issue（新标签页）"
        >
          <GitHubIcon />
          GitHub 提 Issue
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
            <path d="M13 5h6v6M19 5l-9 9M10 5H5v14h14v-5" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </a>
      </div>
    </template>
    <div
      id="support-panel"
      role="tabpanel"
      :aria-labelledby="'support-panel-tab-' + scope"
      class="support-panel"
    >
      <p v-if="error" class="support-error" role="alert">{{ error }}</p>
      <p v-if="busy" class="support-muted" role="status">{{ writing ? '正在提交…' : '正在加载…' }}</p>
      <form v-if="scope === 'create'" class="support-form" @submit.prevent="submit">
        <label
          >工单标题<input
            v-model="title"
            required
            maxlength="160"
            placeholder="简要说明问题"
            :disabled="busy"
        /></label>
        <div class="support-fields">
          <label
            >问题分类<select v-model="category" :disabled="busy">
              <option v-for="(label, key) in categories" :key="key" :value="key">{{ label }}</option>
            </select></label
          >
          <label
            >优先级<select v-model="priority" :disabled="busy">
              <option v-for="(label, key) in priorities" :key="key" :value="key">{{ label }}</option>
            </select></label
          >
        </div>
        <label
          >问题描述<textarea
            v-model="description"
            required
            maxlength="5000"
            rows="7"
            placeholder="说明现象、影响和期望结果"
            :disabled="busy"
          />
        </label>
        <p class="support-muted">
          工单内容将向管理员公开。请勿填写密码、密钥、访问令牌、私人会话内容等敏感数据。
        </p>
        <div class="support-actions">
          <button type="submit" class="primary" :disabled="busy || !title.trim() || !description.trim()">
            提交工单
          </button>
        </div>
      </form>
      <template v-else-if="selected">
        <div class="support-toolbar">
          <button type="button" class="secondary" :disabled="busy" @click="back">‹ 返回列表</button>
          <button type="button" class="secondary" :disabled="busy" @click="refresh">刷新</button>
        </div>
        <article class="support-card">
          <div class="support-title">
            <span class="support-muted">#{{ selected.number }}</span
            ><span class="support-badge" :data-status="selected.status">{{ statuses[selected.status] }}</span>
          </div>
          <h3>{{ selected.title }}</h3>
          <div class="support-meta">
            <span>{{ categories[selected.category] }} · {{ priorities[selected.priority] }}优先级</span>
            <span>提交人：{{ selected.requester }}</span
            ><span>处理人：{{ selected.handler || '未受理' }}</span>
            <span>{{ date(selected.createdAt) }}</span>
          </div>
          <p class="support-content">{{ selected.description }}</p>
          <div class="support-actions">
            <button
              v-for="action in actions"
              :key="action"
              type="button"
              :class="action === 'claim' || action === 'resolve' ? 'primary' : 'secondary'"
              :disabled="busy"
              @click="transition(action)"
            >
              {{ actionLabel(action) }}
            </button>
          </div>
        </article>
        <section class="support-history" aria-label="处理记录">
          <h3>处理记录</h3>
          <button v-if="historyMore" type="button" class="secondary" :disabled="busy" @click="loadEarlier">
            加载更早记录
          </button>
          <p v-if="!history.length && !busy" class="support-muted">暂无处理记录。</p>
          <article v-for="event in history" :key="event.revision" class="support-record">
            <header>
              <strong>{{ event.author }}</strong><span>{{
                event.side === 'support' ? '管理员' : '提交人'
              }}</span
              ><time>{{ date(event.createdAt) }}</time>
            </header>
            <p class="support-content">{{ event.body ?? eventLabel(event) }}</p>
          </article>
        </section>
        <form
          v-if="selected.status !== 'closed'"
          class="support-form support-reply"
          @submit.prevent="sendReply"
        >
          <label
            >{{ side === 'support' ? '处理回复' : '补充说明'
            }}<textarea v-model="reply" maxlength="5000" rows="3" placeholder="输入回复" :disabled="busy" />
          </label>
          <div class="support-actions">
            <button type="submit" class="primary" :disabled="busy || !reply.trim()">发送回复</button>
          </div>
        </form>
      </template>
      <template v-else>
        <div class="support-toolbar">
          <label
            >状态
            <select v-model="status" :disabled="busy" @change="filterList">
              <option value="">全部</option>
              <option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option>
            </select></label
          >
          <label
            >优先级
            <select v-model="priorityFilter" :disabled="busy" @change="filterList">
              <option value="">全部</option>
              <option v-for="(label, key) in priorities" :key="key" :value="key">{{ label }}</option>
            </select>
          </label>
          <label v-if="scope === 'all'"
            >处理人
            <select v-model="assigned" :disabled="busy" @change="filterList">
              <option value="">全部</option>
              <option value="me">由我处理</option>
              <option value="unassigned">未受理</option>
            </select>
          </label>
          <button type="button" class="secondary" :disabled="busy" @click="refresh">刷新</button>
        </div>
        <p v-if="!list.length && !busy" class="support-muted">暂无工单。</p>
        <div v-else class="support-list">
          <button
            v-for="ticket in list"
            :key="ticket.id"
            type="button"
            class="support-list-row"
            :disabled="busy"
            @click="openTicket(ticket.id)"
          >
            <span class="support-row-main"
              ><span class="support-muted">#{{ ticket.number }} · {{ categories[ticket.category] }}</span
              ><strong>{{ ticket.title }}</strong
              ><span class="support-muted">{{ ticket.requester }} · {{ date(ticket.updatedAt) }}</span></span
            >
            <span class="support-row-side"
              ><span class="support-badge" :data-status="ticket.status">{{ statuses[ticket.status] }}</span
              ><span :class="['support-priority', ticket.priority]"
                >{{ priorities[ticket.priority] }}优先级</span
              ></span
            >
          </button>
        </div>
        <div v-if="page || more" class="support-toolbar">
          <button type="button" class="secondary" :disabled="busy || !page" @click="changePage(-1)">
            上一页</button
          ><span>第 {{ page + 1 }} 页</span
          ><button type="button" class="secondary" :disabled="busy || !more" @click="changePage(1)">
            下一页
          </button>
        </div>
      </template>
    </div>
  </WorkspacePanel>
</template>

<style scoped>
.support-navigation {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--border);
}
.support-navigation :deep(.workspace-tabs) {
  flex: 1 1 280px;
  min-width: 0;
  border-bottom: 0;
}
.support-github-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 34px;
  padding: 5px 10px;
  margin: 4px 24px 4px auto;
  border: 1px solid var(--button-border);
  border-radius: 7px;
  background: var(--button-bg);
  color: var(--chat-link);
  font-size: 13px;
  white-space: nowrap;
  text-decoration: none;
}
.support-github-link:hover {
  background: var(--button-hover);
  border-color: var(--accent);
}
.support-github-link svg {
  width: 15px;
  height: 15px;
  flex: 0 0 auto;
}
@media (max-width: 760px) {
  .support-github-link {
    margin-inline-end: 14px;
  }
}
.support-panel {
  display: grid;
  gap: 14px;
  min-width: 0;
}
.support-form {
  display: grid;
  gap: 14px;
  max-width: 780px;
}
.support-form label {
  display: grid;
  gap: 6px;
  min-width: 0;
  font-weight: 550;
}
.support-form input,
.support-form textarea,
.support-form select {
  width: 100%;
  min-width: 0;
}
.support-form textarea {
  resize: vertical;
}
.support-fields {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.support-actions,
.support-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.support-toolbar {
  justify-content: space-between;
}
.support-toolbar label {
  display: flex;
  gap: 8px;
  align-items: center;
}
.support-toolbar select {
  min-width: 100px;
}
.support-actions {
  justify-content: flex-end;
}
.support-list {
  display: grid;
  gap: 8px;
}
.support-list-row,
.support-card,
.support-record {
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface-soft);
  padding: 12px;
  min-width: 0;
  text-align: left;
}
.support-list-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.support-list-row:hover {
  border-color: var(--accent);
}
.support-row-main,
.support-row-side {
  display: grid;
  gap: 4px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.support-row-side {
  justify-items: end;
  flex: none;
  font-size: 12px;
}
.support-title {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
}
.support-card h3,
.support-history h3 {
  margin: 8px 0;
  overflow-wrap: anywhere;
}
.support-meta,
.support-record header {
  display: flex;
  gap: 8px 14px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--muted);
}
.support-content {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  margin: 12px 0;
}
.support-record .support-content {
  margin-bottom: 0;
}
.support-history {
  display: grid;
  gap: 8px;
}
.support-record header strong {
  color: var(--text);
}
.support-record header time {
  margin-left: auto;
}
.support-muted {
  color: var(--muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}
.support-badge {
  border: 1px solid var(--border);
  padding: 2px 8px;
  border-radius: 999px;
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}
.support-badge[data-status='open'],
.support-priority.high,
.support-priority.urgent {
  color: var(--warning, #c58d29);
}
.support-badge[data-status='in_progress'] {
  color: var(--accent);
}
.support-badge[data-status='resolved'] {
  color: var(--success, #26856b);
}
.support-error {
  margin: 0;
  color: var(--danger);
  overflow-wrap: anywhere;
}
@media (max-width: 480px) {
  .support-row-main {
    font-size: 13px;
  }
  .support-row-side {
    font-size: 11px;
  }
  .support-card,
  .support-record,
  .support-list-row {
    padding: 10px;
  }
}
</style>
