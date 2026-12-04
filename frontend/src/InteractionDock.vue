<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, onUpdated, reactive, ref, watch } from 'vue'
import InteractionPanel from './InteractionPanel.vue'
import PendingCard from './PendingCard.vue'
import { ApiError } from './api'
import { interactionKey, sessionKey, type SessionRef } from './domain/scope'
import type { Answer, Pending } from './domain/session'
import { focusPendingAction } from './interactionFocus'
import type {
  PendingDraft,
  RequestScopeStatus,
  RequestSource,
  RequestWindowSnapshot,
} from './interactionWindows'

const props = defineProps<{
  sources: RequestSource[]
  status: (scope: SessionRef) => RequestScopeStatus
  read: (scope: SessionRef, signal: AbortSignal, current: () => boolean) => Promise<RequestWindowSnapshot>
  respond: (scope: SessionRef, request: Pending, answer: Answer, current: () => boolean) => Promise<void>
  automatic: boolean
  busy: boolean
  hostClass: string
  manualTitle: string
  closeLabel: string
}>()
const emit = defineEmits<{ resolved: []; denied: [scope: SessionRef, error: ApiError] }>()

type Group = {
  source: RequestSource
  automatic: boolean
  snapshot: RequestWindowSnapshot | null
  error: string
  windowErrors: Map<string, string>
  drafts: Map<string, PendingDraft>
  acknowledged: Set<string>
  loading: boolean
  refresh: boolean
}
const keyOf = ({ target, epoch, threadId }: SessionRef) => sessionKey(target, epoch, threadId)
const groups = reactive(new Map<string, Group>())
const hidden = reactive(new Set<string>())
const reads = new Map<string, AbortController>()
const submitting = ref<string | null>(null)
let stopped = false

const stack = ref<HTMLElement | null>(null)
type Entry = { group: Group; key: string; request?: Pending }
const windows = computed(() =>
  [...groups.values()].flatMap<Entry>((group) => {
    const requests = group.snapshot?.pending
    if (!requests?.length) {
      const key = keyOf(group.source.scope)
      return hidden.has(key) ? [] : [{ group, key, request: undefined }]
    }
    return requests.flatMap((request) => {
      const key = interactionKey(group.source.scope, request.key)
      return hidden.has(key) ? [] : [{ group, key, request }]
    })
  }),
)
const panels = new Map<string, InstanceType<typeof InteractionPanel>>()
const origins = new Map<string, HTMLElement>()
let manualFocus: { scope: string; origin: HTMLElement | null; key?: string } | null = null

