<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ApiError, request } from './api'
import ChatItem from './ChatItem.vue'
import CentralControls from './CentralControls.vue'
import CentralInteractions from './CentralInteractions.vue'
import CentralLifecycle from './CentralLifecycle.vue'
import { useCentralPreferences } from './centralPreferences'
import CentralBatch from './CentralBatch.vue'
import CentralOperationHistory from './CentralOperationHistory.vue'
import CentralNotificationPanel from './CentralNotificationPanel.vue'
import HistorySearchPanel from './HistorySearchPanel.vue'
import { loadAppearance, saveAppearance } from './appearance'
import { copyText } from './markdown'
import TurnActivity from './TurnActivity.vue'
import type { Turn } from './types'
import { mergePages, mergeLive } from './transcript'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Row = {
  target: string
  label: string
  epoch: string
  thread: Schema<'ThreadSummary'>
  loaded: boolean | null
}
type Transcript = Omit<Schema<'TargetTranscript'>, 'turns'> & { turns: Turn[] }
type ResumePoint = { target: string; thread: string; anchor?: string; depth: number }
type TargetVersions = Record<string, { epoch: string; revision: number; preferencesRevision?: number }>
const props = defineProps<{ deviceId: string; openRef?: { target: string; thread: string | null } | null }>()
const emit = defineEmits<{ fail: [error: unknown]; opened: [] }>()
const prefs = useCentralPreferences()
const groups = ref<Schema<'CatalogGroup'>[]>([]),
  selectedTarget = ref(''),
  search = ref(''),
  query = ref('')
const filter = ref<'all' | 'attention' | 'archived' | 'hidden'>('all')
const archived = computed(() => filter.value === 'archived')
const loading = ref(false),
  catalogError = ref(''),
  messageError = ref('')
const selected = ref<Row | null>(null),
  history = ref<Transcript | null>(null)
const historyBusy = ref(false),
  moreFor = ref(''),
  pane = ref<HTMLElement | null>(null)
const limits = ref<Schema<'LimitsResponse'> | null>(null)
const modelCatalog = ref<Schema<'ModelsResponse'> | null>(null),
  modelsOpen = ref(false)
const historySearchOpen = ref(false)
const scanning = ref(false)
const detailsOpen = ref(false),
  details = ref<Schema<'TargetDetails'> | null>(null),
  detailsError = ref('')
const controlRevision = ref(0)
const autoInteractionPopup = ref(loadAppearance().autoInteractionPopup)
const interactionRow = ref<Row | null>(null)
const lifecycleOpen = ref(false)
const auxPanel = ref<'batch' | 'history' | 'notifications' | null>(null)
const historyTarget = ref('')
const notificationNotice = ref('')
function openHistory(target = selectedTarget.value) {
  historyTarget.value = target
  auxPanel.value = 'history'
}
function batchChanged() {
  controlRevision.value++
  scheduleCatalog()
}
const lifecycleRow = ref<Row | null>(null)
const lifecycleTargets = computed(() =>
  groups.value
    .filter((g) => g.available && g.page)
    .map((g) => ({ id: g.targetId, label: g.label, epoch: g.page!.epoch })),
)
let lifecycleFocus: HTMLElement | null = null
function openLifecycle(row: Row | null, event: MouseEvent) {
  if (interactionRow.value || reconnecting.value || auxPanel.value) return
  lifecycleFocus = event.currentTarget as HTMLElement
  lifecycleRow.value = row
  lifecycleOpen.value = true
}
function closeLifecycle() {
  lifecycleOpen.value = false
  lifecycleRow.value = null
  const focus = lifecycleFocus
  lifecycleFocus = null
  void nextTick(() => focus?.isConnected && focus.focus({ preventScroll: true }))
}
async function lifecycleCompleted(operation: Schema<'OperationView'>) {
  closeLifecycle()
  if (operation.action === 'create' && operation.threadId) {
    selectedTarget.value = operation.targetId
    filter.value = 'all'
    search.value = ''
    await nextTick()
    find()
    resumePoint = { target: operation.targetId, thread: operation.threadId, depth: 1 }
    scheduleCatalog()
  } else {
    if (
      operation.action !== 'rename' &&
      selected.value?.target === operation.targetId &&
      selected.value.thread.id === operation.threadId
    )
      closeChat()
    controlRevision.value++
    scheduleCatalog()
  }
}
const interactionAutomatic = ref(false)
let interactionFocus: HTMLElement | null = null
const presentedInteractions = new Set<string>()
const interactionKey = (row: Row, key: string) => JSON.stringify([row.target, row.epoch, row.thread.id, key])
function markPresented(row: Row, keys: string[]) {
  for (const key of keys) {
    presentedInteractions.add(interactionKey(row, key))
    if (presentedInteractions.size > 8192) {
      const oldest = presentedInteractions.values().next().value
      if (oldest) presentedInteractions.delete(oldest)
    }
  }
}
function openInteraction(row: Row, event?: MouseEvent, automatic = false) {
  if (archived.value || reconnecting.value || interactionRow.value || lifecycleOpen.value || auxPanel.value)
    return
  if (lastTargets && lastTargets[row.target]?.epoch !== row.epoch) return
  interactionFocus =
    (event?.currentTarget as HTMLElement | null) ??
    (document.activeElement instanceof HTMLElement ? document.activeElement : null)
  interactionAutomatic.value = automatic
  interactionRow.value = row
}
function closeInteraction(restoreFocus = true) {
  const focus = interactionFocus
  interactionRow.value = null
  interactionAutomatic.value = false
  interactionFocus = null
  if (restoreFocus)
    void nextTick(() => {
      if (!interactionRow.value && focus?.isConnected) focus.focus({ preventScroll: true })
    })
}
watch(autoInteractionPopup, (value) => {
  saveAppearance({ ...loadAppearance(), autoInteractionPopup: value })
  if (!value) {
    presentedInteractions.clear()
    if (interactionAutomatic.value) closeInteraction()
  }
})
const drafts = ref<Record<string, string>>({}),
  templates = ref<string[]>([])
