import { media } from '../../shared/browser/media'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, useTemplateRef, type Ref } from 'vue'
import type { DirectorySelection } from '../../domain/lifecycle'
import { scopeKey, type EnvironmentScope } from '../../domain/scope'
import { directoryName } from '../../domain/sessionGroups'
import type { DirectorySource } from './directorySource'

type Workspace = { id: string; cwd: string; name: string }

/** A draft choice belongs to this picker visit and target incarnation only. */
export function useDirectoryPicker(
  target: Readonly<Ref<EnvironmentScope | undefined>>,
  read: DirectorySource['read'],
  close: () => void,
) {
  const targetKey = computed(() => (target.value ? scopeKey(target.value) : ''))
  const browsing = ref(false)
  const browsed = ref<DirectorySelection | null>(null)
  const items = ref<Workspace[]>([]),
    selected = ref(''),
    loading = ref(true),
    working = ref(false),
    makingDirectory = ref(false),
    busy = computed(() => working.value || makingDirectory.value),
    error = ref(''),
    readError = ref(''),
    query = ref(''),
    complete = ref(true),
    catalogValid = ref(false),
    nextCursor = ref<string | null>(null)
  const seen = new Set<string>()
  let generation = 0,
    controller = new AbortController()
  let timer: number | undefined
  const filtered = computed(() =>
    items.value.filter((i) =>
      (i.name + ' ' + i.cwd).toLowerCase().includes(query.value.trim().toLowerCase()),
    ),
  )
  const choice = computed(() => {
    if (browsing.value) return browsed.value
    if (!catalogValid.value || !filtered.value.some((item) => item.id === selected.value)) return null
    return { directoryId: selected.value }
  })
  const picking = ref(false)
  const opener = useTemplateRef<HTMLButtonElement>('opener')
  const closeButton = useTemplateRef<HTMLButtonElement>('closeButton')
  const chosen = ref<DirectorySelection | null>(null)

  // A late receipt cannot complete another dialog, target or connection.
  function currentAttempt() {
    const key = targetKey.value
    const attempt = generation
    return () => key === targetKey.value && generation === attempt
  }
  function selectDirectory(value: DirectorySelection | null) {
    browsed.value = value
    error.value = ''
  }
  async function load(more = false) {
    const scope = target.value
    if (!picking.value || busy.value || browsing.value || !scope) return
    const cursor = more ? nextCursor.value : null
    if (more && (!cursor || seen.has(cursor))) return
    controller.abort()
    controller = new AbortController()
    const current = ++generation
    loading.value = true
    if (!more) {
      catalogValid.value = false
      nextCursor.value = null
      seen.clear()
    }
    readError.value = ''
    try {
      const page = await read(scope, cursor, controller.signal)
      if (current !== generation) return
      const result = {
        ...page,
        items: page.items.map((entry) => ({
          ...entry,
          name: directoryName(entry.cwd),
        })),
      }
      if (cursor && page.nextCursor === cursor) throw new Error('目录分页未推进。')
      if (cursor) seen.add(cursor)
      items.value = more
        ? [...new Map([...items.value, ...result.items].map((item) => [item.id, item])).values()]
        : result.items
      nextCursor.value = page.nextCursor && !seen.has(page.nextCursor) ? page.nextCursor : null
      complete.value = result.complete
      catalogValid.value = true
      if (!items.value.some((item) => item.id === selected.value)) selected.value = ''
    } catch (e) {
      if (current === generation) {
        readError.value = (e as Error).message
      }
    } finally {
      if (current === generation) loading.value = false
    }
  }
  function resetPicker(browse: boolean) {
    controller.abort()
    generation++
    makingDirectory.value = false
    browsing.value = browse
    selectDirectory(null)
    items.value = []
    selected.value = ''
    readError.value = ''
    query.value = ''
    nextCursor.value = null
    complete.value = true
    catalogValid.value = false
    loading.value = false
    if (picking.value && !browse && target.value) void load()
  }
  function showPicker() {
    picking.value = true
    resetPicker(false)
    if (matchMedia(media.directory).matches)
      history.pushState({ ...history.state, directoryPicker: true }, '')
    void nextTick(() => closeButton.value?.focus())
  }
  function leavePicker() {
    picking.value = false
    resetPicker(false)
    if (history.state?.directoryPicker) history.back()
    void nextTick(() => opener.value?.focus())
  }
  function dismiss() {
    if (busy.value) return
    if (picking.value) leavePicker()
    else close()
  }
  function back() {
    if (!picking.value) return
    if (busy.value) history.pushState({ ...history.state, directoryPicker: true }, '')
    else leavePicker()
  }
  function confirmChoice() {
    if (!choice.value || busy.value || loading.value) return
    chosen.value = choice.value
    leavePicker()
  }
  watch(
    targetKey,
    () => {
      chosen.value = null
      working.value = false
      resetPicker(false)
    },
    { immediate: true, flush: 'sync' },
  )
  onMounted(() => {
    window.addEventListener('popstate', back)
    timer = window.setInterval(() => {
      if (picking.value && !browsing.value && !busy.value && !loading.value) void load()
    }, 60_000)
  })
  onBeforeUnmount(() => {
    generation++
    controller.abort()
    window.removeEventListener('popstate', back)
    if (picking.value && history.state?.directoryPicker) history.back()
    clearInterval(timer)
  })

  return {
    browsing,
    items,
    selected,
    loading,
    working,
    makingDirectory,
    busy,
    error,
    readError,
    query,
    complete,
    catalogValid,
    nextCursor,
    filtered,
    choice,
    picking,
    chosen,
    selectDirectory,
    load,
    resetPicker,
    showPicker,
    dismiss,
    confirmChoice,
    targetKey,
    currentAttempt,
  }
}