function panelRef(key: string, value: unknown) {
  if (value) panels.set(key, value as InstanceType<typeof InteractionPanel>)
  else panels.delete(key)
}
function rememberFocus(key: string, event: FocusEvent) {
  const previous = event.relatedTarget
  if (previous instanceof HTMLElement && previous !== document.body && !stack.value?.contains(previous)) {
    origins.set(key, previous)
  }
}
function restoreFocus(key: string) {
  const origin = origins.get(key)
  origins.delete(key)
  if (!origin || !panels.get(key)?.element?.contains(document.activeElement)) return
  void nextTick(() => {
    if (
      origin.isConnected &&
      origin.getClientRects().length &&
      !origin.closest('[inert]') &&
      document.activeElement === document.body
    )
      origin.focus({ preventScroll: true })
  })
}
function focusManual() {
  const intent = manualFocus
  if (!intent) return
  void nextTick(async () => {
    if (manualFocus !== intent) return
    const entry = windows.value.find((entry) => keyOf(entry.group.source.scope) === intent.scope)
    const panel = entry && panels.get(entry.key)
    const active = document.activeElement
    const former = intent.key ? panels.get(intent.key)?.element : null
    if (
      active &&
      active !== document.body &&
      active !== intent.origin &&
      !former?.contains(active) &&
      !panel?.element?.contains(active)
    ) {
      manualFocus = null
      return
    }
    if (!entry || !panel) return
    intent.key = entry.key
    if (intent.origin) origins.set(entry.key, intent.origin)
    await panel.expand(false)
    if (manualFocus !== intent) return
    if (entry.request && windows.value.length === 1) focusPendingAction(panel.element)
    else panel.element?.focus({ preventScroll: true })
    if (entry.request || !entry.group.loading) manualFocus = null
  })
}
function hide(key: string) {
  hidden.add(key)
  if (hidden.size > 8192) {
    const oldest = hidden.values().next().value
    if (oldest !== undefined) hidden.delete(oldest)
  }
}
function close(entry: Entry) {
  if (submitting.value === entry.key) return
  if (manualFocus?.scope === keyOf(entry.group.source.scope)) manualFocus = null
  restoreFocus(entry.key)
  hide(entry.key)
  if (!entry.request) {
    for (const key of entry.group.source.keys) hide(interactionKey(entry.group.source.scope, key))
  }
}
function remove(group: Group, resolved = false) {
  const key = keyOf(group.source.scope)
  for (const entry of windows.value) if (entry.group === group) restoreFocus(entry.key)
  if (manualFocus?.scope === key) manualFocus = null
  reads.get(key)?.abort()
  groups.delete(key)
  if (resolved && group.snapshot?.pending.length) emit('resolved')
}
function allowed(group: Group, request: Pending) {
  return (
    !submitting.value &&
    !props.busy &&
    props.status(group.source.scope) === 'ready' &&
    !!group.snapshot?.permitted &&
    !group.snapshot.blocked &&
    !request.submitted &&
    !group.acknowledged.has(request.key) &&
    !request.responseDisabled &&
    (request.method !== 'agentMessage/asyncQuestion' || group.snapshot.messagePermitted)
  )
}
async function answer(group: Group, key: string, value: Answer) {
  const scope = group.source.scope
  const groupKey = keyOf(scope)
  const request = group.snapshot?.pending.find((item) => item.key === key)
  const id = interactionKey(scope, key)
  if (!request || hidden.has(id) || !allowed(group, request)) return
  const current = () => !stopped && groups.get(groupKey) === group && props.status(scope) === 'ready'
  submitting.value = id
  group.windowErrors.delete(key)
  try {
    await props.respond(scope, request, value, current)
    if (groups.get(groupKey) === group) group.acknowledged.add(key)
  } catch (error) {
    if (groups.get(groupKey) === group) group.windowErrors.set(key, (error as Error).message)
  } finally {
    submitting.value = null
    if (groups.get(groupKey) === group) group.refresh = true
    pump()
  }
}

