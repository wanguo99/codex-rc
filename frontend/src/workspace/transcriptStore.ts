import { computed, shallowRef, nextTick, onBeforeUnmount, ref, watch, watchEffect, type Ref } from 'vue'
import type { WorkspaceReadPort } from '../adapters/ports'
import type { SessionRef } from '../domain/scope'
import { sessionKey } from '../domain/scope'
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
import { messageKey } from '../messageSearch'
import { ApiError, READ_CONNECTION_RESTORED } from '../api'

const key = (scope: SessionRef) => sessionKey(scope.target, scope.epoch, scope.threadId)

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
) {
  const selected = ref<SessionRef | null>(null)
  const pages = shallowRef<HistoryPage[]>([])
  const history = computed(() => pages.value[0] ?? null)
  let liveBase: Turn[] = []
  const liveReady = ref(false)
  const historyIssue = ref(false)
  const historyRead = ref(false)
  const retryHistory = shallowRef<() => void>()
  const transcript = computed<HistoryPage | null>(() => {
    if (!history.value) return null
    return pages.value.reduce((left, right) => ({
      turns: mergePages(left.turns, right.turns),
      nextCursor: left.nextCursor,
    }))
  })
  const gaps = computed(() => {
    const rows = new Map<string, number>()
    pages.value.forEach((page, index) => {
      if (!index) return
      const first = page.turns.find((turn) => turn.items.length)
      if (first) rows.set(messageKey(first.id, first.items[0]!.id), index)
    })
    return rows
  })
  function clearLive() {
    liveBase = []
    liveReady.value = false
  }
  function acceptLive(event: LiveTranscript) {
    if (!current(event.scope, lifetime.signal) || archived.value) return true
    const updated = applyLivePatch(liveBase, event)
    if (!updated) return false
    liveReady.value = true
    liveBase = updated
    if (updated.length) pages.value = retainLive(pages.value, updated, event.reset)
    const viewport = chat.value
    const follow = following.value
    const top = viewport?.scrollTop ?? 0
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
          viewport.scrollTop = top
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
    following.value = true
    moved()
    if (chat.value) pinTail(chat.value)
    if (selected.value) void load(selected.value, 'latest')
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
  let saveTimer: number | undefined
  function flushPosition() {
    if (saveTimer === undefined) return
    window.clearTimeout(saveTimer)
    saveTimer = undefined
    const view = chat.value
    const scope = selected.value
    if (!scope || !view?.clientHeight || !identityCurrent(lifetime.signal)) return
    if (following.value) return positions.write(scope, archivedAtOpen, null)
    const top = view.getBoundingClientRect().top
    for (const node of view.querySelectorAll<HTMLElement>('[data-message-key]')) {
      const rect = node.getBoundingClientRect()
      if (rect.bottom <= top || !node.dataset.messageKey) continue
      const [turn, item] = JSON.parse(node.dataset.messageKey)
      const parts = Array.from(node.querySelectorAll(blocks))
      const block = parts.findIndex((p) => p.getBoundingClientRect().bottom > top)
      const anchor = parts[block]?.getBoundingClientRect() ?? rect
      positions.write(scope, archivedAtOpen, {
        turn,
        item,
        width: view.clientWidth,
        block,
        fraction: Math.min(1, Math.max(0, (top - anchor.top) / Math.max(1, anchor.height))),
        offset: rect.top - top,
        pages: depth,
      })
      break
    }
  }
  function moved(start?: Element) {
    replyStart = start
    movement++
    if (following.value && !browsing) return
    browsing = !following.value
    restored = undefined
    window.clearTimeout(saveTimer)
    saveTimer = window.setTimeout(flushPosition, 1000)
    if (following.value) flushPosition()
  }
  function align(view: HTMLElement) {
    if (!restored) return false
    const node = view.querySelector<HTMLElement>(
      '[data-message-key="' + CSS.escape(messageKey(restored.turn, restored.item)) + '"]',
    )
    if (!node) return false
    const top = view.getBoundingClientRect().top
    if (restored.width === view.clientWidth)
      view.scrollTop += node.getBoundingClientRect().top - top - restored.offset
    else {
      const rect = (node.querySelectorAll(blocks)[restored.block] ?? node).getBoundingClientRect()
      view.scrollTop += rect.top - top + rect.height * restored.fraction
    }
    return true
  }
  window.addEventListener('online', positions.retry)
  window.addEventListener(READ_CONNECTION_RESTORED, positions.retry)
  window.addEventListener('pagehide', flushPosition)
  document.addEventListener('visibilitychange', flushPosition)
  onBeforeUnmount(() => {
    flushPosition()
    window.removeEventListener('online', positions.retry)
    window.removeEventListener(READ_CONNECTION_RESTORED, positions.retry)
    window.removeEventListener('pagehide', flushPosition)
    document.removeEventListener('visibilitychange', flushPosition)
  })

  function cancelRead() {
    pendingRestore.value = undefined
    request?.abort()
    request = undefined
    busy.value = false
  }

  function reset() {
    flushPosition()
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
    pages.value = []
    historyIssue.value = false
    historyRead.value = false
    retryHistory.value = undefined
    liveGeneration++
    liveAdjusting = false
    clearLive()
    following.value = true
    error.value = ''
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
      reset()
      forbidden(ref)
      return true
    }
    return false
  }
  async function load(
    ref: SessionRef,
    kind: 'open' | 'restore' | 'latest' | 'older' | 'sync' | 'gap',
    openedAt = movement,
    segment = 0,
  ) {
    if (!identityCurrent(lifetime.signal)) return
    if (kind === 'open') {
      reset()
      archivedAtOpen = archived.value
      openingAccount = positions.account(ref)
      selected.value = { target: ref.target, epoch: ref.epoch, threadId: ref.threadId }
    } else if (busy.value || !selected.value || key(selected.value) !== key(ref)) return
    // Keep the selection and draft, but never retry an old page against a restarting service.
    if (updating()) return
    if (kind === 'latest' && history.value && (!following.value || !atLatest())) return
    let cursor = kind === 'older' ? pages.value[segment]?.nextCursor : undefined
    if (kind === 'older' && !cursor) return
    const ctl = (request = new AbortController())
    const signal = AbortSignal.any([ctl.signal, lifetime.signal])
    const archivedView = archived.value
    const automatic = kind === 'sync' || kind === 'gap'
    let opening = kind === 'open' || kind === 'restore'
    busy.value = true
    if (!automatic && kind !== 'restore') error.value = ''
    if (kind === 'older') following.value = false
    const read = async (cursor?: string, prefetch = false) => {
      const result = await adapter.readTranscript(ref, { archived: archivedView, cursor, prefetch }, signal)
      if (current(ref, signal)) {
        historyIssue.value = false
        historyRead.value = true
      }
      return result
    }
    // The first HTTP page can arrive after several live windows.
    const openPage = (page: HistoryPage) => {
      pages.value = reconcileOpen(pages.value, page)
    }
    const startBase = liveBase
    try {
      let page = kind === 'restore' ? history.value : await read(cursor ?? undefined)
      if (!page || !current(ref, signal)) return
      const movedDuringOpen = () => kind === 'restore' && (movement !== openedAt || !following.value)
      // Paint the newest turn before one optional continuation. Serialize it with
      // manual pagination and resume bookmark lookup against the merged page.
      const next = page.prefetchOlder && page.nextCursor
      if (kind === 'open' && (next || !positions.ready(ref, archivedView))) {
        pendingRestore.value = movement
        openPage(page)
        await nextTick()
        if (!current(ref, signal)) return
        if (chat.value && following.value) pinTail(chat.value)
        if (!next) return
        opening = false
        cursor = next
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
          seen.add(next)
          let older: HistoryPage
          try {
            older = await read(next)
          } catch (cause) {
            if (!current(ref, signal)) return
            // Keep the authorized first page on a transient history failure. Never retry or mask denial.
            if (
              cause instanceof ApiError &&
              (cause.status === 429 || cause.status >= 500 || cause.status === 0)
            )
              break
            throw cause
          }
          batch = older.turns
          if (!current(ref, signal) || movedDuringOpen()) return
          candidate = { ...older, turns: mergePages(older.turns, candidate.turns) }
        }
      }
      if (movedDuringOpen()) return
      if (cursor && page.nextCursor === cursor) throw new Error('历史分页游标未推进。')
      const previous = history.value
      if (
        (automatic || kind === 'latest') &&
        previous &&
        next &&
        (following.value || kind === 'gap') &&
        page.turns.length &&
        (reconcileTail(pages.value, page).length > pages.value.length ||
          (pages.value.length > 1 && !pages.value.at(-1)?.nextCursor))
      ) {
        const older = await read(next, true)
        if (!current(ref, signal) || older.nextCursor === next) return
        page = { ...older, turns: mergePages(older.turns, page.turns) }
      }
      if (kind === 'latest' && previous && (!following.value || !atLatest())) return
      const followTail = !automatic || (following.value && atLatest())
      if ((automatic || kind === 'latest') && previous && !page.turns.length) return
      const element = chat.value
      const height = element?.scrollHeight ?? 0
      const top = element?.scrollTop ?? 0
      const priorAnchor = element?.style.overflowAnchor ?? ''
      adjusting = true
      if (element) element.style.overflowAnchor = 'none'
      try {
        if (cursor && previous) {
          depth++
          pages.value = prependSegment(pages.value, segment, page)
        } else if (opening) openPage(page)
        else {
          const joined = reconcileTail(pages.value, page)
          // Keep newer WSS updates that arrived while the HTTP read was pending.
          if (startBase !== liveBase && joined.length > pages.value.length) return
          if (startBase !== liveBase && joined !== pages.value) {
            const tail = joined.at(-1)!
            tail.turns = overlayLiveTurns(tail.turns, liveBase)
          }
          pages.value = joined
        }
        // Restoring a bookmark from memory hasn't repaired an earlier failed prefetch.
        if (kind !== 'restore' || !historyIssue.value) {
          error.value = ''
          retryHistory.value = undefined
        }
        await nextTick()
        if (current(ref, signal) && element && chat.value === element) {
          if (opening && align(element)) following.value = false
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
      historyIssue.value = true
      if (!handleDenial(e, ref, opening) && (kind !== 'sync' || !transcript.value)) {
        retryHistory.value = undefined
        if (e instanceof ApiError && (e.status === 429 || e.code === 'TARGET_READ_UNAVAILABLE')) {
          const older = !!cursor && pages.value[segment]?.nextCursor === cursor
          const issue = older ? '更早记录暂未加载' : '历史消息暂未同步'
          error.value = issue + (e.requestId ? '（请求 ID：' + e.requestId + '）' : '')
          retryHistory.value = () => {
            if (!current(ref, signal)) return
            if (older && pages.value[segment]?.nextCursor === cursor)
              void load(ref, 'older', movement, segment)
            else void load(ref, 'gap')
          }
        } else error.value = (e as Error).message
      }
    } finally {
      if (request === ctl) {
        request = undefined
        busy.value = false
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
    if (!following.value && up && viewport.scrollTop < 40) older()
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
    liveReady,
    historyIssue,
    historyRead,
    retryHistory,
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
    progress,
    showTrack,
    showLatest,
    jumpsIdle,
    seek,
    jumpLatest,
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
