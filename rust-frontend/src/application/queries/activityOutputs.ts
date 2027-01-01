import { computed, onBeforeUnmount, ref, shallowRef, watchEffect, type Ref } from 'vue'
import { needsOutput } from '../../domain/activity'
import type { ContentField, Item, ItemContentPage } from '../../domain/session'

export type ActivityOutputs = {
  connected: boolean
  inlineOutput?: boolean
  loadContent?: (
    itemId: string,
    field: ContentField,
    offset: number,
    signal: AbortSignal,
  ) => Promise<ItemContentPage>
}

type Segment = { id: string; text: string; next: number | null; offset: number }
type Pending = { id: string; controller: AbortController }

export function useActivityOutputs(source: ActivityOutputs, visible: Readonly<Ref<Item[]>>) {
  // Only one manual segment is retained. The live panel instead completes
  // eligible items serially, using a fresh request slot for each item.
  const segment = ref<Segment | null>(null)
  const pending = shallowRef<Pending | null>(null)
  const complete = ref(new Map<string, string>())
  const outputErrors = ref(new Map<string, string>())
  const reading = computed(() => pending.value?.id ?? '')
  function cancel() {
    pending.value?.controller.abort()
    pending.value = null
  }
  onBeforeUnmount(cancel)

  async function readOutput(id: string, automatic = false) {
    const read = source.loadContent
    if (!read || !source.connected || pending.value) return
    const current = new AbortController()
    pending.value = { id, controller: current }
    if (!automatic) outputErrors.value.clear()
    const start = !automatic && segment.value?.id === id ? (segment.value.next ?? 0) : 0
    const parts: string[] = []
    let offset: number | null = start
    try {
      while (offset !== null && (automatic || parts.length < 4)) {
        const page: ItemContentPage = await read(id, 'output', offset, current.signal)
        if (current.signal.aborted) return
        if (page.nextOffset !== null && (!Number.isSafeInteger(page.nextOffset) || page.nextOffset <= offset))
          throw new Error('输出分页位置未推进。')
        parts.push(page.text)
        offset = page.nextOffset
      }
      const text = parts.join('')
      if (automatic) complete.value.set(id, text)
      else segment.value = { id, text, next: offset, offset: start }
    } catch (e) {
      if (!current.signal.aborted) outputErrors.value.set(id, (e as Error).message)
    } finally {
      if (pending.value?.controller === current) pending.value = null
    }
  }

  watchEffect(() => {
    if (!source.connected || !source.loadContent) {
      cancel()
      outputErrors.value.clear()
      return
    }
    const items = visible.value
    const active = pending.value
    if (active) {
      const current = items.find((item) => item.id === active.id)
      if (current && (!source.inlineOutput || needsOutput(current))) return
      cancel()
    }
    if (!source.inlineOutput) return
    const next = items.find(
      (item) => needsOutput(item) && !complete.value.has(item.id) && !outputErrors.value.has(item.id),
    )
    if (next) void readOutput(next.id, true)
  })

  const renderedItems = computed(() =>
    visible.value.map((item) => {
      const selected = segment.value
      if (selected?.id === item.id)
        return { ...item, output: selected.text, truncatedOutput: selected.next !== null }
      const output = complete.value.get(item.id)
      return output === undefined ? item : { ...item, output, truncatedOutput: false }
    }),
  )
  return { segment, reading, outputErrors, renderedItems, readOutput }
}
