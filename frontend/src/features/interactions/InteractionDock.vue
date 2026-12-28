<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowReactive, watch, markRaw } from 'vue'
import InteractionPanel from './InteractionPanel.vue'
import { useDockFocus } from './useDockFocus'
import { useDockLayout } from './useDockLayout'
import { keyOf, type Entry, type Group } from './dock'
import PendingCard from './PendingCard.vue'
import { ApiError } from '../../shared/requestFailure'
import { interactionKey, type SessionRef } from '../../domain/scope'
import type { Answer, Pending } from '../../domain/session'
import type { CommandRecord, OperationState } from '../../domain/operation'
import {
  INTERACTION_REFRESH_MS,
  UNKNOWN_INTERACTION,
  canDismissAsync,
  dismissQuestion,
  interactionCards,
  InteractionChanged,
  interactionIssue,
  questionSummary,
  reuseInteractionSnapshot,
  sameAnswerRequest,
  sameRequestKeys,
} from '../../domain/interactionWindows'
import type {
  RequestScopeStatus,
  RequestSource,
  RequestWindowSnapshot,
} from '../../domain/interactionWindows'

const props = defineProps<{
  sources: RequestSource[]
  status: (scope: SessionRef) => RequestScopeStatus
  read: (scope: SessionRef, signal: AbortSignal, current: () => boolean) => Promise<RequestWindowSnapshot>
  responseState: (scope: SessionRef, key: string) => OperationState | undefined
  respond: (
    scope: SessionRef,
    request: Pending,
    answer: Answer,
    current: () => boolean,
  ) => Promise<CommandRecord>
  previewQueued?: (scope: SessionRef, request: Pending, answer: Answer) => (() => void) | undefined
  automatic: (scope: SessionRef) => boolean
  canNotify: (scope: SessionRef) => boolean
  busy: boolean
  layoutKey?: string
}>()
const emit = defineEmits<{ resolved: []; denied: [scope: SessionRef, error: ApiError] }>()

const groups = reactive(new Map<string, Group>())
const hidden = reactive(new Set<string>())
const reads = new Map<string, AbortController>()
const submitting = ref<string | null>(null)
const deferredAnswers = shallowReactive(
  new Map<string, { group: Group; request: Pending; value: Answer; clearPreview?: () => void }>(),
)
const visibleDeferred = computed(() =>
  [...deferredAnswers].filter(([, answer]) => props.canNotify(answer.group.source.scope)),
)
let stopped = false
// Environment revisions also advance for unrelated transcript and quota
// events. Coalesce unchanged-request refreshes; key changes and reconnects
// still bypass the interval, and submit always performs a fresh verification.
let refreshTimer = 0

function showWindow({ scope }: RequestSource) {
  return props.canNotify(scope) && props.automatic(scope)
}
function isDelivering(id: string) {
  return deferredAnswers.has(id) || submitting.value === id
}
const windows = computed(() =>
  [...groups.values()].flatMap<Entry>((group) => {
    if (!showWindow(group.source)) return []
    const requests = group.snapshot?.pending
    if (!requests?.length) {
      const key = keyOf(group.source.scope)
      // Automatic banners appear as a complete card, not a temporary header
      // followed by another mounted panel when the verified snapshot arrives.
      if (!group.snapshot && group.automatic && !group.error) return []
      return hidden.has(key) ? [] : [{ group, key, request: undefined }]
    }
    return requests.flatMap((request) => {
      const key = interactionKey(group.source.scope, request.key)
      const response = props.responseState(group.source.scope, request.key)
      return hidden.has(key) || isDelivering(key) || response === 'confirmed'
        ? []
        : interactionCards(request, group.drafts.get(request.key)).map((card) => ({
            ...card,
            group,
            key: interactionKey(group.source.scope, card.key),
            response,
          }))
    })
  }),
)
const { stack, panelMode, answerInputOpen, answerInWorkspace, shortPanel, overlayStyle, holdBounds } =
  useDockLayout(
    () => windows.value.length,
    () => deferredAnswers.size,
    () => props.layoutKey,
  )
const {
  front,
  panelRef,
  rememberFocus,
  restoreFocus,
  bringForward,
  beginManual,
  cancelManual,
  focusManual,
  clearFocus,
} = useDockFocus(windows, stack)
const previews = computed(() => {
  const index = windows.value.findIndex((entry) => entry.key === front.value?.key)
  if (index < 0) return []
  return [...windows.value.slice(index + 1), ...windows.value.slice(0, index)].slice(0, 2)
})
const queued = computed(() => Math.max(0, windows.value.length - 1 - previews.value.length))
const visiblePreviews = computed(() => (panelMode.value && shortPanel.value ? [] : previews.value))
watch(
  () => front.value?.key,
  () => {
    panelMode.value = null
  },
  { flush: 'sync' },
)