function activeRequests(group: Group) {
  const source = group.source
  return (group.snapshot?.pending ?? source.keys.map((key) => ({ key }))).some(
    ({ key }) => !hidden.has(interactionKey(source.scope, key)),
  )
}
function pump() {
  if (stopped || submitting.value) return
  for (const [key, group] of groups) {
    if (reads.size >= 4) break
    if (!group.refresh || reads.has(key) || props.status(group.source.scope) !== 'ready') continue
    void load(key, group)
  }
}
async function load(key: string, group: Group) {
  const scope = group.source.scope
  const controller = new AbortController()
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
  reads.set(key, controller)
  group.refresh = false
  group.loading = true
  const current = () =>
    !stopped && !signal.aborted && groups.get(key) === group && props.status(scope) === 'ready'
  try {
    const snapshot = await props.read(scope, signal, current)
    if (!current()) return
    group.error = ''
    if (
      !snapshot.complete ||
      (snapshot.needsAttention && !snapshot.pending.length && group.snapshot?.pending.length)
    ) {
      // Keep the last verified requests and drafts through an incomplete view.
      group.snapshot = { ...snapshot, pending: group.snapshot?.pending ?? snapshot.pending, blocked: true }
      return
    }
    const actual = new Set(snapshot.pending.map((item) => item.key))
    for (const item of group.snapshot?.pending ?? []) {
      if (!actual.has(item.key)) {
        const id = interactionKey(scope, item.key)
        restoreFocus(id)
        hide(id)
        group.windowErrors.delete(item.key)
        group.drafts.delete(item.key)
        group.acknowledged.delete(item.key)
      }
    }
    if (!snapshot.needsAttention && !snapshot.pending.length) {
      for (const requestKey of group.source.keys) hide(interactionKey(scope, requestKey))
      remove(group, true)
    } else {
      for (const item of snapshot.pending) {
        if (!group.drafts.has(item.key))
          group.drafts.set(item.key, { values: Object.create(null), candidates: Object.create(null) })
      }
      group.snapshot = snapshot
    }
  } catch (error) {
    if (controller.signal.aborted || stopped || groups.get(key) !== group) return
    group.error = (error as Error).message
    if (group.snapshot) group.snapshot = { ...group.snapshot, blocked: true }
    if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
      for (const requestKey of group.source.keys) hide(interactionKey(scope, requestKey))
      hide(keyOf(scope))
      remove(group)
      emit('denied', scope, error)
    }
  } finally {
    if (reads.get(key) === controller) reads.delete(key)
    group.loading = false
    focusManual()
    pump()
  }
}
function add(source: RequestSource, automatic: boolean) {
  groups.set(keyOf(source.scope), {
    source,
    automatic,
    snapshot: null,
    error: '',
    windowErrors: new Map(),
    drafts: new Map(),
    acknowledged: new Set(),
    loading: false,
    refresh: true,
  })
}
function sync() {
  const byKey = new Map(props.sources.map((source) => [keyOf(source.scope), source]))
  for (const [key, group] of groups) {
    const status = props.status(group.source.scope)
    if (status === 'gone' || status === 'done' || (!props.automatic && group.automatic)) {
      remove(group, status === 'done')
      continue
    }
    if (status === 'waiting') {
      reads.get(key)?.abort()
      group.refresh = true
    }
    const source = byKey.get(key)
    if (source) {
      if (
        source.revision !== group.source.revision &&
        (activeRequests(group) ||
          (!hidden.has(keyOf(source.scope)) && !group.snapshot?.pending.length) ||
          source.keys.some((key) => !hidden.has(interactionKey(source.scope, key))))
      )
        group.refresh = true
      group.source = source
    }
  }
  if (
    props.automatic &&
    document.visibilityState === 'visible' &&
    ![...document.querySelectorAll('.modal-scrim, .rail-drawer')].some((item) => item.getClientRects().length)
  ) {
    for (const source of props.sources) {
      if (
        !groups.has(keyOf(source.scope)) &&
        props.status(source.scope) === 'ready' &&
        source.keys.some((key) => !hidden.has(interactionKey(source.scope, key)))
      )
        add(source, true)
    }
  }
  pump()
}
function open(source: RequestSource, trigger?: HTMLElement | null) {
  const key = keyOf(source.scope)
  const group = groups.get(key)
  for (const request of group?.snapshot?.pending ?? [])
    hidden.delete(interactionKey(source.scope, request.key))
  for (const requestKey of source.keys) hidden.delete(interactionKey(source.scope, requestKey))
  hidden.delete(key)
  const previous = document.activeElement
  manualFocus = { scope: key, origin: trigger ?? (previous instanceof HTMLElement ? previous : null) }
  if (group) {
    group.automatic = false
    group.refresh = true
  } else add(source, false)
  pump()
  focusManual()
}
function clear() {
  manualFocus = null
  for (const controller of reads.values()) controller.abort()
  reads.clear()
  origins.clear()
  groups.clear()
  hidden.clear()
}

const overlayStyle = ref<Record<string, string>>()
let observer: ResizeObserver | undefined
let observedEditor: HTMLElement | null = null
let frame = 0
let timer = 0
function updateBounds() {
  if (!stack.value) return
  const editor =
    [
      ...document.querySelectorAll<HTMLElement>('.composer .composer-input, .catalog-chat .composer-input'),
    ].find((element) => element.getClientRects().length) ?? null
  if (observedEditor !== editor) {
    if (observedEditor) observer?.unobserve(observedEditor)
    observedEditor = editor
    if (editor) observer?.observe(editor)
  }
  const vp = window.visualViewport
  const visual = vp && Math.abs(vp.scale - 1) < 0.01 ? vp : null
  const top = visual?.offsetTop ?? 0
  const left = visual?.offsetLeft ?? 0
  const rect = editor?.getBoundingClientRect()
  const bottom = Math.min(top + (visual?.height ?? innerHeight), rect?.top ?? innerHeight) - 8
  const start = Math.max(left + 8, rect?.left ?? left + 8)
  const end = Math.min(left + (visual?.width ?? innerWidth) - 8, rect?.right ?? innerWidth - 8)
  const width = Math.max(0, Math.min(560, end - start))
  const next = {
    '--interaction-max-height': Math.max(0, Math.min(500, Math.floor(bottom - top - 8))) + 'px',
    '--interaction-bottom': Math.ceil(innerHeight - bottom) + 'px',
    '--interaction-left': Math.round(start + (end - start - width) / 2) + 'px',
    '--interaction-width': Math.floor(width) + 'px',
  }
  if (JSON.stringify(next) !== JSON.stringify(overlayStyle.value)) overlayStyle.value = next
}
function scheduleBounds() {
  if (frame) return
  frame = requestAnimationFrame(() => {
    frame = 0
    updateBounds()
  })
}
watch(() => [props.sources, ...[...groups.values()].map(({ source }) => props.status(source.scope))], sync, {
  flush: 'post',
})
watch(
  () => props.automatic,
  () => {
    hidden.clear()
    sync()
  },
  { flush: 'post' },
)
onMounted(() => {
  observer = new ResizeObserver(scheduleBounds)
  observer.observe(document.documentElement)
  document.addEventListener('focusin', scheduleBounds)
  document.addEventListener('visibilitychange', sync)
  window.addEventListener('resize', scheduleBounds)
  window.addEventListener('scroll', scheduleBounds, true)
  window.visualViewport?.addEventListener('resize', scheduleBounds)
  window.visualViewport?.addEventListener('scroll', scheduleBounds)
  timer = window.setInterval(() => {
    for (const group of groups.values()) if (activeRequests(group) || !group.snapshot) group.refresh = true
    sync()
  }, 3000)
  sync()
  scheduleBounds()
})
onUpdated(scheduleBounds)
onBeforeUnmount(() => {
  stopped = true
  clear()
  observer?.disconnect()
  clearInterval(timer)
  cancelAnimationFrame(frame)
  document.removeEventListener('focusin', scheduleBounds)
  document.removeEventListener('visibilitychange', sync)
  window.removeEventListener('resize', scheduleBounds)
  window.removeEventListener('scroll', scheduleBounds, true)
  window.visualViewport?.removeEventListener('resize', scheduleBounds)
  window.visualViewport?.removeEventListener('scroll', scheduleBounds)
})
defineExpose({ open, clear, visible: computed(() => windows.value.length > 0) })
</script>