const imageDrafts = ref<Record<string, string[]>>({})
const controlImages = computed(() =>
  selected.value
    ? (imageDrafts.value[rowKey(selected.value.target, selected.value.epoch, selected.value.thread.id)] ?? [])
    : [],
)
function updateImages(target: string, epoch: string, thread: string, value: string[]) {
  if (!active || reconnecting.value || (lastTargets && lastTargets[target]?.epoch !== epoch)) return
  const key = rowKey(target, epoch, thread)
  if (value.length) imageDrafts.value[key] = value
  else delete imageDrafts.value[key]
}
const controlDraft = computed(() =>
  selected.value
    ? (drafts.value[rowKey(selected.value.target, selected.value.epoch, selected.value.thread.id)] ?? '')
    : '',
)
function updateDraft(target: string, epoch: string, thread: string, value: string) {
  if (!active || reconnecting.value || (lastTargets && lastTargets[target]?.epoch !== epoch)) return
  const key = rowKey(target, epoch, thread)
  if (value) drafts.value[key] = value
  else delete drafts.value[key]
}
type Preview = {
  id: string
  text: string
  startedAtMs: number
  expectedTurnId: string | null
  baseline: string[]
  state?: Schema<'OperationView'>['state']
  confirmedAt?: number
}
const optimistic = ref<Preview[]>([])
const copied = ref(false)
const reconnecting = ref(false),
  latestPending = ref(false)
const orderTimes = ref(new Map<string, number>())
const pageErrors = ref<Record<string, string>>({})
function rowKey(target: string, epoch: string, thread: string) {
  return JSON.stringify([target, epoch, thread])
}
const visible = computed(() =>
  groups.value.filter((g) => !selectedTarget.value || g.targetId === selectedTarget.value),
)
const rows = computed(() =>
  visible.value
    .flatMap((g) =>
      (g.page?.threads ?? []).map((thread) => ({
        target: g.targetId,
        label: g.label,
        epoch: g.page!.epoch,
        thread,
        loaded: g.page!.loadedIds.includes(thread.id) ? true : g.page!.loadedComplete ? false : null,
      })),
    )
    .filter((r) => {
      if (filter.value === 'attention') return r.thread.needsAttention
      if (filter.value === 'archived') return true
      const hidden = prefs.data(r).hidden.includes(r.thread.id)
      return filter.value === 'hidden' ? hidden : !hidden
    })
    .sort((a, b) => {
      const rank = (r: Row) => {
        const i = prefs.data(r).manualOrder.indexOf(r.thread.id)
        return i < 0 ? Number.MAX_SAFE_INTEGER : i
      }
      return (
        Number(b.thread.needsAttention) - Number(a.thread.needsAttention) ||
        Number(prefs.data(b).pins.includes(b.thread.id)) - Number(prefs.data(a).pins.includes(a.thread.id)) ||
        (selectedTarget.value ? rank(a) - rank(b) : 0) ||
        (orderTimes.value.get(rowKey(b.target, b.epoch, b.thread.id)) ?? 0) -
          (orderTimes.value.get(rowKey(a.target, a.epoch, a.thread.id)) ?? 0) ||
        a.target.localeCompare(b.target) ||
        a.thread.id.localeCompare(b.thread.id)
      )
    }),
)
const dragged = ref<Row | null>(null)
function isPinned(row: Row) {
  return prefs.data(row).pins.includes(row.thread.id)
}
function isHidden(row: Row) {
  return prefs.data(row).hidden.includes(row.thread.id)
}
function isUnread(row: Row) {
  return !!row.thread.lastAgentVersion && prefs.data(row).seen[row.thread.id] !== row.thread.lastAgentVersion
}
async function togglePreference(kind: 'pins' | 'hidden') {
  const row = lifecycleRow.value
  if (!row) return
  if (
    await prefs.change(row, (data) => {
      const values = data[kind]
      data[kind] = values.includes(row.thread.id)
        ? values.filter((id) => id !== row.thread.id)
        : [...values, row.thread.id]
    })
  )
    closeLifecycle()
}
function dropOrder(row: Row) {
  const source = dragged.value
  dragged.value = null
  if (
    !source ||
    source.target !== row.target ||
    source.epoch !== row.epoch ||
    source.thread.id === row.thread.id ||
    !selectedTarget.value
  )
    return
  const order = rows.value.filter((item) => item.target === row.target).map((item) => item.thread.id)
  const from = order.indexOf(source.thread.id),
    to = order.indexOf(row.thread.id)
  if (from < 0 || to < 0) return
  order.splice(from, 1)
  order.splice(to, 0, source.thread.id)
  void prefs.change(row, (data) => {
    data.manualOrder = [...order, ...data.manualOrder.filter((id) => !order.includes(id))]
  })
}
async function markSeen(row: Row) {
  const version = row.thread.lastAgentVersion
  if (version && prefs.data(row).seen[row.thread.id] !== version)
    await prefs.change(row, (data) => {
      data.seen[row.thread.id] = version
    })
}
const preferenceNotices = computed(() =>
  visible.value.flatMap((g) =>
    g.page && prefs.notices.value[prefs.key({ target: g.targetId, epoch: g.page.epoch })]
      ? [g.label + ' · ' + prefs.notices.value[prefs.key({ target: g.targetId, epoch: g.page.epoch })]]
      : [],
  ),
)
const pendingRows = computed(() =>
  groups.value.flatMap((g) =>
    (g.page?.threads ?? [])
      .filter(
        (thread) =>
          thread.attached && !thread.pendingUncertain && thread.needsAttention && thread.pendingKeys?.length,
      )
      .map((thread) => ({
        target: g.targetId,
        label: g.label,
        epoch: g.page!.epoch,
        thread,
        loaded: true,
      })),
  ),
)
watch(
  [
    pendingRows,
    autoInteractionPopup,
    interactionRow,
    reconnecting,
    archived,
    lifecycleOpen,
    auxPanel,
    historySearchOpen,
  ],
  () => {
    if (
      lifecycleOpen.value ||
      auxPanel.value ||
      historySearchOpen.value ||
      !autoInteractionPopup.value ||
      interactionRow.value ||
      reconnecting.value ||
      archived.value ||
      document.visibilityState !== 'visible' ||
      Array.from(document.querySelectorAll<HTMLElement>('.modal-scrim')).some(
        (el) => el.getClientRects().length,
      )
    )
      return
    const row = pendingRows.value.find((r) =>
      r.thread.pendingKeys?.some((key) => !presentedInteractions.has(interactionKey(r, key))),
    )
    if (row) {
      markPresented(row, row.thread.pendingKeys ?? [])
      openInteraction(row, undefined, true)
    }
  },
  { flush: 'post' },
)
const threadBase = computed(() =>
  selected.value
    ? path(selected.value.target) + '/threads/' + encodeURIComponent(selected.value.thread.id)
    : '',
)
const pageDepth = new Map<string, number>()
let historyDepth = 1
let lastTranscriptRead = 0
let lastTargets: TargetVersions | null = null
let resumePoint: ResumePoint | null = null
let catalogRequest: AbortController | undefined,
  chatRequest: AbortController | undefined,
  chatScope: AbortController | undefined
