import { computed, shallowRef, nextTick, onBeforeUnmount, ref, watch, watchEffect, type Ref } from 'vue'
import type { WorkspaceReadPort } from '../adapters/ports'
import type { SessionRef } from '../domain/scope'
import { sessionRefKey as key } from '../domain/scope'
import type { HistoryPage, Turn } from '../domain/session'
import {
  applyLivePatch,
  reconcileTail,
  reconcileOpen,
  retainLive,
  prependSegment,
  mergePages,
  overlayLiveTurns,
  type LiveTranscript,
} from '../liveTranscript'
import type { readingPositions, ReadingMark } from './readingPositions'
import { createTimelineCache, type TimelineBinding } from './timelineCache'
import { useHistoryWindow } from './historyWindow'
import { messageKey } from '../messageSearch'
import { ApiError, READ_CONNECTION_RESTORED, temporaryTranscriptFailure } from '../api'

type ReadKind = 'open' | 'rebind' | 'recover' | 'restore' | 'latest' | 'older' | 'sync' | 'gap' | 'bridge'

/** One reader owns the scroll position, cursor and cancellation for its selected session. */
export function useTranscriptReader(
  adapter: Pick<WorkspaceReadPort, 'readTranscript'>,
  archived: Ref<boolean>,
  identityCurrent: (signal: AbortSignal) => boolean,
  expired: () => void,
  forbidden: (ref: SessionRef) => void,
  onSeen: (ref: SessionRef) => void,
  updating: () => boolean,
  positions: ReturnType<typeof readingPositions>,
  visible: () => boolean,
  binding: (ref: SessionRef) => TimelineBinding | undefined,
) {
  const selected = ref<SessionRef | null>(null)
  const pages = shallowRef<HistoryPage[]>([])
  const windowed = useHistoryWindow(pages)
  const { budget, extraPins, trimmedGaps, trimmedTop, historyLimited } = windowed
  let nextMeasure = 0
  const history = computed(() => pages.value[0] ?? null)
  let liveBase: Turn[] = []
  const liveReady = ref(false)
  const historyIssue = ref(false)
  const historyRead = ref(false)
  const retryHistory = shallowRef<() => void>()
  const historyDetail = ref('')
  let retryTimer: number | undefined
  let failedCursor: string | undefined
  let queued: (() => void) | undefined
  function clearFailure() {
    window.clearTimeout(retryTimer)
    failedCursor = undefined
    historyDetail.value = ''
    retryHistory.value = undefined
    historyIssue.value = false
    error.value = ''
  }
  // A control response or live reset may shift the gap, or already fill it.
  const cursorIndex = (cursor: string) => pages.value.findIndex((part) => part.nextCursor === cursor)
  watch(pages, () => {
    if (failedCursor && cursorIndex(failedCursor) < 0) clearFailure()
  })
  const transcript = computed<HistoryPage | null>(() => {
    if (!history.value) return null
    return pages.value.reduce((left, right) => ({
      turns: mergePages(left.turns, right.turns),
      nextCursor: left.nextCursor,
    }))
  })
  function gapKey(page: HistoryPage) {
    const first = page.turns.find((turn) => turn.items.length)
    return first && messageKey(first.id, first.items[0]!.id)
  }
  const gaps = computed(() => {
    const rows = new Map<string, number>()
    pages.value.forEach((page, index) => {
      if (!index) return
      const name = gapKey(page)
      if (name) rows.set(name, index)
    })
    return rows
  })
  let recoveringLive = false
  let pendingBridge: string | undefined
  function bridgeIfNeeded() {
    if (!pendingBridge || busy.value || !visible() || document.visibilityState !== 'visible') return
    const scope = selected.value
    const tail = pages.value.at(-1)
    const expected = pendingBridge
    pendingBridge = undefined
    if (!scope || pages.value.length < 2 || !tail || tail.nextCursor || gapKey(tail) !== expected) return
    if (!retryHistory.value && !historyLimited.value) void load(scope, 'bridge')
  }
  function clearLive() {
    recoveringLive = !!history.value
    pendingBridge = undefined
    liveBase = []
    liveReady.value = false
  }
  function acceptLive(event: LiveTranscript) {
    if (!current(event.scope, lifetime.signal) || archived.value) return true
    const updated = applyLivePatch(liveBase, event)
    if (!updated) return false
    if (event.reset) {
      recoveringLive =
        !!event.resetReason &&
        (recoveringLive ||
          event.resetReason === 'gap' ||
          event.resetReason === 'reattach' ||
          (event.resetReason === 'initial' && liveReady.value))
    }
    liveReady.value = true
    liveBase = updated
    const viewport = chat.value
    const follow = following.value
    const top = viewport?.scrollTop ?? 0
    let anchor: ReadingMark | null = null
    if (updated.length) {
      let next = retainLive(pages.value, updated, event.reset || recoveringLive)
      const now = performance.now()
      // Keep incremental text cheap. A terminal status or a fresh snapshot
      // also flushes the check immediately. Never move an in-flight cursor.
      if (!busy.value && (event.reset || now >= nextMeasure || updated.at(-1)?.status !== 'inProgress')) {
        nextMeasure = now + 250
        if (budget.overBudget(next) || historyLimited.value) {
          if (viewport && !follow) anchor = capture(viewport)
          next = windowed.fit(next, viewport, anchor)
        }
      }
      pages.value = next
    }
    // Empty reattachment snapshots can precede the first real text patch.
    // Sequence continuity alone cannot prove that native history is complete.
    if (recoveringLive && updated.some((turn) => turn.items.length)) {
      recoveringLive = false
      if (pages.value.length > 1) {
        pendingBridge = gapKey(pages.value.at(-1)!)
        void nextTick(bridgeIfNeeded)
      }
    }
    const generation = ++liveGeneration
    liveAdjusting = true
    // A streaming resize can trigger a browser scroll event before its
    // ResizeObserver. Preserve the user's intent rather than mistaking
    // a new line of output for manual scrolling.
    void nextTick(() => {
      if (liveGeneration !== generation) return
      if (viewport && chat.value === viewport && !adjusting) {
        if (follow && following.value) pinTail(viewport)
        else {
          if (!anchor || !align(viewport, anchor)) viewport.scrollTop = top
          rememberGeometry(viewport)
        }
      }
      liveAdjusting = false
    })
    return true
  }
  const chat = ref<HTMLElement | null>(null)
  const content = ref<HTMLElement | null>(null)
  const error = ref('')
  const busy = ref(false)
  const following = ref(true)
  const readingEnd = shallowRef<[string, string]>()
  watch(
    following,
    (follow) => {
      readingEnd.value = undefined
      if (follow) return
      const turns = transcript.value?.turns ?? []
      for (let i = turns.length - 1; i >= 0; i--) {
        const turn = turns[i]!
        const item = turn.items.at(-1)
        if (item) {
          readingEnd.value = [turn.id, item.id]
          break
        }
      }
    },
    { flush: 'sync' },
  )
  // Count native rows after the last visible tail. Deltas, historical prepends
  // and a repeated reset of the same rows never increment the counter.
  const unseen = computed(() => {
    const end = readingEnd.value
    if (!end) return 0
    const turns = transcript.value?.turns ?? []
    let count = 0
    for (let i = turns.length - 1; i >= 0; i--) {
      const turn = turns[i]!
      for (let j = turn.items.length - 1; j >= 0; j--) {
        if (turn.id === end[0] && turn.items[j]!.id === end[1]) return count
        if (++count > 99) return '99+'
      }
    }
    return 0
  })
  const progress = ref<number>()
  const showTrack = ref(false)
  const showLatest = ref(false)
  const jumpsIdle = ref(false)
  let hideTimer: number | undefined
  function revealJumps() {
    jumpsIdle.value = false
    window.clearTimeout(hideTimer)
    hideTimer = window.setTimeout(() => (jumpsIdle.value = true), 2000)
  }
  let frame = 0
  let replyStart: Element | undefined

  // Probe just inside the 8px inset used when jumping to a reply.
  // This also keeps the slider mounted at its zero endpoint.
  function replyRange(view: HTMLElement) {
    const bounds = view.getBoundingClientRect()
    if (!bounds.height || !bounds.width) return
    const reply = document
      .elementsFromPoint(bounds.left + bounds.width / 2, bounds.top + 10)
      .find((el) => el.matches('.message.agent') && view.contains(el))
    const rect = reply?.getBoundingClientRect()
    if (!rect || rect.height <= view.clientHeight) return
    const offset = bounds.top + 8 - rect.top
    return { reply, offset: Math.abs(offset) < 1 ? 0 : offset, travel: rect.height - view.clientHeight + 16 }
  }
  function updateJumps() {
    if (frame) return
    frame = requestAnimationFrame(() => {
      frame = 0
      const view = chat.value
      const range = view && replyRange(view)
      const latest = !!view && !following.value && view.scrollHeight - view.clientHeight - view.scrollTop > 1
      if ((range && progress.value === undefined) || (latest && !showLatest.value)) revealJumps()
      progress.value = range ? Math.min(100, Math.max(0, (100 * range.offset) / range.travel)) : undefined
      if (!range) showTrack.value = false
      showLatest.value = latest
    })
  }
  function seek(percent: number) {
    const view = chat.value
    if (!view) return
    const range = replyRange(view)
    if (!range) return
    manualUntil = 0
    view.scrollTop += (range.travel * percent) / 100 - range.offset
    following.value = percent === 100 && atLatest()
    moved(percent === 0 ? range.reply : undefined)
    revealJumps()
    // Prevent seeking to the first line from triggering history pagination.
    rememberGeometry(view)
  }
  function jumpLatest() {
    // A layout clamp after jumping must not inherit the previous wheel gesture.
    followReply()
    if (selected.value) void load(selected.value, 'latest')
  }
  function positionNode(node: HTMLElement, offset?: number) {
    const view = chat.value
    if (!view?.contains(node)) return
    const bounds = view.getBoundingClientRect()
    const rect = node.getBoundingClientRect()
    // Preserve any pending user scroll. Centering a search match or keeping
    // an activity button in place must not write a cross-device bookmark.
    flushPosition()
    manualUntil = 0
    following.value = false
    view.scrollTop += rect.top - (offset ?? bounds.top + (bounds.height - rect.height) / 2)
    invalidateAnchor()
    rememberGeometry(view)
    revealJumps()
  }
  let request: AbortController | undefined
  let lifetime = new AbortController()
  let previousTop = 0
  let previousWidth = 0
  let previousHeight = 0
  let adjusting = false
  let liveAdjusting = false
  let liveGeneration = 0

  let browsing = false
  let manualUntil = 0
  let movement = 0
  const pendingRestore = ref<number>()
  let openingAccount: string | null
  const cache = createTimelineCache()
  const inputVerified = ref(false)
  let openedWith: TimelineBinding | undefined
  let controlCurrent = false
  let warm = false
  let awaitingVerification = false
  let leftAt: ReadingMark | null | undefined
  let initialMovement = 0

  // Selection changes also register the reactive dependencies of newly parked
  // entries. A missing catalog row or an unverified account evicts its snapshot.
  watchEffect(() => {
    const scope = selected.value
    cache.prune(binding)
    if (!scope) return
    const now = binding(scope)
    if (openedWith && now && (now.account !== openedWith.account || now.revision !== openedWith.revision)) {
      // Discard every old projection. The still-selected, loaded row can be
      // read anew, without applying a bookmark from the previous account.
      if (visible()) void load(scope, 'rebind')
      else reset()
      return
    }
    openedWith ??= now
    openingAccount ??= now?.account ?? null
  })

  function leavePage() {
    flushPosition()
    const view = chat.value
    if (view?.clientHeight) leftAt = following.value ? null : capture(view)
    cancelRead()
  }
  function park() {
    const scope = selected.value
    if (
      !scope ||
      !controlCurrent ||
      !openedWith ||
      !(historyRead.value || warm) ||
      !current(scope, lifetime.signal)
    )
      return
    const now = binding(scope)
    if (now?.account !== openedWith.account || now.revision !== openedWith.revision) return
    const view = chat.value
    const anchor =
      leftAt !== undefined ? leftAt : !following.value && view?.clientHeight ? capture(view) : null
    const trimmed = [...trimmedGaps.value]
    if (trimmedTop.value) trimmed.push(0)
    const boundaries = budget.exportBoundaries(pages.value)
    cache.park(scope, now, {
      pages: pages.value,
      depth,
      anchor,
      trimmed: trimmed.length ? trimmed : undefined,
      boundaries: boundaries.length ? boundaries : undefined,
    })
  }
  function forget(scope: SessionRef) {
    cache.forget(scope)
    if (!selected.value || key(scope) !== key(selected.value)) return
    awaitingVerification = controlCurrent = inputVerified.value = false
  }
  // Require the existing control read and fresh environment configuration.
  // An independent successful history read can display its own page immediately.
  function restoreSnapshot(scope: SessionRef) {
    const signal = lifetime.signal
    if (!current(scope, signal)) return
    inputVerified.value = true
    controlCurrent = true
    bridgeIfNeeded()
    if (!awaitingVerification) return
    awaitingVerification = false
    const saved = cache.take(scope, binding(scope))
    if (!saved) return
    warm = true
    pendingRestore.value = undefined
    depth = Math.max(depth, saved.depth)
    // Only restore signed continuations bundled with this same verified,
    // bounded in-memory projection. A bookmark alone is not sufficient.
    if (saved.boundaries) budget.restoreBoundaries(saved.pages, saved.boundaries)
    budget.restoreTrimmed((saved.trimmed ?? []).flatMap((index) => saved.pages[index]?.nextCursor ?? []))
    const combined = pages.value.reduce(
      (base, page) =>
        historyRead.value ? reconcileTail(base, page, false) : retainLive(base, page.turns, true),
      saved.pages,
    )
    pages.value = windowed.fit(combined, chat.value, saved.anchor)
    if (movement !== initialMovement) return
    restored = saved.anchor ?? undefined
    browsing = !!restored
    following.value = !browsing
    void nextTick(() => {
      const view = chat.value
      if (!view || !current(scope, signal) || movement !== initialMovement) return
      if (following.value) {
        pinTail(view)
        // When history won the race, the pending bookmark read yields to
        // this verified snapshot. Only the visible, current tail counts.
        if (historyRead.value && visible() && view.clientHeight && atLatest()) onSeen(scope)
      } else if (align(view)) rememberGeometry(view)
    })
  }
  // Keep the first verified account while settings are missing or unavailable.
  // The first page remains usable and a new selection cancels the continuation.
  watchEffect(() => {
    const scope = selected.value
    const openedAt = pendingRestore.value
    if (!scope || openedAt === undefined) return
    const account = positions.account(scope)
    openingAccount ??= account
    if (account !== openingAccount || movement !== openedAt || !following.value) {
      pendingRestore.value = undefined
      return
    }
    if (busy.value || !positions.ready(scope, archivedAtOpen)) return
    pendingRestore.value = undefined
    void load(scope, 'restore', openedAt)
  })
  function intent(e?: Event) {
    if (e instanceof KeyboardEvent && !/^(ArrowUp|ArrowDown|PageUp|PageDown|Home|End| )$/.test(e.key)) return
    replyStart = undefined
    manualUntil = performance.now() + 1200
  }
  function followReply() {
    manualUntil = 0
    following.value = true
    moved()
    if (chat.value) pinTail(chat.value)
  }
  const blocks = 'p,li,pre,h1,h2,h3,blockquote'
  let depth = 1
  let archivedAtOpen = false
  let restored: ReadingMark | undefined
  let aligned: ReadingMark | undefined
  let saveTimer: number | undefined
  function flushPosition() {
    if (saveTimer === undefined) return
    window.clearTimeout(saveTimer)
    saveTimer = undefined
    const view = chat.value
    const scope = selected.value
    if (!scope || !view?.clientHeight || !current(scope, lifetime.signal)) return
    if (following.value) return positions.write(scope, archivedAtOpen, null)
    const mark = capture(view)
    if (mark) positions.write(scope, archivedAtOpen, mark)
  }
  function capture(view: HTMLElement): ReadingMark | null {
    const top = view.getBoundingClientRect().top
    for (const node of view.querySelectorAll<HTMLElement>('[data-message-key]')) {
      const rect = node.getBoundingClientRect()
      if (rect.bottom <= top || !node.dataset.messageKey) continue
      const [turn, item] = JSON.parse(node.dataset.messageKey)
      const parts = Array.from(node.querySelectorAll(blocks))
      const block = parts.findIndex((p) => p.getBoundingClientRect().bottom > top)
      const anchor = parts[block]?.getBoundingClientRect() ?? rect
      // Some browsers round scrollTop to whole pixels even for fractional
      // row heights. Reusing the original target keeps those fractions from
      // accumulating on each prepend while the user reads the same row.
      let offset = rect.top - top
      if (
        aligned &&
        aligned.turn === turn &&
        aligned.item === item &&
        aligned.width === view.clientWidth &&
        Math.abs(offset - aligned.offset) < 1
      )
        offset = aligned.offset
      return {
        turn,
        item,
        width: view.clientWidth,
        block,
        fraction: Math.min(1, Math.max(0, (top - anchor.top) / Math.max(1, anchor.height))),
        offset,
        pages: depth,
      }
    }
    return null
  }
  function invalidateAnchor(start?: Element) {
    aligned = undefined
    restored = undefined
    replyStart = start
    movement++
  }
  function moved(start?: Element) {
    invalidateAnchor(start)
    if (following.value && !browsing) return
    browsing = !following.value
    window.clearTimeout(saveTimer)
    saveTimer = window.setTimeout(flushPosition, 1000)
    if (following.value) flushPosition()
  }
  function align(view: HTMLElement, mark = restored) {
    if (!mark) return false
    const node = view.querySelector<HTMLElement>(
      '[data-message-key="' + CSS.escape(messageKey(mark.turn, mark.item)) + '"]',
    )
    if (!node) return false
    const top = view.getBoundingClientRect().top
    if (mark.width === view.clientWidth) {
      view.scrollTop += node.getBoundingClientRect().top - top - mark.offset
      aligned = mark
    } else {
      aligned = undefined
      const rect = (node.querySelectorAll(blocks)[mark.block] ?? node).getBoundingClientRect()
      view.scrollTop += rect.top - top + rect.height * mark.fraction
    }
    return true
  }
  window.addEventListener('online', positions.retry)
  window.addEventListener(READ_CONNECTION_RESTORED, positions.retry)
  window.addEventListener('pagehide', flushPosition)
  document.addEventListener('visibilitychange', flushPosition)
  onBeforeUnmount(() => {
    cache.clear()
    flushPosition()
    window.removeEventListener('online', positions.retry)
    window.removeEventListener(READ_CONNECTION_RESTORED, positions.retry)
    window.removeEventListener('pagehide', flushPosition)
    document.removeEventListener('visibilitychange', flushPosition)
  })

  function cancelRead() {
    pendingBridge = undefined
    queued = undefined
    window.clearTimeout(retryTimer)
    pendingRestore.value = undefined
    request?.abort()
    request = undefined
    busy.value = false
  }

  function reset(denied = false) {
    if (denied) lifetime.abort()
    flushPosition()
    warm = false
    inputVerified.value = false
    controlCurrent = false
    awaitingVerification = false
    leftAt = undefined
    openedWith = undefined
    aligned = undefined
    restored = undefined
    replyStart = undefined
    browsing = false
    manualUntil = 0
    depth = 1
    window.clearTimeout(hideTimer)
    cancelAnimationFrame(frame)
    frame = 0
    progress.value = undefined
    showTrack.value = false
    showLatest.value = false
    cancelRead()
    lifetime.abort()
    lifetime = new AbortController()
    selected.value = null
    windowed.clear()
    nextMeasure = 0
    pages.value = []
    clearFailure()
    historyRead.value = false
    liveGeneration++
    liveAdjusting = false
    clearLive()
    following.value = true
    previousTop = 0
  }
  function rememberGeometry(viewport: HTMLElement) {
    updateJumps()
    previousTop = viewport.scrollTop
    previousWidth = viewport.clientWidth
    previousHeight = viewport.clientHeight
  }
  function pinTail(viewport: HTMLElement) {
    viewport.scrollTop = viewport.scrollHeight
    rememberGeometry(viewport)
  }
  const atLatest = () =>
    !chat.value || chat.value.scrollHeight - chat.value.clientHeight - chat.value.scrollTop < 40
  const manualScroll = (viewport: HTMLElement) =>
    viewport.clientHeight > 0 &&
    performance.now() < manualUntil &&
    (viewport.scrollTop < previousTop || browsing)
  // Switching to a single pane can briefly squeeze the transcript before
  // the list disappears. WebKit may clamp the old scrollTop to the tail.
  function keepReplyStart(viewport: HTMLElement) {
    if (!replyStart || previousWidth === viewport.clientWidth || !viewport.contains(replyStart)) return false
    viewport.scrollTop += replyStart.getBoundingClientRect().top - viewport.getBoundingClientRect().top - 8
    rememberGeometry(viewport)
    return true
  }
  // Preserve the tail when the viewport narrows or the editor changes height.
  // History pagination and intentionally scrolled-away readers keep their anchor.
  watch(
    [chat, content],
    ([viewport, messages], _previous, cleanup) => {
      if (!viewport || !messages) return
      const observer = new ResizeObserver(() => {
        if (adjusting || liveAdjusting || keepReplyStart(viewport)) return
        // Font or toolbar layout can settle in the same frame as a wheel
        // gesture. Handle the scroll even if resize is delivered first.
        if (viewport.scrollTop !== previousTop && manualScroll(viewport)) return scroll()
        if (following.value) pinTail(viewport)
        else {
          if (viewport.scrollTop === previousTop) align(viewport)
          rememberGeometry(viewport)
        }
      })
      observer.observe(viewport)
      observer.observe(messages)
      cleanup(() => observer.disconnect())
    },
    { flush: 'post' },
  )
  function current(ref: SessionRef, signal: AbortSignal) {
    return (
      identityCurrent(signal) &&
      !!selected.value &&
      key(selected.value) === key(ref) &&
      archived.value === archivedAtOpen &&
      (!openingAccount || positions.account(ref) === openingAccount)
    )
  }
  function handleDenial(error: unknown, ref: SessionRef, opening = false) {
    if (!(error instanceof ApiError)) return false
    if (error.status === 401) {
      expired()
      return true
    }
    if (error.status === 403 || (opening && error.status === 404)) {
      reset(true)
      forbidden(ref)
      return true
    }
    return false
  }
  async function load(ref: SessionRef, kind: ReadKind, openedAt = movement, segment = 0) {
    if (!identityCurrent(lifetime.signal)) return
    if (kind === 'open' || kind === 'rebind') {
      if (kind === 'open') park()
      reset()
      archivedAtOpen = archived.value
      openingAccount = positions.account(ref)
      initialMovement = movement
      openedWith = binding(ref)
      awaitingVerification = cache.select(ref, openedWith)
      selected.value = { target: ref.target, epoch: ref.epoch, threadId: ref.threadId }
    } else if (!current(ref, lifetime.signal)) return
    // Keep the selection and draft, but never retry an old page against a restarting service.
    if (updating()) return
    if (historyLimited.value && (kind === 'restore' || kind === 'bridge')) return
    if (kind === 'latest' && history.value && (!following.value || !atLatest())) return
    let cursor = kind === 'older' ? pages.value[segment]?.nextCursor : undefined
    if (kind === 'older' && !cursor) return
    if (kind === 'gap' || kind === 'latest') pendingBridge = undefined
    if (busy.value) {
      // Keep the last explicit navigation; never queue polling behind pagination.
      if (kind === 'older' || kind === 'latest' || kind === 'gap') {
        queued = () => {
          if (cursor && pages.value[segment]?.nextCursor !== cursor) return
          void load(ref, kind, openedAt, segment)
        }
      }
      return
    }
    if (kind === 'sync' && retryHistory.value && !historyRead.value) return
    if (!cursor && kind !== 'restore') window.clearTimeout(retryTimer)
    const ctl = (request = new AbortController())
    const signal = AbortSignal.any([ctl.signal, lifetime.signal])
    const archivedView = archived.value
    const bridging = kind === 'bridge' || kind === 'gap'
    const automatic = kind === 'sync' || bridging
    const first = kind === 'open' || kind === 'recover'
    let opening = first || kind === 'restore'
    busy.value = true
    if (!automatic && kind !== 'restore' && !retryHistory.value) error.value = ''
    if (kind === 'older') following.value = false
    let waitedForSlot = false
    const read = async (cursor?: string, singleAttempt = bridging || (kind === 'recover' && !cursor)) => {
      const result = await adapter.readTranscript(
        ref,
        {
          archived: archivedView,
          cursor,
          singleAttempt,
          onBusy: () => (waitedForSlot = true),
        },
        signal,
      )
      if (current(ref, signal)) {
        if (!failedCursor || cursor === failedCursor) clearFailure()
        historyRead.value = true
      }
      return result
    }
    const startBase = liveBase
    try {
      let page = kind === 'restore' ? history.value : await read(cursor ?? undefined)
      if (!page || !current(ref, signal)) return
      const returning = first && warm
      if (returning) opening = false
      if (kind === 'latest' && history.value && (!following.value || !atLatest())) return
      const refresh = returning || automatic || kind === 'latest'
      if (refresh && history.value && !page.turns.length) return
      const movedDuringOpen = () => kind === 'restore' && (warm || movement !== openedAt || !following.value)
      // Paint the newest turn before one optional continuation. Serialize it with
      // manual pagination and resume bookmark lookup against the merged page.
      const next = page.prefetchOlder && page.nextCursor
      let initial: HistoryPage[] | undefined
      if (first && !returning && (next || awaitingVerification || !positions.ready(ref, archivedView))) {
        pendingRestore.value = movement
        initial = reconcileOpen(pages.value, page)
      } else if (refresh && next && (following.value || bridging)) {
        const joined = reconcileTail(pages.value, page, liveBase.length > 0)
        if (
          (startBase === liveBase || (bridging && joined.length === pages.value.length)) &&
          joined.length > 1 &&
          joined.at(-1)?.nextCursor === next &&
          (joined.length > pages.value.length || !pages.value.at(-1)?.nextCursor)
        )
          initial = joined
      }
      if (initial) {
        const view = chat.value
        const anchor = view && !following.value ? capture(view) : null
        const at = movement
        pages.value = windowed.fit(initial, view, anchor ?? restored)
        await nextTick()
        if (!current(ref, signal)) return
        if (chat.value && following.value) pinTail(chat.value)
        else if (view && view === chat.value && at === movement && anchor && align(view, anchor))
          rememberGeometry(view)
        // The tail read and this single continuation share one two-request
        // recovery budget. Never retry either through the HTTP adapter.
        if (
          !next ||
          queued ||
          !visible() ||
          document.visibilityState !== 'visible' ||
          historyLimited.value ||
          budget.isTrimmed(next)
        )
          return
        opening = false
        cursor = next
        if (cursorIndex(cursor) < 0) return
        page = await read(cursor, true)
        if (!current(ref, signal)) return
      }
      const mark = opening ? await positions.read(ref, archivedView, signal) : undefined
      if (!current(ref, signal) || movedDuringOpen()) return
      if (opening) browsing = !!mark
      if (mark) {
        // Only use fresh cursors returned by this authorized read. Allow for new replies.
        let candidate = page
        let batch = page.turns
        const seen = new Set<string>()
        for (let count = depth; ; count++) {
          if (
            batch.some((turn) => turn.items.some((item) => turn.id === mark.turn && item.id === mark.item))
          ) {
            restored = mark
            depth = count
            page = candidate
            break
          }
          const next = candidate.nextCursor
          // When a prefetch failed, keep that cursor for an explicit retry.
          if (!next || page.prefetchOlder || seen.has(next) || count >= Math.min(mark.pages + 2, 32)) break
          if (
            queued ||
            !visible() ||
            document.visibilityState !== 'visible' ||
            budget.isTrimmed(next) ||
            budget.overBudget([candidate])
          )
            break
          seen.add(next)
          let older: HistoryPage
          try {
            older = await read(next)
          } catch (cause) {
            if (!current(ref, signal)) return
            // Keep the authorized first page on a transient history failure. Never retry or mask denial.
            if (temporaryTranscriptFailure(cause)) break
            throw cause
          }
          batch = older.turns
          if (!current(ref, signal) || movedDuringOpen()) return
          budget.record(older, next)
          candidate = { ...older, turns: mergePages(older.turns, candidate.turns) }
        }
      }
      if (movedDuringOpen()) return
      if (cursor) {
        segment = cursorIndex(cursor)
        if (segment < 0) return
        if (page.nextCursor === cursor) throw new Error('历史分页游标未推进。')
      }
      const followTail = returning ? following.value : !automatic || (following.value && atLatest())
      const element = chat.value
      const anchor = element && !following.value && !opening ? capture(element) : null
      const height = element?.scrollHeight ?? 0
      const top = element?.scrollTop ?? 0
      const priorAnchor = element?.style.overflowAnchor ?? ''
      adjusting = true
      if (element) element.style.overflowAnchor = 'none'
      try {
        let next: HistoryPage[]
        if (cursor) {
          const reloading = budget.isTrimmed(cursor)
          if (!reloading) depth++
          budget.record(page, cursor)
          next = prependSegment(pages.value, segment, page)
          // A contiguous eviction can span several pages. Until a real
          // overlap joins the two sides, keep this a manual reload boundary.
          if (reloading && segment > 0 && next.length === pages.value.length && page.nextCursor)
            budget.restoreTrimmed([page.nextCursor])
        } else if (opening) next = reconcileOpen(pages.value, page)
        else {
          // Sequential HTTP-only reads may correct an unfinished reply in place.
          // A newer live frame or a completed item still wins over a late page.
          const joined = reconcileTail(pages.value, page, liveBase.length > 0)
          // Keep newer WSS updates that arrived while the HTTP read was pending.
          if (startBase !== liveBase && joined.length > pages.value.length) return
          if (startBase !== liveBase && joined !== pages.value) {
            const tail = joined.at(-1)!
            tail.turns = overlayLiveTurns(tail.turns, liveBase)
          }
          next = joined
        }
        pages.value = windowed.fit(next, element, anchor ?? restored, kind === 'older' ? page : undefined)
        await nextTick()
        if (current(ref, signal) && element && chat.value === element) {
          if ((opening || (returning && restored)) && align(element)) following.value = false
          else if (anchor && align(element, anchor)) following.value = false
          else {
            if (opening) restored = undefined
            element.scrollTop =
              cursor && !following.value
                ? top + element.scrollHeight - height
                : followTail
                  ? element.scrollHeight
                  : top
          }
          rememberGeometry(element)
        }
      } finally {
        if (element) element.style.overflowAnchor = priorAnchor
        adjusting = false
      }
      if (!cursor && !restored && current(ref, signal) && atLatest()) onSeen(ref)
    } catch (e) {
      if (!current(ref, signal)) return
      if (handleDenial(e, ref, true)) return
      if (cursor && cursorIndex(cursor) < 0) return
      if (kind !== 'sync' || !transcript.value) {
        clearFailure()
        if (temporaryTranscriptFailure(e)) {
          const recover = first && !historyRead.value
          const retryOnce = recover && kind === 'open' && e.status !== 429 && !archivedView && !waitedForSlot
          failedCursor = cursor ?? undefined
          historyDetail.value = e.message
          error.value = cursor
            ? '更早记录暂未加载'
            : e.status === 429
              ? '历史读取繁忙，请稍后重试'
              : retryOnce
                ? '正在恢复历史消息…'
                : '历史暂时无法读取'
          const retry = () => {
            if (!current(ref, signal) || retryHistory.value !== retry || updating()) return
            if (cursor) void load(ref, 'older', movement, cursorIndex(cursor))
            else void load(ref, recover ? 'recover' : 'gap')
          }
          retryHistory.value = retry
          // Only one additional GET for a selected, visible first page. Short 429
          // waits are already bounded by getWhenAvailable; prefetch stays manual.
          if (retryOnce)
            retryTimer = window.setTimeout(() => {
              if (retryHistory.value !== retry) return
              if (visible() && document.visibilityState === 'visible') retry()
              else error.value = '历史暂时无法读取'
            }, 1200)
        } else error.value = (e as Error).message
      }
      historyIssue.value = true
    } finally {
      if (request === ctl) {
        request = undefined
        busy.value = false
        const next = queued
        queued = undefined
        next?.()
        bridgeIfNeeded()
      }
    }
  }
  function older() {
    if (selected.value) void load(selected.value, 'older')
  }
  function scroll() {
    const viewport = chat.value
    if (!viewport || adjusting || liveAdjusting || keepReplyStart(viewport)) return
    const manual = manualScroll(viewport)
    if (
      following.value &&
      !manual &&
      (viewport.clientWidth !== previousWidth || viewport.clientHeight !== previousHeight)
    ) {
      pinTail(viewport)
      return
    }
    const up = viewport.scrollTop < previousTop
    if (viewport.scrollTop !== previousTop) {
      // Search and other programmatic navigation can move without a wheel or key event.
      replyStart = undefined
      showTrack.value = true
      following.value = atLatest()
      if (manual) {
        intent()
        moved()
      }
      if (progress.value !== undefined || showLatest.value) revealJumps()
    }
    // Scrolling the retry button into view must not retry its failed page
    // before the click. A failed gap elsewhere doesn't block older pages.
    if (!following.value && up && viewport.scrollTop < 40 && !trimmedTop.value && !historyLimited.value) {
      if (!failedCursor || failedCursor !== pages.value[0]?.nextCursor) older()
    }
    rememberGeometry(viewport)
  }
  async function scopedRead<T>(
    ref: SessionRef,
    signal: AbortSignal,
    read: (signal: AbortSignal) => Promise<T>,
  ) {
    const scopedSignal = AbortSignal.any([signal, lifetime.signal])
    if (!current(ref, scopedSignal)) throw new Error('会话已切换。')
    let result: T
    try {
      result = await read(scopedSignal)
    } catch (error) {
      if (current(ref, scopedSignal)) handleDenial(error, ref)
      throw error
    }
    if (!current(ref, scopedSignal)) throw new Error('会话连接已变化。')
    return result
  }
  onBeforeUnmount(reset)
  return {
    selected,
    transcript,
    gaps,
    trimmedTop,
    trimmedGaps,
    historyLimited,
    extraPins,
    liveReady,
    historyIssue,
    historyRead,
    retryHistory,
    historyDetail,
    restoreSnapshot,
    inputVerified,
    leavePage,
    forget,
    clearCache: cache.clear,
    fillGap(index: number) {
      if (!selected.value) return
      const cursorIndex = pages.value.findIndex((p, i) => i >= index && p.nextCursor)
      void load(selected.value, cursorIndex < 0 ? 'gap' : 'older', movement, cursorIndex)
    },
    chat,
    content,
    error,
    busy,
    following,
    unseen,
    progress,
    showTrack,
    showLatest,
    jumpsIdle,
    seek,
    jumpLatest,
    positionNode,
    load,
    intent,
    followReply,
    flushPosition,
    cancelRead,
    reset,
    older,
    scroll,
    scopedRead,
    acceptLive,
    clearLive,
  }
}