<template>
  <div
    v-if="windows.length"
    ref="stack"
    class="interaction-window-stack"
    :class="{ 'multiple-interactions': windows.length > 1 }"
    :style="overlayStyle"
  >
    <InteractionPanel
      v-for="entry in windows"
      :key="entry.key"
      :ref="(panel) => panelRef(entry.key, panel)"
      :host-class="hostClass"
      panel-class="quick-dialog"
      :automatic="entry.group.automatic"
      :stacked="windows.length > 1"
      :title="entry.group.automatic ? '待处理交互' : manualTitle"
      :accessible-label="
        windows.length > 1 && entry.request
          ? entry.request.title +
            ' · ' +
            entry.group.source.title +
            (entry.group.source.environment ? ' · ' + entry.group.source.environment : '')
          : undefined
      "
      :subtitle="[entry.group.source.environment, entry.group.source.title].filter(Boolean).join(' · ')"
      :notification-title="
        entry.request?.submitted || (entry.request && entry.group.acknowledged.has(entry.request.key))
          ? '已提交，等待确认'
          : entry.request?.title
      "
      :notification-source="
        [entry.group.source.title, entry.group.source.environment].filter(Boolean).join(' · ')
      "
      :quick-request="entry.request"
      :quick-answer-disabled="!entry.request || !allowed(entry.group, entry.request)"
      :disabled="submitting === entry.key"
      :close-label="closeLabel"
      @close="close(entry)"
      @focusin="rememberFocus(entry.key, $event)"
      @keydown.esc.stop.prevent="close(entry)"
      @quick-answer="(key, value) => answer(entry.group, key, value)"
    >
      <p v-if="entry.group.error" class="error" role="alert">{{ entry.group.error }}</p>
      <p v-if="entry.group.loading && !entry.group.snapshot" class="muted">正在核对请求…</p>
      <p v-if="status(entry.group.source.scope) === 'waiting'" class="muted">连接恢复后将重新核对请求。</p>
      <p v-if="entry.group.snapshot?.blocked" class="muted">请求或操作结果待核对。</p>
      <template v-if="entry.request">
        <p v-if="entry.group.windowErrors.get(entry.request.key)" class="error" role="alert">
          {{ entry.group.windowErrors.get(entry.request.key) }}
        </p>
        <PendingCard
          :request="
            entry.group.acknowledged.has(entry.request.key)
              ? { ...entry.request, submitted: true }
              : entry.request
          "
          :draft="entry.group.drafts.get(entry.request.key)"
          :disabled="!allowed(entry.group, entry.request)"
          :source-session="entry.group.source.title"
          :source-environment="entry.group.source.environment"
          :source-thread-id="entry.group.source.scope.threadId"
          @answer="answer(entry.group, entry.request!.key, $event)"
        />
      </template>
      <p v-else-if="entry.group.snapshot && !entry.group.loading" class="dialog-empty">
        后台尚未提供可响应请求，请稍候或在原终端处理。
      </p>
    </InteractionPanel>
  </div>
</template>