function setPanelMode(key: string, mode: typeof panelMode.value) {
  if (front.value?.key === key) panelMode.value = mode
}

function previewTitle(entry: Entry) {
  const title = questionSummary(entry.request) || (entry.request?.title ?? '待处理交互')
  if (entry.response === 'unknown') return '结果待核对 · ' + title
  if (entry.request && entry.group.windowErrors.has(entry.request.key)) return '提交未完成 · ' + title
  if (entry.request?.submitted || entry.response) return '已提交，等待确认'
  return title
}
function requestError(entry: Entry) {
  return entry.response === 'unknown'
    ? UNKNOWN_INTERACTION
    : entry.request && entry.group.windowErrors.get(entry.request.key)
}

function hide(key: string) {
  hidden.add(key)
  if (hidden.size > 8192) {
    const oldest = hidden.values().next().value
    if (oldest !== undefined) hidden.delete(oldest)
  }
}
function close(entry: Entry) {
  const id = entry.request ? interactionKey(entry.group.source.scope, entry.request.key) : entry.key
  if (submitting.value === id) return
  cancelManual(keyOf(entry.group.source.scope))
  restoreFocus(entry.key)
  if (entry.request && dismissQuestion(entry, entry.group.drafts.get(entry.request.key))) return
  hide(id)
  if (!entry.request) {
    for (const key of entry.group.source.keys) hide(interactionKey(entry.group.source.scope, key))
  }
}
function remove(group: Group, resolved = false) {
  const key = keyOf(group.source.scope)
  for (const entry of windows.value) if (entry.group === group) restoreFocus(entry.key)
  cancelManual(key)
  reads.get(key)?.abort()
  cancelGroupAnswers(group)
  groups.delete(key)
  if (resolved && group.snapshot?.pending.length) emit('resolved')
}
watch(
  () =>
    [...groups.values()].flatMap((group) =>
      (group.snapshot?.pending ?? []).flatMap((item) =>
        !item.dismissVersion && props.responseState(group.source.scope, item.key) === 'confirmed'
          ? [interactionKey(group.source.scope, item.key)]
          : [],
      ),
    ),
  (keys) => {
    for (const key of keys) {
      if (hidden.has(key)) continue
      restoreFocus(key)
      hide(key)
    }
  },
)
watch(
  () =>
    [...groups.values()].flatMap((group) =>
      [...group.drafts].flatMap(([key, draft]) =>
        draft.receiptNotice ? [{ group, key, notice: draft.receiptNotice }] : [],
      ),
    ),
  (updates) => {
    for (const { group, key, notice } of updates) {
      group.windowErrors.set(key, notice)
      hidden.delete(interactionKey(group.source.scope, key))
      group.refresh = group.urgent = group.mustVerify = true
      delete group.drafts.get(key)?.receiptNotice
    }
    if (updates.length) pump()
  },
)
function canUseRequest(group: Group, request: Pending, status = group.lastStatus) {
  return (
    !submitting.value &&
    !props.busy &&
    !group.mustVerify &&
    status === 'ready' &&
    !!group.snapshot?.permitted &&
    !group.snapshot.blocked &&
    !request.submitted &&
    !props.responseState(group.source.scope, request.key) &&
    (request.method !== 'agentMessage/asyncQuestion' || group.snapshot.messagePermitted)
  )
}
function canDeferAnswer(group: Group, request: Pending) {
  return (
    request.method === 'agentMessage/asyncQuestion' &&
    !interactionIssue(request) &&
    !!request.responseDisabled &&
    !!group.snapshot?.pending.some((item) => item.blocking !== false)
  )
}
function removeDeferred(id: string) {
  deferredAnswers.get(id)?.clearPreview?.()
  return deferredAnswers.delete(id)
}
function cancelGroupAnswers(group: Group, reason?: string) {
  for (const [id, answer] of deferredAnswers) {
    if (answer.group !== group) continue
    removeDeferred(id)
    if (reason) group.windowErrors.set(answer.request.key, reason)
  }
}
function answer(group: Group, key: string, value: Answer) {
  const scope = group.source.scope
  const request = group.snapshot?.pending.find((item) => item.key === key)
  const id = interactionKey(scope, key)
  if (
    !request ||
    isDelivering(id) ||
    front.value?.group !== group ||
    front.value.request?.key !== key ||
    !canUseRequest(group, request, props.status(scope))
  )
    return
  if (value.dismiss) {
    // Another pending approval may prevent a reply, but closing this
    // individual question neither sends user input nor queues an answer.
    if (canDismissAsync(request)) void submitAnswer(group, request, value)
  } else if (interactionIssue(request)) return
  else if (request.responseDisabled) {
    if (canDeferAnswer(group, request)) {
      restoreFocus(id)
      group.notices.delete(key)
      group.windowErrors.delete(key)
      deferredAnswers.set(id, {
        group,
        request,
        value,
        clearPreview: props.previewQueued?.(scope, request, value),
      })
    }
  } else void submitAnswer(group, request, value)
}
function sendDeferredAnswer() {
  for (const [id, { group, request, value }] of deferredAnswers) {
    const current = group.snapshot?.pending.find(({ key }) => key === request.key)
    if (
      !current ||
      !canUseRequest(group, current, props.status(group.source.scope)) ||
      current.responseDisabled
    )
      continue
    removeDeferred(id)
    // The temporary block can clear while this exact signed question remains
    // unchanged. Everything else, including the signature, must still match.
    if (
      request.contextVersion !== current.contextVersion ||
      !sameAnswerRequest({ ...request, responseDisabled: current.responseDisabled }, current)
    ) {
      group.notices.set(request.key, '排队答案未发送，请按最新内容作答。')
      continue
    }
    // Submit once through the same fresh read and operation journal as a direct answer.
    void submitAnswer(group, current, value)
    break
  }
}
async function submitAnswer(group: Group, request: Pending, value: Answer) {
  const scope = group.source.scope
  const groupKey = keyOf(scope)
  const { key } = request
  const id = interactionKey(scope, key)
  const version = value.dismiss ? 'dismissVersion' : 'contextVersion'
  const current = () =>
    !stopped &&
    groups.get(groupKey) === group &&
    props.status(scope) === 'ready' &&
    group.source.keys.includes(key) &&
    group.snapshot?.pending.some((item) => item.key === key && item[version] === request[version]) === true
  // Hide the card immediately while keeping the verified scope and draft alive.
  // Only a successful receipt or upstream resolution keeps it dismissed.
  restoreFocus(id)
  submitting.value = id
  reads.get(groupKey)?.abort()
  group.mustVerify = true
  group.notices.delete(key)
  group.windowErrors.delete(key)
  let confirmed = false
  try {
    const result = await props.respond(scope, request, value, current)
    if (groups.get(groupKey) === group) {
      if (result.state === 'confirmed') {
        confirmed = true
        // The signed receipt hides only this revision. An edit can reuse the ID.
        if (!value.dismiss) hide(id)
        emit('resolved')
      } else if (result.state === 'awaiting_confirmation' || result.state === 'submitting') {
        // The pending index still shows the request until upstream resolves it.
        if (!value.dismiss) hide(id)
      }
    }
  } catch (error) {
    if (groups.get(groupKey) === group) {
      if (error instanceof InteractionChanged && props.responseState(scope, key) !== 'unknown')
        group.notices.set(key, error.message)
      else group.windowErrors.set(key, (error as Error).message)
    }
  } finally {
    submitting.value = null
    if (groups.get(groupKey) === group) {
      group.refresh =
        !confirmed ||
        activeRequests(group) ||
        group.source.keys.some((requestKey) => !hidden.has(interactionKey(scope, requestKey)))
      group.urgent = group.refresh
    }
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
  clearTimeout(refreshTimer)
  refreshTimer = 0
  if (stopped || submitting.value || document.visibilityState === 'hidden') return
  let next = Infinity
  const now = Date.now()
  for (const [key, group] of groups) {
    if (reads.size >= 4) break
    if (!group.refresh || reads.has(key) || props.status(group.source.scope) !== 'ready') continue
    const due = group.urgent ? now : group.lastReadAt + INTERACTION_REFRESH_MS
    if (due > now) {
      next = Math.min(next, due)
      continue
    }
    void load(key, group)
  }
  if (Number.isFinite(next)) refreshTimer = window.setTimeout(pump, Math.max(1, next - Date.now()))
}
function updateSnapshot(group: Group, snapshot: RequestWindowSnapshot) {
  const next = reuseInteractionSnapshot(group.snapshot, snapshot)
  if (next !== group.snapshot) group.snapshot = markRaw(next)
}
async function load(key: string, group: Group) {
  const scope = group.source.scope
  const controller = new AbortController()
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
  reads.set(key, controller)
  const startedKeys = [...group.source.keys]
  group.refresh = false
  group.urgent = false
  group.lastReadAt = Date.now()
  group.loading = true
  const current = () =>
    !stopped && !signal.aborted && groups.get(key) === group && props.status(scope) === 'ready'
  try {
    const snapshot = await props.read(scope, signal, current)
    if (!current()) return
    if (!sameRequestKeys(startedKeys, group.source.keys)) {
      // The result belongs to an earlier pending index; never re-enable a
      // request from that snapshot. A new read is already queued.
      group.refresh = true
      group.urgent = true
      return
    }
    group.error = ''
    if (
      !snapshot.complete ||
      (snapshot.needsAttention && !snapshot.pending.length && group.snapshot?.pending.length)
    ) {
      // Keep the last verified requests and drafts through an incomplete view.
      updateSnapshot(group, {
        ...snapshot,
        pending: group.snapshot?.pending ?? snapshot.pending,
        blocked: true,
      })
      return
    }
    const actual = new Set(snapshot.pending.map((item) => item.key))
    for (const item of group.snapshot?.pending ?? []) {
      if (!actual.has(item.key)) {
        const id = interactionKey(scope, item.key)
        restoreFocus(id)
        removeDeferred(id)
        hide(id)
        group.notices.delete(item.key)
        group.windowErrors.delete(item.key)
        group.drafts.delete(item.key)
      }
    }
    if (!snapshot.needsAttention && !snapshot.pending.length) {
      for (const requestKey of group.source.keys) hide(interactionKey(scope, requestKey))
      remove(group, true)
    } else {
      for (const item of snapshot.pending) {
        const previous = group.snapshot?.pending.find((request) => request.key === item.key)
        const changed = !!previous && previous.contextVersion !== item.contextVersion
        if (changed) {
          const queued = removeDeferred(interactionKey(scope, item.key))
          if (queued && !item.submitted) group.notices.set(item.key, '排队答案未发送，请按最新内容作答。')
        }
        const draft = snapshot.drafts?.get(item.key)
        if (draft) group.drafts.set(item.key, draft)
        else if (changed || !group.drafts.has(item.key))
          group.drafts.set(item.key, {
            values: Object.create(null),
            candidates: Object.create(null),
            changed,
          })
      }
      updateSnapshot(group, snapshot)
      group.mustVerify = false
    }
  } catch (error) {
    if (controller.signal.aborted || stopped || groups.get(key) !== group) return
    group.error = (error as Error).message
    if (group.snapshot) updateSnapshot(group, { ...group.snapshot, blocked: true })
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
    sendDeferredAnswer()
    pump()
  }
}
function add(source: RequestSource, automatic: boolean) {
  groups.set(keyOf(source.scope), {
    source: { ...source, keys: [...source.keys] },
    automatic,
    snapshot: null,
    error: '',
    notices: new Map(),
    windowErrors: new Map(),
    drafts: new Map(),
    loading: false,
    refresh: true,
    urgent: true,
    mustVerify: true,
    lastReadAt: 0,
    lastStatus: props.status(source.scope),
  })
}
function hasDelivery(group: Group) {
  if ([...deferredAnswers.values()].some((answer) => answer.group === group)) return true
  return (
    !!submitting.value &&
    group.snapshot?.pending.some(({ key }) => interactionKey(group.source.scope, key) === submitting.value)
  )
}
function sync() {
  const byKey = new Map(props.sources.map((source) => [keyOf(source.scope), source]))
  for (const [key, group] of groups) {
    const status = props.status(group.source.scope)
    // Changing presentation must not cancel an explicitly queued or submitting answer.
    if (status === 'gone' || status === 'done' || (!showWindow(group.source) && !hasDelivery(group))) {
      remove(group, status === 'done')
      continue
    }
    if (status === 'waiting') {
      reads.get(key)?.abort()
      group.refresh = true
      group.mustVerify = true
      cancelGroupAnswers(group, '连接或登录状态已变化，答案已保留，请重新提交。')
    } else if (group.lastStatus === 'waiting') {
      group.refresh = true
      group.urgent = true
    }
    group.lastStatus = status
    const source = byKey.get(key)
    if (source) {
      const keysChanged = !sameRequestKeys(source.keys, group.source.keys)
      if (keysChanged && status === 'ready' && !source.uncertain) {
        // An authoritative complete pending index can retire an individual
        // request even while other requests in the same thread remain.
        for (const requestKey of group.source.keys) {
          if (source.keys.includes(requestKey)) continue
          const id = interactionKey(source.scope, requestKey)
          restoreFocus(id)
          removeDeferred(id)
          hide(id)
        }
      }
      const visible =
        activeRequests(group) ||
        (!hidden.has(keyOf(source.scope)) && !group.snapshot?.pending.length) ||
        source.keys.some((requestKey) => !hidden.has(interactionKey(source.scope, requestKey)))
      if ((keysChanged || source.revision !== group.source.revision) && visible) {
        group.refresh = true
        if (keysChanged) {
          group.urgent = true
          group.mustVerify = true
        }
      }
      // Only update presentation fields if they actually changed. Mutating
      // our own revision marker does not invalidate the rendered cards.
      group.source.revision = source.revision
      if (keysChanged) group.source.keys = [...source.keys]
      if (group.source.title !== source.title) group.source.title = source.title
      if (group.source.environment !== source.environment) group.source.environment = source.environment
    }
  }
  if (document.visibilityState === 'visible') {
    const candidates = props.sources.filter(
      (source) =>
        showWindow(source) &&
        !groups.has(keyOf(source.scope)) &&
        props.status(source.scope) === 'ready' &&
        source.keys.some((key) => !hidden.has(interactionKey(source.scope, key))),
    )
    // A modal layout query is necessary only before opening a new window,
    // not on every unrelated transcript or usage revision.
    if (
      candidates.length &&
      ![...document.querySelectorAll('.modal-scrim, .rail-drawer')].some(
        (item) => item.getClientRects().length,
      )
    ) {
      for (const source of candidates) add(source, true)
    }
  }
  pump()
}
function open(source: RequestSource, trigger?: HTMLElement | null) {
  if (!showWindow(source)) return
  const key = keyOf(source.scope)
  const group = groups.get(key)
  for (const request of group?.snapshot?.pending ?? [])
    hidden.delete(interactionKey(source.scope, request.key))
  for (const requestKey of source.keys) hidden.delete(interactionKey(source.scope, requestKey))
  hidden.delete(key)
  beginManual(key, trigger)
  if (group) {
    group.automatic = false
    group.refresh = true
    group.urgent = true
  } else add(source, false)
  pump()
  focusManual()
}
function clear() {
  clearFocus()
  for (const controller of reads.values()) controller.abort()
  reads.clear()
  clearTimeout(refreshTimer)
  refreshTimer = 0
  groups.clear()
  hidden.clear()
  for (const id of deferredAnswers.keys()) removeDeferred(id)
}

watch(
  [
    () => props.sources,
    () => JSON.stringify([...groups.values()].map(({ source }) => props.status(source.scope))),
  ],
  sync,
  { flush: 'post' },
)
watch(
  () => props.busy,
  (busy) => {
    if (!busy) sendDeferredAnswer()
  },
  { flush: 'post' },
)
function popupMode({ scope }: RequestSource) {
  return props.canNotify(scope) ? Number(props.automatic(scope)) : '-'
}
watch(() => props.sources.map(popupMode).join(''), sync, { flush: 'post' })
let timer = 0
onMounted(() => {
  document.addEventListener('visibilitychange', sync)
  timer = window.setInterval(() => {
    for (const group of groups.values()) if (activeRequests(group) || !group.snapshot) group.refresh = true
    sync()
  }, INTERACTION_REFRESH_MS)
  sync()
})
onBeforeUnmount(() => {
  stopped = true
  clear()
  clearInterval(timer)
  document.removeEventListener('visibilitychange', sync)
})
function dismissFront() {
  if (!front.value) return false
  close(front.value)
  return true
}
defineExpose({ open, clear, dismissFront, isDelivering })
</script>

<template>
  <div
    v-if="front || visibleDeferred.length"
    ref="stack"
    class="interaction-window-stack"
    :class="{
      'interaction-answer-in-workspace': answerInputOpen && answerInWorkspace,
      'interaction-compact': shortPanel,
    }"
    :style="{ ...overlayStyle, '--interaction-stack-depth': visiblePreviews.length }"
    @pointerdown.capture="holdBounds"
  >
    <InteractionPanel
      v-for="entry in front ? [front] : []"
      :key="entry.key"
      :ref="(panel) => panelRef(entry.key, panel)"
      title="待处理交互"
      :accessible-label="
        windows.length > 1 && entry.request
          ? entry.request.title + ' · ' + entry.group.source.title + ' · ' + entry.group.source.environment
          : undefined
      "
      :subtitle="[entry.group.source.environment, entry.group.source.title].filter(Boolean).join(' · ')"
      :notification-title="
        [
          entry.request?.approvalSource === 'subAgent' ? '子代理' : '',
          entry.group.source.title,
          entry.group.source.environment,
        ]
          .filter(Boolean)
          .join(' · ')
      "
      :quick-request="entry.request"
      :quick-answer-disabled="!entry.request || !canUseRequest(entry.group, entry.request)"
      :status-text="
        requestError(entry) ||
        (entry.request?.submitted && '已提交，等待确认') ||
        (entry.request && entry.group.notices.get(entry.request.key)) ||
        entry.group.error ||
        (entry.request && interactionIssue(entry.request)) ||
        (entry.response
          ? '已提交，等待确认'
          : entry.group.lastStatus === 'waiting'
            ? '请求状态待核对，暂时无法提交。'
            : entry.group.snapshot?.blocked
              ? '请求或操作结果待核对。'
              : !entry.group.snapshot && entry.group.loading
                ? '正在核对请求…'
                : '')
      "
      @close="close(entry)"
      @focusin="rememberFocus(entry.key, $event)"
      @keydown.esc.stop.prevent="close(entry)"
      @quick-answer="(key, value) => answer(entry.group, key, value)"
      @panel-mode="setPanelMode(entry.key, $event)"
    >
      <template #default="{ openDetails }">
        <p v-if="entry.group.error" class="error" role="alert">{{ entry.group.error }}</p>
        <p v-if="!entry.group.snapshot && entry.group.loading" class="muted">正在核对请求…</p>
        <p v-if="entry.group.lastStatus === 'waiting'" class="muted">请求状态待核对，暂时无法提交。</p>
        <p v-if="entry.group.snapshot?.blocked" class="muted">请求或操作结果待核对。</p>
        <template v-if="entry.request">
          <p v-if="requestError(entry)" class="error" role="alert">{{ requestError(entry) }}</p>
          <p v-else-if="entry.group.notices.get(entry.request.key)" class="muted" role="status">
            {{ entry.group.notices.get(entry.request.key) }}
          </p>
          <PendingCard
            :key="entry.request.contextVersion ?? ''"
            :request="entry.response ? { ...entry.request, submitted: true } : entry.request"
            :batch="entry.batch"
            :draft="entry.group.drafts.get(entry.request.key)"
            :open-details="openDetails"
            :disabled="!canUseRequest(entry.group, entry.request)"
            :defer-answer="canDeferAnswer(entry.group, entry.request)"
            :source-session="entry.group.source.title"
            :source-environment="entry.group.source.environment"
            :source-thread-id="entry.group.source.scope.threadId"
            @answer="answer(entry.group, entry.request!.key, $event)"
          />
        </template>
        <p v-else-if="entry.group.snapshot && !entry.group.loading" class="dialog-empty">
          后台尚未提供可响应请求，请稍候或在原终端处理。
        </p>
      </template>
    </InteractionPanel>
    <button
      v-for="(entry, index) in visiblePreviews"
      :key="entry.key"
      type="button"
      class="interaction-stack-preview"
      :style="{ '--interaction-preview-index': index + 1 }"
      :aria-label="
        '显示 ' +
        [previewTitle(entry), entry.group.source.title, entry.group.source.environment]
          .filter(Boolean)
          .join(' · ')
      "
      @click="bringForward(entry)"
    >
      <span class="interaction-stack-copy">
        <strong>{{ previewTitle(entry) }}</strong>
        <small>{{
          [entry.group.source.title, entry.group.source.environment].filter(Boolean).join(' · ')
        }}</small>
      </span>
      <small v-if="queued && index === previews.length - 1" class="interaction-stack-more">
        另有 {{ queued }} 项
      </small>
    </button>
    <div v-for="[id, { group }] in visibleDeferred" :key="id" class="interaction-deferred-answer">
      <span class="small" role="status" :title="group.source.title">答案将在会话可接收时发送</span>
      <button type="button" class="outline" @click="removeDeferred(id)">取消排队</button>
    </div>
  </div>
</template>
