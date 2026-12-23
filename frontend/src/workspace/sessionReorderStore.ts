import type { DragSlot } from '../rowDrag'
import { shallowRef, watch, type Ref, type WatchSource } from 'vue'
import type { Organization } from '../domain/preferences'
import { scopeKey, type SessionRef } from '../domain/scope'
import type { SortMode } from '../sessionSorting'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'
import type { useScopedPreferences } from './preferencesStore'

type Options = {
  batchMode: Readonly<Ref<boolean>>
  archived: Readonly<Ref<boolean>>
  reorderPeers: Readonly<Ref<Map<string, Row[]>>>
  list: Readonly<Ref<HTMLElement | null>>
  sort: Ref<SortMode>
  prefs: Pick<ReturnType<typeof useScopedPreferences>, 'editable' | 'busy' | 'temporary'>
  currentRow: (scope: SessionRef) => Row | undefined
  changePreference: (scope: SessionRef, apply: (data: Organization) => void) => Promise<boolean>
  showToast: (message: string) => void
  resetOn: WatchSource[]
}

/** Pointer and keyboard reordering within the same authorized target, epoch and priority tier. */
export function useSessionReorder(options: Options) {
  const { batchMode, archived, reorderPeers, list, sort, prefs, currentRow, changePreference, showToast } =
    options
  const drag = shallowRef<{ source: Row; pointer: number; target?: Row; peers: Map<string, Row> } | null>(
    null,
  )
  function reorderable(row: Row) {
    return (
      !batchMode.value &&
      !archived.value &&
      !row.thread.needsAttention &&
      prefs.editable(row) &&
      !prefs.busy.value[scopeKey(row)] &&
      siblingsOf(row).length > 1
    )
  }
  function siblingsOf(row: Row) {
    return reorderPeers.value.get(rowKey(row)) ?? []
  }
  async function reorder(row: Row, target: Row) {
    if (!reorderable(row) || scopeKey(row) !== scopeKey(target)) return
    const siblings = siblingsOf(row)
    const from = siblings.findIndex((candidate) => rowKey(candidate) === rowKey(row))
    const to = siblings.findIndex((candidate) => rowKey(candidate) === rowKey(target))
    if (from < 0 || to < 0 || from === to) return
    const order = siblings.map((candidate) => candidate.threadId)
    order.splice(from, 1)
    order.splice(to, 0, row.threadId)
    const previous = sort.value
    const saved = changePreference(row, (data) => {
      const included = new Set(order)
      data.manualOrder = [...order, ...data.manualOrder.filter((id) => !included.has(id))]
    })
    sort.value = 'manual'
    if (!(await saved)) {
      if (sort.value === 'manual') sort.value = previous
    } else if (prefs.temporary(row)) showToast('手动排序仅在本次连接中保留。')
  }
  function move(row: Row, offset: number) {
    const siblings = siblingsOf(row)
    const index = siblings.findIndex((candidate) => rowKey(candidate) === rowKey(row))
    if (index < 0 || !siblings[index + offset]) return
    void reorder(row, siblings[index + offset])
  }
  function startDrag(row: Row, event: PointerEvent) {
    if (!event.isPrimary || drag.value || !reorderable(row)) return
    drag.value = {
      source: row,
      pointer: event.pointerId,
      peers: new Map(siblingsOf(row).map((r) => [rowKey(r), r])),
    }
  }
  function moveDrag(event: PointerEvent, slot: DragSlot) {
    const state = drag.value
    if (!state || state.pointer !== event.pointerId) return
    const entry = slot.target
    const candidate = state.peers.get(entry?.dataset.sessionKey ?? '')
    if (candidate || !entry) {
      state.target = candidate
      slot.place(entry, state.peers)
    }
    const bounds = list.value?.getBoundingClientRect()
    if (bounds && event.clientY < bounds.top + 24) list.value?.scrollBy(0, -14)
    else if (bounds && event.clientY > bounds.bottom - 24) list.value?.scrollBy(0, 14)
  }
  function endDrag(event: PointerEvent, cancel = false) {
    const state = drag.value
    if (!state || state.pointer !== event.pointerId) return
    drag.value = null
    const row = currentRow(state.source)
    if (row && !cancel && state.target) void reorder(row, state.target)
  }

  watch(options.resetOn, () => {
    drag.value = null
  })
  return { drag, reorderable, move, startDrag, moveDrag, endDrag }
}
