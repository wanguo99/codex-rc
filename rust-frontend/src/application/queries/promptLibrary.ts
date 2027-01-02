import { onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import type { PromptPort, PromptSnapshot } from '../../ports/prompts'

export function usePromptLibrary(port: PromptPort, scope: Readonly<Ref<string | null>>) {
  const items = ref<string[]>([])
  const ready = ref(false)
  const busy = ref(false)
  const error = ref('')
  let revision = 0
  let generation = 0
  let reader: AbortController | null = null
  let active = true

  function apply(value: PromptSnapshot) {
    if (
      !Number.isSafeInteger(value.revision) ||
      value.revision < revision ||
      !Array.isArray(value.items) ||
      value.items.some((text) => typeof text !== 'string')
    )
      throw new Error('提示词格式不兼容。')
    revision = value.revision
    items.value = [...value.items]
    ready.value = true
    error.value = ''
  }
  async function refresh() {
    if (!busy.value) await read()
  }
  async function read() {
    if (!active || !scope.value || reader) return
    const started = generation
    const ctl = (reader = new AbortController())
    try {
      const value = await port.read(AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)]))
      if (started === generation && !ctl.signal.aborted) apply(value)
    } catch {
      if (started === generation && !ctl.signal.aborted) {
        ready.value = false
        error.value = '提示词暂不可用，请重新读取。'
      }
    } finally {
      if (reader === ctl) reader = null
    }
  }
  async function save(next: string[]) {
    if (!active || !scope.value || busy.value || !ready.value) return false
    const started = generation
    const expected = JSON.stringify(next)
    const expectedRevision = revision + Number(expected !== JSON.stringify(items.value))
    reader?.abort()
    reader = null
    busy.value = true
    error.value = ''
    try {
      const value = await port.save({ revision, items: [...next] })
      if (started !== generation) return false
      if (value.revision !== expectedRevision || JSON.stringify(value.items) !== expected)
        throw new Error('提示词保存回执不匹配。')
      apply(value)
      return true
    } catch {
      if (started !== generation) return false
      ready.value = false
      error.value = '保存结果待核对，请重新读取后再修改。'
      // Keep ownership through readback. A ready watcher must not start a
      // second save before this one's finally releases the lock.
      await read()
      if (started !== generation) return false
      const confirmed =
        ready.value && revision >= expectedRevision && JSON.stringify(items.value) === expected
      if (!confirmed && ready.value) error.value = '提示词已更新，请核对列表后重新保存。'
      return confirmed
    } finally {
      if (started === generation) busy.value = false
    }
  }
  function reset() {
    generation++
    reader?.abort()
    reader = null
    ready.value = false
    busy.value = false
    error.value = ''
    items.value = []
    revision = 0
  }
  watch(
    scope,
    () => {
      reset()
      const started = generation
      queueMicrotask(() => {
        if (started === generation) void refresh()
      })
    },
    { immediate: true, flush: 'sync' },
  )
  onMounted(() => {
    window.addEventListener('online', refresh)
    window.addEventListener(port.restoredEvent, refresh)
  })
  onBeforeUnmount(() => {
    active = false
    window.removeEventListener('online', refresh)
    window.removeEventListener(port.restoredEvent, refresh)
    reset()
  })
  return { items, ready, busy, error, refresh, save }
}
export type PromptLibrary = ReturnType<typeof usePromptLibrary>
