import { moveManualRow } from '../../domain/manualOrder'
import type { DragSlot } from '../../shared/browser/rowDrag'
import { shallowRef, watch, type Ref, type WatchSource } from 'vue'
import type { SessionRef } from '../../domain/scope'
import type { SortMode } from '../../domain/sessionSorting'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'
import type { useScopedPreferences } from './preferencesStore'

type Options = {
  batchMode: Readonly<Ref<boolean>>
  archived: Readonly<Ref<boolean>>
  reorderPeers: Readonly<Ref<Map<string, Row[]>>>
  list: Readonly<Ref<HTMLElement | null>>
  sort: Ref<SortMode>
  prefs: Pick<ReturnType<typeof useScopedPreferences>, 'pendingEdit' | 'reorder' | 'binding'>
  currentRow: (scope: SessionRef) => Row | undefined
  showToast: (message: string) => void
  resetOn: WatchSource[]
}

/** One visible priority tier, keeping each row's target and epoch throughout the gesture. */
export function useSessionReorder(options: Options) {
  const { batchMode, archived, reorderPeers, list, sort, prefs, currentRow, showToast } = options
  const drag = shallowRef<{
    source: Row
    pointer: number
    target?: Row
    peers: ReturnType<typeof capture>
  } | null>(null)
  const saving = shallowRef(false)
  let generation = 0
  function reorderable(row: Row) {
    return !batchMode.value && !archived.value && !saving.value && siblingsOf(row).length > 1
  }
  function siblingsOf(row: Row) {
    return reorderPeers.value.get(rowKey(row)) ?? []
  }
  function capture(rows: Row[]) {
    return new Map(rows.map((row) => [rowKey(row), { row, binding: prefs.binding?.(row) }]))
  }
  function unchanged(row: Row, peers: ReturnType<typeof capture>) {
    const current = siblingsOf(row)
    const before = [...peers.entries()]
    if (
      current.length === before.length &&
      before.every(
        ([key, peer], i) => rowKey(current[i]) === key && prefs.binding?.(current[i]) === peer.binding,
      )
    )
      return true
    showToast('会话列表已变化，请重新拖动。')
    return false
  }
  async function reorder(row: Row, target: Row | number) {
    if (!reorderable(row)) return
    const siblings = siblingsOf(row)
    const order = moveManualRow(siblings, row, target, rowKey)
    if (!order) return
    // Opening a row can still be saving its read marker when the user
    // drags it. Wait for that revision, without queuing a second move.
    saving.value = true
    try {
      const pending = new Set(siblings.map(prefs.pendingEdit))
      pending.delete(undefined)
      if (pending.size) {
        const started = generation
        const peers = capture(siblings)
        const ok = (await Promise.all(pending)).every(Boolean)
        if (!ok || started !== generation || !unchanged(row, peers)) return
      }
      const previous = sort.value
      const saved = prefs.reorder(order)
      sort.value = 'manual'
      const result = await saved
      if (!result) {
        if (sort.value === 'manual') sort.value = previous
      } else if (result === 'temporary') showToast('手动排序仅在本次连接中保留。')
    } finally {
      saving.value = false
    }
  }
  function move(row: Row, offset: number) {
    void reorder(row, offset)
  }
  function startDrag(row: Row, event: PointerEvent) {
    if (!event.isPrimary || drag.value || !reorderable(row)) return
    drag.value = {
      source: row,
      pointer: event.pointerId,
      peers: capture(siblingsOf(row)),
    }
  }
  function moveDrag(event: PointerEvent, slot: DragSlot) {
    const state = drag.value
    if (!state || state.pointer !== event.pointerId) return
    const entry = slot.target
    const candidate = state.peers.get(entry?.dataset.sessionKey ?? '')?.row
    state.target = candidate
    slot.place(candidate ? entry : undefined, state.peers)
    const bounds = list.value?.getBoundingClientRect()
    if (bounds && event.clientY < bounds.top + 24) list.value?.scrollBy(0, -14)
    else if (bounds && event.clientY > bounds.bottom - 24) list.value?.scrollBy(0, 14)
  }
  function endDrag(event: PointerEvent, cancel = false) {
    const state = drag.value
    if (!state || state.pointer !== event.pointerId) return
    drag.value = null
    const row = currentRow(state.source)
    if (!row || cancel || !state.target) return
    if (unchanged(row, state.peers)) void reorder(row, state.target)
  }

  // A surviving row may still have pointer capture or a pending long press.
  // Cancel the DOM gesture as well as its candidate before accepting another move.
  let gestures: AbortController | undefined
  const dragSignal = () => (gestures ??= new AbortController()).signal
  watch(
    options.resetOn,
    () => {
      generation++
      drag.value = null
      gestures?.abort()
      gestures = undefined
    },
    { flush: 'sync' },
  )
  return { drag, dragSignal, reorderable, move, startDrag, moveDrag, endDrag }
}