let socket: WebSocket | undefined
let timer: number | undefined,
  retry: number | undefined,
  catalogTimer: number | undefined,
  messageTimer: number | undefined
let refreshPending = false,
  active = true
let quotaReading: AbortController | undefined
function report(e: unknown, chat = false) {
  if (e instanceof ApiError && e.status === 401) emit('fail', e)
  const field = chat ? messageError : catalogError
  field.value = e instanceof Error ? e.message : '读取失败。'
}
function closeChat() {
  resumePoint = null
  chatRequest?.abort()
  chatScope?.abort()
  chatRequest = chatScope = undefined
  clearTimeout(messageTimer)
  messageTimer = undefined
  selected.value = null
  history.value = null
  optimistic.value = []
  copied.value = false
  limits.value = null
  modelCatalog.value = null
  modelsOpen.value = false
  detailsOpen.value = false
  historySearchOpen.value = false
  details.value = null
  detailsError.value = ''
  historyBusy.value = false
  historyDepth = 1
  latestPending.value = false
  messageError.value = ''
}
function path(target: string) {
  return '/api/v2/targets/' + encodeURIComponent(target)
}
function mergeCatalog(a: Schema<'TargetPage'>, b: Schema<'TargetPage'>): Schema<'TargetPage'> {
  if (a.epoch !== b.epoch || a.targetId !== b.targetId) throw new Error('运行环境连接已变化。')
  if (a.nextCursor && a.nextCursor === b.nextCursor) throw new Error('会话分页游标未推进。')
  return {
    ...b,
    threads: [...new Map([...a.threads, ...b.threads].map((t) => [t.id, t])).values()],
    loadedIds: [...new Set([...a.loadedIds, ...b.loadedIds])],
    loadedComplete: a.loadedComplete && b.loadedComplete,
  }
}
function rememberOrder(items: Schema<'CatalogGroup'>[]) {
  const previous = orderTimes.value
  const next = new Map<string, number>()
  for (const g of items) {
    if (!g.page) continue
    for (const t of g.page.threads) {
      const key = rowKey(g.targetId, g.page.epoch, t.id)
      next.set(key, t.lastInputAt ?? previous.get(key) ?? t.recencyAt ?? 0)
    }
  }
  // A transient unavailable target may recover in the same connection epoch.
  for (const [key, time] of previous) {
    const [target, epoch] = JSON.parse(key) as [string, string, string]
    if (items.some((g) => g.targetId === target && !g.page) && lastTargets?.[target]?.epoch === epoch)
      next.set(key, time)
  }
  orderTimes.value = next
}
function pageUrl(target: string, cursor: string, search: string, archivedView: boolean) {
  return path(target) + '/threads?' + new URLSearchParams({ search, archived: String(archivedView), cursor })
}
function scheduleCatalog() {
  if (!active) return
  refreshPending = true
  if (loading.value || moreFor.value || catalogTimer !== undefined) return
  catalogTimer = window.setTimeout(() => {
    catalogTimer = undefined
    if (refreshPending) void refresh()
  }, 1500)
}
function finishCatalog(ctl: AbortController) {
  if (ctl.signal.aborted) return
  loading.value = false
  moreFor.value = ''
  if (refreshPending) scheduleCatalog()
}
async function openNotification() {
  const ref = props.openRef
  if (!ref || !active || reconnecting.value) return
  const group = groups.value.find((g) => g.targetId === ref.target && g.page)
  if (!group) {
    if (lastTargets && !lastTargets[ref.target]) {
      notificationNotice.value = '通知对应运行环境当前不可用，请连接已授权环境后重新打开。'
      emit('opened')
    }
    return
  }
  notificationNotice.value = ''
  emit('opened')
  selectedTarget.value = ref.target
  filter.value = 'all'
  query.value = ''
  search.value = ref.thread ?? ''
  await nextTick()
  if (!active) return
  find()
  if (ref.thread) {
    resumePoint = { target: ref.target, thread: ref.thread, depth: 1 }
    scheduleCatalog()
  }
}
watch(
  () => props.openRef,
  () => void openNotification(),
)
async function refresh() {
  if (!active || (reconnecting.value && !lastTargets)) return
  if (loading.value || moreFor.value) {
    scheduleCatalog()
    return
  }
  clearTimeout(catalogTimer)
  catalogTimer = undefined
  refreshPending = false
  catalogRequest?.abort()
  const ctl = (catalogRequest = new AbortController())
  const searchText = query.value,
    archivedView = archived.value
  loading.value = true
  pageErrors.value = {}
  try {
    const data = await request<Schema<'CatalogView'>>(
      '/api/v2/threads?' + new URLSearchParams({ search: searchText, archived: String(archivedView) }),
      undefined,
      'GET',
      ctl.signal,
    )
    if (ctl.signal.aborted) return
    const items = await Promise.all(
      data.items.map(async (g) => {
        // Re-read the window the user has explicitly loaded, using fresh cursors.
        let page = g.page
        try {
          const depth = pageDepth.get(g.targetId) ?? 1
          for (let i = 1; i < depth && page?.nextCursor; i++) {
            const next = await request<Schema<'TargetPage'>>(
              pageUrl(g.targetId, page.nextCursor, searchText, archivedView),
              undefined,
              'GET',
              ctl.signal,
            )
            if (ctl.signal.aborted) return g
            page = mergeCatalog(page, next)
          }
        } catch (e) {
          if (ctl.signal.aborted) return g
          if (e instanceof ApiError && e.status === 401) throw e
          if (e instanceof ApiError && [403, 404, 409].includes(e.status))
            return { ...g, page: null, available: false }
          pageErrors.value[g.targetId] = e instanceof Error ? e.message : '分页读取失败。'
        }
        return { ...g, page }
      }),
    )
    if (ctl.signal.aborted) return
    // The newest WS snapshot is authoritative for connection membership.
    const current = items.filter(
      (g) =>
        !lastTargets ||
        (lastTargets[g.targetId] && (!g.page || g.page.epoch === lastTargets[g.targetId].epoch)),
    )
    rememberOrder(current)
    groups.value = current
    if (props.openRef) void openNotification()
    for (const group of current)
      if (group.page)
        void prefs.pull(
          { target: group.targetId, epoch: group.page.epoch },
          lastTargets?.[group.targetId]?.preferencesRevision ?? 0,
        )
    const quick = interactionRow.value
    if (quick && !current.some((g) => g.targetId === quick.target && g.page?.epoch === quick.epoch))
      closeInteraction(false)
    catalogError.value = ''
    const selectedRow = selected.value
    if (selectedRow) {
      const peer = current.find((g) => g.targetId === selectedRow.target)
      if (!peer || !peer.page || peer.page.epoch !== selectedRow.epoch) closeChat()
      else {
        const next = rows.value.find(
          (r) => r.target === selectedRow.target && r.thread.id === selectedRow.thread.id,
        )
        if (next) selected.value = next
      }
    }
    if (resumePoint) {
      const point = resumePoint
      const row = rows.value.find((r) => r.target === point.target && r.thread.id === point.thread)
      if (row) {
        resumePoint = null
        void readMessages(row, false, false, point)
      } else if (lastTargets && !lastTargets[point.target]) resumePoint = null
    }
  } catch (e) {
    if (!ctl.signal.aborted) {
      groups.value = []
      closeInteraction(false)
      orderTimes.value.clear()
      closeChat()
      report(e)
    }
  } finally {
    finishCatalog(ctl)
  }
}
function cancelCatalog() {
  catalogRequest?.abort()
  clearTimeout(catalogTimer)
  catalogTimer = undefined
  refreshPending = false
  loading.value = false
  moreFor.value = ''
}
function find() {
  cancelCatalog()
  pageDepth.clear()
  query.value = search.value.trim()
  groups.value = []
  orderTimes.value.clear()
  closeChat()
  closeInteraction(false)
  void refresh()
}
watch(selectedTarget, () => {
  closeChat()
  closeInteraction(false)
})
watch(filter, find)
async function more(g: Schema<'CatalogGroup'>) {
  if (!g.page?.nextCursor || moreFor.value || loading.value || !catalogRequest) return
  const ctl = catalogRequest
  moreFor.value = g.targetId
  delete pageErrors.value[g.targetId]
  try {
    const page = await request<Schema<'TargetPage'>>(
      pageUrl(g.targetId, g.page.nextCursor, query.value, archived.value),
      undefined,
      'GET',
      ctl.signal,
    )
    if (ctl.signal.aborted) return
    g.page = mergeCatalog(g.page, page)
    pageDepth.set(g.targetId, (pageDepth.get(g.targetId) ?? 1) + 1)
    rememberOrder(groups.value)
  } catch (e) {
    if (!ctl.signal.aborted) {
      if (e instanceof ApiError && e.status === 401) report(e)
      else if (e instanceof ApiError && [403, 404, 409].includes(e.status)) {
        groups.value = groups.value.filter((item) => item.targetId !== g.targetId)
        if (selected.value?.target === g.targetId) closeChat()
        if (interactionRow.value?.target === g.targetId) closeInteraction(false)
        scheduleCatalog()
      } else pageErrors.value[g.targetId] = e instanceof Error ? e.message : '分页读取失败。'
    }
  } finally {
    finishCatalog(ctl)
  }
}
function followingLatest() {
  const box = pane.value
  return !!box && box.scrollHeight - box.scrollTop - box.clientHeight < 60
}
function messageKey(turn: string, item: string) {
  return JSON.stringify([turn, item])
}
function captureReading(): ResumePoint | null {
  const row = selected.value
  if (!row) return resumePoint
  const box = pane.value
  const top = box?.getBoundingClientRect().top ?? 0
  const anchor =
    box && !followingLatest()
      ? [...box.querySelectorAll<HTMLElement>('[data-message-key]')].find(
          (el) => el.getBoundingClientRect().bottom > top,
        )?.dataset.messageKey
      : undefined
  return { target: row.target, thread: row.thread.id, anchor, depth: historyDepth }
}
async function quota() {
  const row = selected.value,
    ctl = chatScope
  if (!row || !ctl || ctl.signal.aborted || quotaReading === ctl) return
  quotaReading = ctl
  try {
    const value = await request<Schema<'LimitsResponse'>>(
      path(row.target) + '/limits',
      undefined,
      'GET',
      ctl.signal,
    )
    if (!ctl.signal.aborted) limits.value = value
  } catch (e) {
    if (!ctl.signal.aborted && e instanceof ApiError && e.status === 401) report(e, true)
  } finally {
    if (quotaReading === ctl) quotaReading = undefined
  }
}
function scheduleMessages() {
  if (!selected.value || !active) return
  latestPending.value = true
  if (!followingLatest() || historyBusy.value || messageTimer !== undefined) return
  messageTimer = window.setTimeout(
    () => {
      messageTimer = undefined
      if (selected.value && latestPending.value && followingLatest())
        void readMessages(selected.value, false, true)
    },
    Math.max(0, 3000 - (Date.now() - lastTranscriptRead)),
  )
}
function scrollMessages() {
  if (latestPending.value && followingLatest()) scheduleMessages()
}
function jumpLatest() {
  const row = selected.value
  if (!row || historyBusy.value) return
  void readMessages(row)
}
async function readMessages(row: Row, older = false, updating = false, restore?: ResumePoint) {
  if (older && (historyBusy.value || !history.value?.nextCursor)) return
  if (updating && (historyBusy.value || !followingLatest())) {
    scheduleMessages()
    return
  }
  if (!older && !updating) {
    closeChat()
    selected.value = row
    chatScope = new AbortController()
    void quota()
  }
  chatRequest?.abort()
  const ctl = (chatRequest = new AbortController())
  const archivedView = archived.value
  const box = pane.value
  const before = box?.scrollHeight ?? 0,
    top = box?.scrollTop ?? 0
  historyBusy.value = true
  if (!older) latestPending.value = false
  lastTranscriptRead = Date.now()
  async function read(cursor?: string) {
    const data = await request<Transcript>(
      path(row.target) +
        '/threads/' +
        encodeURIComponent(row.thread.id) +
        '/transcript?' +
        new URLSearchParams({
          archived: String(archivedView),
          ...(cursor ? { cursor } : {}),
        }),
      undefined,
      'GET',
      ctl.signal,
    )
    if (data.targetId !== row.target || data.threadId !== row.thread.id || data.epoch !== row.epoch)
      throw new ApiError('运行环境连接已变化，请重新打开会话。', 409)
    if (cursor && data.nextCursor === cursor) throw new Error('历史分页游标未推进。')
    return data
  }
  try {
    const cursor = older ? history.value!.nextCursor! : undefined
    let data = await read(cursor)
    if (ctl.signal.aborted) return
    if (updating && !followingLatest()) {
      latestPending.value = true
      return
    }
    if (older && history.value) {
      historyDepth++
      data = { ...data, turns: mergePages(data.turns, history.value.turns) }
    } else if (updating && history.value) {
      const merged = data.turns.length ? mergeLive(history.value.turns, data.turns) : null
      if (merged) data = { ...data, turns: merged, nextCursor: history.value.nextCursor }
      else historyDepth = 1
    } else if (restore?.anchor) {
      // Restore only as many historical pages as the reader had explicitly opened.
      const contains = () =>
        data.turns.some((t) => t.items.some((i) => messageKey(t.id, i.id) === restore.anchor))
      while (!contains() && data.nextCursor && historyDepth < restore.depth) {
        const earlier = await read(data.nextCursor)
        if (ctl.signal.aborted) return
        historyDepth++
        data = { ...earlier, turns: mergePages(earlier.turns, data.turns) }
      }
    }
    history.value = data
    if (!older) void markSeen(row)
    messageError.value = ''
    reconcilePreview(data.turns)
    const lastInput = data.turns
      .flatMap((t) => t.items)
      .reverse()
      .find((i) => i.type === 'userMessage')
    const timestamp = lastInput?.startedAtMs ?? lastInput?.completedAtMs
    if (typeof timestamp === 'number' && Number.isFinite(timestamp) && !older) {
      const key = rowKey(row.target, row.epoch, row.thread.id)
      orderTimes.value.set(key, timestamp / 1000)
    }
    await nextTick()
    if (!ctl.signal.aborted && pane.value) {
      const target = restore?.anchor
        ? [...pane.value.querySelectorAll<HTMLElement>('[data-message-key]')].find(
            (el) => el.dataset.messageKey === restore.anchor,
          )
        : undefined
      if (target)
        pane.value.scrollTop += target.getBoundingClientRect().top - pane.value.getBoundingClientRect().top
      else if (older) pane.value.scrollTop = top + pane.value.scrollHeight - before
      else pane.value.scrollTop = pane.value.scrollHeight
    }
  } catch (e) {
    if (!ctl.signal.aborted) {
      if (e instanceof ApiError && [401, 403, 404, 409].includes(e.status)) closeChat()
      report(e, true)
    }
  } finally {
    if (!ctl.signal.aborted) {
      historyBusy.value = false
      if (latestPending.value && followingLatest()) scheduleMessages()
    }
  }
}
async function copyId() {
  const row = selected.value
  if (!row) return
  const result = await copyText(row.thread.id)
  if (selected.value !== row) return
  if (result) copied.value = true
  else window.prompt('复制会话 ID', row.thread.id)
}
function reconcilePreview(turns: Turn[]) {
  const items = turns.flatMap((t) =>
    t.items.map((i) => ({ turn: t.id, item: i, key: messageKey(t.id, i.id) })),
  )
  const claimed = new Set<string>()
  optimistic.value = optimistic.value.filter((row) => {
    if (items.some(({ item }) => item.clientId?.replaceAll('-', '') === row.id.replaceAll('-', '')))
      return false
    if (row.state === 'confirmed') {
      const match = items.find(
        ({ item, key, turn }) =>
          item.type === 'userMessage' &&
          !item.clientId &&
          item.text === row.text &&
          (!row.expectedTurnId || row.expectedTurnId === turn) &&
          !row.baseline.includes(key) &&
          !claimed.has(key) &&
          typeof item.startedAtMs === 'number' &&
          item.startedAtMs >= row.startedAtMs - 10000,
      )
      if (match) {
        claimed.add(match.key)
        return false
      }
      if (row.confirmedAt && Date.now() - row.confirmedAt > 30000) {
        messageError.value = '消息已提交，但记录尚未同步，请刷新核对。'
        return false
      }
    }
    return true
  })
}
function preview(item: { id: string; text: string; startedAtMs: number; expectedTurnId: string | null }) {
  optimistic.value = [
    ...optimistic.value,
    {
      ...item,
      baseline: (history.value?.turns ?? [])
        .flatMap((t) => t.items.map((i) => messageKey(t.id, i.id)))
        .slice(-1000),
    },
  ]
  void nextTick(() => {
    if (pane.value) pane.value.scrollTop = pane.value.scrollHeight
  })
}
function operationResult(id: string, state: Schema<'OperationView'>['state']) {
  if (state === 'rejected') optimistic.value = optimistic.value.filter((item) => item.id !== id)
  else
    optimistic.value = optimistic.value.map((item) =>
      item.id === id
        ? { ...item, state, ...(state === 'confirmed' ? { confirmedAt: Date.now() } : {}) }
        : item,
    )
  if (history.value) reconcilePreview(history.value.turns)
}
function reviewed(id: string) {
  optimistic.value = optimistic.value.filter((item) => item.id.replaceAll('-', '') !== id.replaceAll('-', ''))
}
function controlChanged() {
  controlRevision.value++
  if (pane.value) pane.value.scrollTop = pane.value.scrollHeight
  scheduleMessages()
  scheduleCatalog()
}
function interactionChanged(row: Row) {
  controlRevision.value++
  scheduleCatalog()
  if (selected.value?.target === row.target && selected.value.thread.id === row.thread.id) scheduleMessages()
}
function canLocate(turnId: string, itemId: string) {
  return !!history.value?.turns.some((t) => t.id === turnId && t.items.some((i) => i.id === itemId))
}
async function locateHistory(turnId: string, itemId: string) {
  if (!canLocate(turnId, itemId)) return
  historySearchOpen.value = false
  await nextTick()
  const anchor = messageKey(turnId, itemId)
  const node = [...(pane.value?.querySelectorAll<HTMLElement>('[data-message-key]') ?? [])].find(
    (el) => el.dataset.messageKey === anchor,
  )
  node?.scrollIntoView({ block: 'center', inline: 'nearest' })
}
async function scanTargets() {
  if (scanning.value || reconnecting.value) return
  const candidates = visible.value.filter((g) => g.page && g.available)
  if (!candidates.length) return
  scanning.value = true
  try {
    await Promise.all(
      candidates.map(async (g) => {
        try {
          const data = await request<Schema<'TargetScan'>>(path(g.targetId) + '/scan', {})
          if (!active || data.targetId !== g.targetId || data.epoch !== g.page?.epoch) return
        } catch (e) {
          if (active) pageErrors.value[g.targetId] = e instanceof Error ? e.message : '扫描暂不可用'
        }
      }),
    )
    scheduleCatalog()
  } finally {
    scanning.value = false
  }
}
async function showDetails() {
  detailsOpen.value = !detailsOpen.value
  if (!detailsOpen.value || !selected.value || !chatScope) return
  const row = selected.value,
    scope = chatScope
  details.value = null
  detailsError.value = ''
  try {
    const result = await request<Schema<'TargetDetails'>>(
      threadBase.value + '/details?archived=' + archived.value,
      undefined,
      'GET',
      scope.signal,
    )
    if (scope.signal.aborted || !detailsOpen.value) return
    if (result.targetId !== row.target || result.threadId !== row.thread.id || result.epoch !== row.epoch)
      throw new Error('运行环境连接已变化。')
    details.value = result
  } catch (e) {
    if (!scope.signal.aborted) detailsError.value = e instanceof Error ? e.message : '读取详情失败。'
  }
}
async function showModels() {
  modelsOpen.value = !modelsOpen.value
  if (!modelsOpen.value || modelCatalog.value || !selected.value || !chatScope) return
  const ctl = chatScope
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
    if (!active || socket !== stream) return
    try {
      const data = JSON.parse(event.data)
      if (data.type !== 'targets.changed' || !data.targets) return
      const versions = data.targets as TargetVersions
      const previous = lastTargets
      const membershipChanged =
        !previous ||
        Object.keys(previous).some((t) => versions[t]?.epoch !== previous[t].epoch) ||
        Object.keys(versions).some((t) => versions[t].epoch !== previous[t]?.epoch)
      const current = selected.value
      const quick = interactionRow.value
      lastTargets = versions
      prefs.prune(Object.entries(versions).map(([target, value]) => ({ target, epoch: value.epoch })))
      for (const [target, value] of Object.entries(versions))
        void prefs.pull({ target, epoch: value.epoch }, value.preferencesRevision ?? 0)
      reconnecting.value = false
      if (membershipChanged) {
        cancelCatalog()
        if (current && versions[current.target]?.epoch !== current.epoch) closeChat()
        if (quick && versions[quick.target]?.epoch !== quick.epoch) closeInteraction(false)
        groups.value = groups.value.filter(
          (g) => versions[g.targetId] && (!g.page || g.page.epoch === versions[g.targetId].epoch),
        )
        for (const target of pageDepth.keys()) {
          if (previous && previous[target]?.epoch !== versions[target]?.epoch) pageDepth.delete(target)
        }
        for (const key of Object.keys(drafts.value)) {
          const [target, epoch] = JSON.parse(key) as [string, string, string]
          if (versions[target]?.epoch !== epoch) delete drafts.value[key]
        }
        for (const key of Object.keys(imageDrafts.value)) {
          const [target, epoch] = JSON.parse(key) as [string, string, string]
          if (versions[target]?.epoch !== epoch) delete imageDrafts.value[key]
        }
        rememberOrder(groups.value)
        if (selectedTarget.value && !versions[selectedTarget.value]) selectedTarget.value = ''
        void refresh()
      } else {
        if (quick && previous?.[quick.target]?.revision !== versions[quick.target]?.revision)
          controlRevision.value++
        if (current && previous?.[current.target]?.revision !== versions[current.target]?.revision) {
          controlRevision.value++
          scheduleMessages()
        }
        scheduleCatalog()
      }
    } catch {}
  }
  stream.onclose = (event) => {
    if (!active || socket !== stream) return
    const point = captureReading()
    cancelCatalog()
    groups.value = []
    drafts.value = {}
    lastTargets = null
    orderTimes.value.clear()
    closeChat()
    closeInteraction(false)
    if (event.code === 1008) {
      pageDepth.clear()
      reconnecting.value = false
      emit('fail', new ApiError('会话授权已变化，请重新登录。', 401))
      return
    }
    resumePoint = point
    reconnecting.value = true
    retry = window.setTimeout(listen, 5000)
  }
}
onMounted(() => {
  void refresh()
  listen()
  timer = window.setInterval(() => {
    if (selected.value) {
      scheduleMessages()
      void quota()
    }
    scheduleCatalog()
  }, 30000)
})
onBeforeUnmount(() => {
  active = false
  clearTimeout(retry)
  clearInterval(timer)
  socket?.close()
  cancelCatalog()
  closeChat()
  closeInteraction(false)
  presentedInteractions.clear()
})
</script>
<template>
  <h2>会话</h2>
  <button
    class="primary"
    :disabled="!lifecycleTargets.length || reconnecting || lifecycleOpen || !!interactionRow || !!auxPanel"
    @click="openLifecycle(null, $event)"
  >
    ＋ 新建会话
  </button>
  <div class="central-aux-tools" :inert="!!interactionRow || lifecycleOpen || !!auxPanel">
    <button class="outline" :disabled="!lifecycleTargets.length || reconnecting" @click="auxPanel = 'batch'">
      批量管理
    </button>
    <button
      class="outline"
      :disabled="scanning || reconnecting || !lifecycleTargets.length"
      @click="scanTargets"
    >
      {{ scanning ? '正在扫描…' : '扫描会话' }}
    </button>
    <button class="outline" @click="openHistory()">操作查询</button>
    <button class="outline" @click="auxPanel = 'notifications'">通知设置</button>
  </div>
  <form class="catalog-tools" :inert="!!interactionRow || lifecycleOpen || !!auxPanel" @submit.prevent="find">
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
        <option value="hidden">隐藏</option>
      </select></label
    >
    <label>搜索会话<input v-model="search" type="search" maxlength="160" /></label
    ><button class="outline">查询</button>
  </form>
  <details class="central-interaction-setting" :inert="!!interactionRow || lifecycleOpen || !!auxPanel">
    <summary>交互设置</summary>
    <label>
      待处理交互
      <select v-model="autoInteractionPopup" aria-label="待处理交互方式">
        <option :value="true">自动弹窗（默认）</option>
        <option :value="false">在会话内处理</option>
      </select>
    </label>
  </details>
  <p v-if="reconnecting" class="muted" role="status">会话连接断开，正在自动恢复…</p>
  <p v-if="catalogError" role="alert">{{ catalogError }}</p>
  <p v-if="notificationNotice" class="muted small" role="status">{{ notificationNotice }}</p>
  <p v-for="notice in preferenceNotices" :key="notice" class="muted small" role="status">{{ notice }}</p>
  <p v-if="!groups.length && !catalogError" class="muted">
    {{ loading ? '正在读取会话…' : '请先在运行环境中验证并连接设备。' }}
  </p>
  <div
    v-if="groups.length"
    class="catalog-layout"
    :class="{ reading: selected }"
    :inert="!!interactionRow || lifecycleOpen || !!auxPanel"
  >
    <aside aria-label="环境会话列表">
      <div
        v-for="r in rows"
        :key="rowKey(r.target, r.epoch, r.thread.id)"
        class="central-catalog-entry"
        :draggable="!!selectedTarget && !archived && !reconnecting"
        @dragstart="dragged = r"
        @dragend="dragged = null"
        @dragover.prevent
        @drop.prevent="dropOrder(r)"
      >
        <button
          class="catalog-row"
          :aria-current="selected?.target === r.target && selected?.thread.id === r.thread.id"
          @click="readMessages(r)"
        >
          <strong
            ><span v-if="isPinned(r)" class="muted" aria-label="已置顶">◆ </span>{{ r.thread.title
            }}<span
              v-if="isUnread(r) && !r.thread.needsAttention"
              class="central-unread"
              aria-label="未读"
            ></span></strong
          ><small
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
        <button
          v-if="!archived && r.thread.needsAttention"
          type="button"
          class="outline central-quick-key"
          :title="'快捷处理 ' + r.label + ' · ' + r.thread.title"
          :aria-label="'快捷处理 ' + r.label + ' · ' + r.thread.title"
          @click="openInteraction(r, $event)"
        >
          ↵<span class="red-dot" aria-hidden="true"></span>
        </button>
        <button
          type="button"
          class="outline central-quick-key"
          :aria-label="'管理 ' + r.label + ' · ' + r.thread.title"
          @click="openLifecycle(r, $event)"
        >
          ···
        </button>
      </div>
      <p v-if="!rows.length" class="muted">暂无匹配会话</p>
      <template v-for="g in visible" :key="g.targetId">
        <p v-if="pageErrors[g.targetId]" role="status">{{ g.label }} · {{ pageErrors[g.targetId] }}</p>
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
        <button class="outline" @click="copyId">{{ copied ? '已复制' : '复制 ID' }}</button>
        <small
          >{{ selected.label }}
          <template v-if="selected.thread.model">· {{ selected.thread.model }}</template></small
        >
      </header>
      <button class="outline" :aria-expanded="modelsOpen" @click="showModels">可用模型</button>
      <button class="outline" :aria-expanded="detailsOpen" @click="showDetails">会话详情</button>
      <button class="outline" @click="historySearchOpen = true">查找历史消息</button>
      <div v-if="detailsOpen" class="central-details">
        <p v-if="detailsError" role="alert">{{ detailsError }}</p>
        <p v-else-if="!details" class="small muted">正在读取目标详情…</p>
        <template v-else>
          <p class="small mono">{{ details.thread.id }}</p>
          <p class="small">{{ details.thread.cwd }}</p>
          <p class="small">权限模式：{{ details.thread.permissionProfile ?? '未知' }}</p>
          <p class="small">
            任务目标：{{ details.goal?.goal?.objective ?? (details.goal ? '未设置' : '不可用或尚未接入') }}
          </p>
          <p class="small">
            派生会话：{{ details.children ? details.children.items.length : '不可用或尚未接入' }}
          </p>
          <ul v-if="details.children">
            <li v-for="child in details.children.items" :key="child.id">
              {{ child.title }} · {{ child.status ?? '未知' }}
            </li>
          </ul>
        </template>
      </div>
      <p v-if="modelsOpen && modelCatalog">
        {{ modelCatalog.items.map((m) => m.displayName || m.model).join('、') || '当前环境未返回可用模型' }}
      </p>
      <div ref="pane" class="catalog-messages" @scroll.passive="scrollMessages">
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
            :item="item"
            :message-anchor="messageKey(turn.id, item.id)"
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
        <div v-for="item in optimistic" :key="item.id" class="outgoing-message">
          <ChatItem
            :item="{ id: item.id, text: item.text, startedAtMs: item.startedAtMs, type: 'userMessage' }"
          />
          <small v-if="item.state === 'unknown'" class="muted">发送结果待核对</small>
        </div>
        <p v-if="!history?.turns.length && !optimistic.length && !messageError" class="muted">
          {{ historyBusy ? '正在读取消息…' : '暂无文字消息' }}
        </p>
      </div>
      <button v-if="latestPending && !historyBusy" class="outline" @click="jumpLatest">查看最新消息</button>
      <CentralInteractions
        v-if="!archived && !autoInteractionPopup && selected.thread.needsAttention && !interactionRow"
        :key="'inline-' + rowKey(selected.target, selected.epoch, selected.thread.id)"
        :target-id="selected.target"
        :thread-id="selected.thread.id"
        :epoch="selected.epoch"
        :target-label="selected.label"
        :title="selected.thread.title"
        :revision="controlRevision"
        :modal="false"
        @changed="selected && interactionChanged(selected)"
        @shown="selected && markPresented(selected, $event)"
        @fail="report($event, true)"
      />
      <CentralControls
        v-if="!archived"
        :key="rowKey(selected.target, selected.epoch, selected.thread.id)"
        :target-id="selected.target"
        :thread-id="selected.thread.id"
        :epoch="selected.epoch"
        :revision="controlRevision"
        :loaded="selected.loaded"
        :draft="controlDraft"
        :images="controlImages"
        @update-images="updateImages"
        :inline-interactions="!autoInteractionPopup"
        @update-draft="updateDraft"
        v-model:templates="templates"
        @changed="controlChanged"
        @fail="report($event, true)"
        @outgoing="preview"
        @result="operationResult"
        @reviewed="reviewed"
        @interaction="selected && openInteraction(selected, $event)"
      />
      <footer class="central-status-footer">
        <span
          >上下文
          {{
            selected.thread.contextRemainingPercent == null
              ? '—'
              : selected.thread.contextRemainingPercent + '%'
          }}
          · 权限 {{ selected.thread.permissionProfile ?? '未知' }}</span
        >
        <template v-if="limits?.available">
          · 额度用量
          <span v-for="limit in limits.items" :key="limit.id"
            >{{ limit.label }}
            <span v-for="w in limit.windows" :key="w.kind">{{ w.usedPercent }}% </span></span
          >
        </template>
      </footer>
    </section>
  </div>
  <p v-if="messageError" role="alert">{{ messageError }}</p>
  <HistorySearchPanel
    v-if="historySearchOpen && selected"
    :key="rowKey(selected.target, selected.epoch, selected.thread.id)"
    :thread-id="selected.thread.id"
    :thread-api-base="threadBase"
    :archived="archived"
    :initial-query="''"
    :connected="!reconnecting"
    :can-locate="canLocate"
    @close="historySearchOpen = false"
    @locate="locateHistory"
  />
  <CentralBatch
    v-if="auxPanel === 'batch'"
    :targets="lifecycleTargets"
    :rows="rows"
    :initial-target="selectedTarget"
    :archived="archived"
    @close="auxPanel = null"
    @changed="batchChanged"
    @history="openHistory"
  />
  <CentralOperationHistory
    v-if="auxPanel === 'history'"
    :initial-target="historyTarget"
    @close="auxPanel = null"
  />
  <CentralNotificationPanel v-if="auxPanel === 'notifications'" :rows="rows" @close="auxPanel = null" />
  <CentralLifecycle
    v-if="lifecycleOpen"
    :targets="lifecycleTargets"
    :initial-target="selectedTarget"
    :row="lifecycleRow"
    :archived="archived"
    :pinned="!!lifecycleRow && isPinned(lifecycleRow)"
    :hidden="!!lifecycleRow && isHidden(lifecycleRow)"
    :preference-busy="!!lifecycleRow && !!prefs.busy.value[prefs.key(lifecycleRow)]"
    @pin="togglePreference('pins')"
    @hide="togglePreference('hidden')"
    @close="closeLifecycle"
    @completed="lifecycleCompleted"
    @fail="report($event)"
  />
  <CentralInteractions
    v-if="interactionRow"
    :key="'modal-' + rowKey(interactionRow.target, interactionRow.epoch, interactionRow.thread.id)"
    :target-id="interactionRow.target"
    :thread-id="interactionRow.thread.id"
    :epoch="interactionRow.epoch"
    :target-label="interactionRow.label"
    :title="interactionRow.thread.title"
    :revision="controlRevision"
    :modal="true"
    :automatic="interactionAutomatic"
    @changed="interactionRow && interactionChanged(interactionRow)"
    @shown="interactionRow && markPresented(interactionRow, $event)"
    @fail="report($event)"
    @close="closeInteraction()"
  />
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
.central-details {
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.central-status-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.central-aux-tools {
  display: inline-flex;
  gap: 6px;
  flex-wrap: wrap;
  margin: 5px;
}
.central-interaction-setting {
  font-size: 13px;
  color: var(--muted);
}
.central-interaction-setting summary {
  cursor: pointer;
}
.central-interaction-setting label {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.central-interaction-setting select {
  max-width: 100%;
  font-size: 16px;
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
.central-unread {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent, #467beb);
  margin-left: 6px;
}
.central-catalog-entry {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 4px;
  border-bottom: 1px solid var(--border);
}
.central-catalog-entry .catalog-row {
  flex: 1;
  min-width: 0;
  border-bottom: 0;
}
.central-quick-key {
  position: relative;
  flex: none;
  width: 38px;
  min-height: 38px;
  padding: 4px;
}
.central-quick-key .red-dot {
  position: absolute;
  right: 3px;
  top: 3px;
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
