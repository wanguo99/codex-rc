import { computed, onBeforeUnmount, onMounted, reactive, watch, markRaw, shallowReactive } from 'vue'
import type { Pending } from '../../domain/session'
import { ApiError } from '../../shared/requestFailure'
import { interactionKey, type SessionRef } from '../../domain/scope'
import {
  INTERACTION_REFRESH_MS,
  InteractionUnavailable,
  dismissQuestion,
  interactionCards,
  reuseInteractionSnapshot,
  sameRequestKeys,
  sameDraftContext,
  validContextVersion,
  type RequestSource,
  type RequestWindowSnapshot,
} from '../../domain/interactionWindows'
import { keyOf, type DockProps, type Group, type Entry } from './dock'
import { useDockLayout } from './useDockLayout'
import { useDockFocus } from './useDockFocus'
import { useDockDelivery } from './useDockDelivery'

export function useDock(
  props: DockProps,
  onResolved: () => void,
  denied: (scope: SessionRef, error: ApiError) => void,
) {
  const groups = reactive(new Map<string, Group>())
  const hidden = reactive(new Set<string>())
  // An answer and a dismissal use different signed versions. Neither
  // can hide another request that reuses a short key.
  const retiring = shallowReactive(
    new Map<
      string,
      { scope: SessionRef; key: string; revision?: number; version?: string | null; answer?: boolean }
    >(),
  )
  const reads = new Map<string, AbortController>()
  let stopped = false
  // Environment revisions also advance for unrelated transcript and quota
  // events. Coalesce unchanged-request refreshes; key changes and reconnects
  // still bypass the interval, and submit always performs a fresh verification.
  let refreshTimer = 0

  const delivery = useDockDelivery(props, {
    groups,
    hidden,
    reads,
    activeRequests,
    hide,
    pump,
    resolved: onResolved,
    front: () => front.value,
    restoreFocus: (id) => restoreFocus(id),
  })
  const { submitting, removeDeferred, sendDeferredAnswer, cancelGroupAnswers, isDelivering, hasDelivery } =
    delivery
  function showWindow({ scope }: RequestSource) {
    return props.canNotify(scope) && props.automatic(scope)
  }
  const windows = computed(() =>
    [...groups.values()].flatMap<Entry>((group) => {
      if (!showWindow(group.source)) return []
      const requests = group.snapshot?.pending
      if (!requests?.length) {
        if (group.lastStatus === 'preview' && !group.unavailable) return []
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

  const layout = useDockLayout(
    () => windows.value.length,
    delivery.deferredCount,
    () => props.layoutKey,
  )
  const { panelMode, shortPanel } = layout
  const focus = useDockFocus(windows, layout.stack)
  const { front, restoreFocus, beginManual, cancelManual, focusManual, clearFocus } = focus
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

  function hide(key: string, group?: Group, item?: Pending) {
    retiring.delete(key)
    hidden.add(key)
    // A replacement index can arrive before the HTTP receipt. Recheck
    // once on the usual timer even if the revision did not change again.
    if (group && item)
      retiring.set(key, {
        scope: group.source.scope,
        key: item.key,
        version: item.contextVersion,
        answer: true,
      })
    if (hidden.size > 8192) {
      const oldest = hidden.values().next().value
      if (oldest !== undefined) {
        hidden.delete(oldest)
        retiring.delete(oldest)
      }
    }
  }
  function retire(group: Group, key: string) {
    const { scope } = group.source
    const id = interactionKey(scope, key)
    if (hidden.has(id)) return
    hide(id)
    // A first detail read can already be empty while its index is stale.
    const previous = group.snapshot?.pending.find((item) => item.key === key)
    if (!previous || previous.dismissVersion)
      retiring.set(id, { scope, key, revision: group.source.revision, version: previous?.dismissVersion })
  }
  function close(entry: Entry) {
    const id = entry.request ? interactionKey(entry.group.source.scope, entry.request.key) : entry.key
    if (submitting.value === id) return
    cancelManual(keyOf(entry.group.source.scope))
    restoreFocus(entry.key)
    if (entry.request && dismissQuestion(entry, entry.group.drafts.get(entry.request.key))) return
    if (!entry.request && !entry.group.source.keys.length) {
      // A count-only header has no keys to dismiss. Retire the manual
      // read itself so its late response cannot reopen a closed window.
      remove(entry.group)
      return
    }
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
    if (resolved && group.snapshot?.pending.length) onResolved()
  }
  function activeRequests(group: Group) {
    const source = group.source
    return (group.snapshot?.pending ?? source.keys.map((key) => ({ key }))).some(
      ({ key }) => !hidden.has(interactionKey(source.scope, key)),
    )
  }
  function readable(scope: SessionRef) {
    const status = props.status(scope)
    return status === 'ready' || status === 'preview'
  }
  function pump() {
    clearTimeout(refreshTimer)
    refreshTimer = 0
    if (stopped || submitting.value || document.visibilityState === 'hidden') return
    let next = Infinity
    const now = Date.now()
    for (const [key, group] of groups) {
      if (reads.size >= 4) break
      if (!group.refresh || reads.has(key) || !readable(group.source.scope)) continue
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
    for (const requestKey of startedKeys) {
      const held = retiring.get(interactionKey(scope, requestKey))
      if (held) held.revision = group.source.revision
    }
    group.refresh = false
    group.urgent = false
    group.lastReadAt = Date.now()
    group.loading = true
    const initialStatus = props.status(scope)
    const current = () =>
      !stopped && !signal.aborted && groups.get(key) === group && props.status(scope) === initialStatus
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
      if (group.unavailable && !snapshot.complete) return
      group.unavailable = false
      group.error = ''
      if (initialStatus === 'preview') {
        // No retirement, draft, delivery or resolved callbacks on a hint.
        updateSnapshot(group, snapshot)
        return
      }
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
          retire(group, item.key)
          group.notices.delete(item.key)
          group.windowErrors.delete(item.key)
          group.drafts.delete(item.key)
        }
      }
      if (!snapshot.needsAttention && !snapshot.pending.length) {
        for (const requestKey of group.source.keys) retire(group, requestKey)
        remove(group, true)
      } else {
        for (const item of snapshot.pending) {
          const id = interactionKey(scope, item.key)
          // With only a count, an explicit open cannot clear a prior local
          // dismissal until its first verified detail identifies the keys.
          if (!group.automatic && !group.snapshot && !startedKeys.length) hidden.delete(id)
          const held = retiring.get(id)
          const version = held?.answer ? item.contextVersion : item.dismissVersion
          // Delivery itself can change the signed detail. A submitted copy
          // of our answer is not a new question to pop up.
          if (
            held &&
            !(held.answer && (item.submitted || !startedKeys.includes(item.key))) &&
            validContextVersion(version) &&
            version !== held.version
          ) {
            retiring.delete(id)
            hidden.delete(id)
          }
          const previous = group.snapshot?.pending.find((request) => request.key === item.key)
          const changed = !!previous && !sameDraftContext(previous, item)
          if (changed) {
            const queued = removeDeferred(id)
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
      if (error instanceof InteractionUnavailable) return delivery.withdraw(group, error)
      if (!group.unavailable) group.error = (error as Error).message
      if (group.snapshot) updateSnapshot(group, { ...group.snapshot, blocked: true })
      if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
        for (const requestKey of group.source.keys) hide(interactionKey(scope, requestKey))
        hide(keyOf(scope))
        remove(group)
        denied(scope, error)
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
      unavailable: false,
      lastReadAt: 0,
      lastStatus: props.status(source.scope),
    })
  }
  function sync() {
    reconcile(false)
  }
  function reconcile(poll: boolean) {
    const byKey = new Map(props.sources.map((source) => [keyOf(source.scope), source]))
    for (const [key, group] of groups) {
      const status = props.status(group.source.scope)
      // Changing presentation must not cancel an explicitly queued or submitting answer.
      if (status === 'gone' || status === 'done' || (!showWindow(group.source) && !hasDelivery(group))) {
        remove(group, status === 'done' && group.lastStatus !== 'preview')
        continue
      }
      if (group.lastStatus !== status && (group.lastStatus === 'preview' || status === 'preview')) {
        reads.get(key)?.abort()
        group.snapshot = null
        group.refresh = group.urgent = group.mustVerify = true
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
        // Python can retain the pending count after the last answer key is
        // delivered. Retire the old cards and their reads without resolving
        // the badge. An explicit open of the count may still show its receipt.
        if (
          status === 'ready' &&
          !source.uncertain &&
          !source.keys.length &&
          (group.automatic || group.source.keys.length)
        ) {
          remove(group)
          continue
        }
        const keysChanged = !sameRequestKeys(source.keys, group.source.keys)
        if (
          (status === 'preview' && keysChanged) ||
          !sameRequestKeys(source.hints ?? [], group.source.hints ?? [])
        ) {
          // A delivery can still be authoritative for the original question
          // when a sibling hint is withdrawn. Cancel only the detail read.
          reads.get(key)?.abort()
          if (status === 'preview') group.snapshot = null
          group.source.hints = source.hints
          group.refresh = group.urgent = true
        }
        if (keysChanged && status === 'ready' && !source.uncertain) {
          // An authoritative complete pending index can retire an individual
          // request even while other requests in the same thread remain.
          for (const requestKey of group.source.keys) {
            if (source.keys.includes(requestKey)) continue
            const id = interactionKey(source.scope, requestKey)
            restoreFocus(id)
            removeDeferred(id)
            retire(group, requestKey)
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
    const recheck = new Set<string>()
    for (const [id, { scope, key, revision, answer }] of retiring) {
      const status = props.status(scope)
      const source = byKey.get(keyOf(scope))
      if (!hidden.has(id) || status === 'gone') retiring.delete(id)
      else if (
        status === 'done' ||
        (status === 'ready' && source && !source.uncertain && !source.keys.includes(key))
      ) {
        // The complete index has caught up. Never reveal a stale detail while
        // siblings remain visible or an earlier read is still in flight.
        const group = groups.get(keyOf(scope))
        const snapshot = group?.snapshot
        if (group && snapshot?.pending.some((item) => item.key === key)) {
          // A sibling refresh can still include the submitted answer. Keep
          // its dismissal until that detail clears or a new version arrives.
          if (answer && source?.keys.length) continue
          group.notices.delete(key)
          group.windowErrors.delete(key)
          group.drafts.delete(key)
          updateSnapshot(group, { ...snapshot, pending: snapshot.pending.filter((item) => item.key !== key) })
        }
        hidden.delete(id)
        retiring.delete(id)
      } else if (
        poll &&
        status === 'ready' &&
        source &&
        !source.uncertain &&
        (revision === undefined || source.revision > revision)
      ) {
        // A later revision can supersede the empty index. Check once on the
        // normal timer and keep the old version hidden throughout that read.
        const group = groups.get(keyOf(scope))
        if (group) group.refresh = true
        else recheck.add(keyOf(scope))
      }
    }
    if (document.visibilityState === 'visible') {
      const candidates = props.sources.filter(
        (source) =>
          showWindow(source) &&
          !groups.has(keyOf(source.scope)) &&
          readable(source.scope) &&
          (recheck.has(keyOf(source.scope)) ||
            source.hints?.some((key) => !hidden.has(interactionKey(source.scope, key))) ||
            source.keys.some((key) => !hidden.has(interactionKey(source.scope, key)))),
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
    retiring.clear()
    delivery.clearDeferred()
  }

  watch(
    [
      () => props.sources,
      () => JSON.stringify([...groups.values()].map(({ source }) => props.status(source.scope))),
      () => [...retiring.values()].map(({ scope }) => props.status(scope)).join(),
    ],
    sync,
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
      reconcile(true)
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

  return {
    ...layout,
    ...focus,
    ...delivery,
    windows,
    queued,
    previews,
    visiblePreviews,
    setPanelMode,
    close,
    open,
    clear,
    dismissFront,
  }
}
