import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useTemplateRef } from 'vue'
import type { DirectorySelection, DirectoryTreePage, DirectoryTreeQuery } from '../../domain/lifecycle'
import type { EnvironmentScope } from '../../domain/scope'
import type { DirectorySource } from './directorySource'

export interface DirectoryTreeProps {
  scope: EnvironmentScope
  read: DirectorySource['browse']
  busy: boolean
  mkdir: DirectorySource['mkdir']
  notSent: DirectorySource['notSent']
}

// Even a malformed non-empty token must not turn a drive or the virtual root
// into a selectable project. Actual path and signature checks stay server-side.
function selection(page?: DirectoryTreePage): DirectorySelection | null {
  if (
    !page ||
    !page.cwd ||
    /^(?:[A-Za-z]:)?[\\/]$/.test(page.cwd) ||
    !page.breadcrumbs.at(-1)?.token ||
    !page.selectionToken
  )
    return null
  return { directoryId: page.cwd, directoryToken: page.selectionToken }
}

export function useDirectoryTree(
  props: DirectoryTreeProps,
  select: (choice: DirectorySelection | null) => void,
  creating: (value: boolean) => void,
) {
  const page = shallowRef<DirectoryTreePage>()
  const selectable = computed(() => selection(page.value))
  const showHidden = ref(false)
  const visible = computed(() => {
    const items = page.value?.items ?? []
    return showHidden.value ? items : items.filter((item) => !item.name.startsWith('.'))
  })
  const parent = computed(() => page.value?.breadcrumbs.at(-2))
  const entries = useTemplateRef<HTMLElement>('entries')
  const breadcrumbs = useTemplateRef<HTMLElement>('breadcrumbs')
  const editing = ref(false)
  const name = ref('')
  const nameInput = useTemplateRef<HTMLInputElement>('nameInput')
  const createError = ref('')
  const loading = ref(false)
  const error = ref('')
  const disabled = computed(() => props.busy || loading.value)
  const controller = new AbortController()
  const seen = new Set<string>()
  let last: DirectoryTreeQuery = { directory: null, cursor: null }

  async function load(directory: string | null, cursor: string | null = null) {
    if (disabled.value) return
    editing.value = false
    last = { directory, cursor }
    select(null)
    error.value = ''
    loading.value = true
    // Keep Escape and Tab inside the picker while the triggering button is disabled.
    entries.value?.focus({ preventScroll: true })
    try {
      const result = await props.read(props.scope, last, controller.signal)
      if (controller.signal.aborted) return
      if (cursor) {
        const previous = page.value
        if (!previous || previous.cwd !== result.cwd) throw new Error('目录已变化，请重新浏览。')
        if (result.nextCursor && seen.has(result.nextCursor)) throw new Error('目录分页未推进。')
        seen.add(cursor)
        const nodes = new Map([...previous.items, ...result.items].map((item) => [item.name, item]))
        page.value = { ...result, items: [...nodes.values()] }
      } else {
        seen.clear()
        page.value = result
        await resetScroll()
      }
      if (!controller.signal.aborted) select(selectable.value)
    } catch (e) {
      if (!controller.signal.aborted) error.value = (e as Error).message
    } finally {
      loading.value = false
    }
  }
  function retry() {
    return load(last.directory, last.cursor)
  }
  function more() {
    if (page.value?.nextCursor && !error.value) return load(last.directory, page.value.nextCursor)
  }
  async function resetScroll() {
    await nextTick()
    if (entries.value) entries.value.scrollTop = 0
    if (breadcrumbs.value) breadcrumbs.value.scrollLeft = breadcrumbs.value.scrollWidth
  }
  async function editName() {
    if (disabled.value || editing.value || error.value || !selectable.value) return
    editing.value = true
    name.value = ''
    createError.value = ''
    select(null)
    await nextTick()
    nameInput.value?.focus()
  }
  function cancel() {
    if (disabled.value) return
    editing.value = false
    createError.value = ''
    select(selectable.value)
  }
  async function createFolder() {
    const parent = page.value?.breadcrumbs.at(-1)?.token
    if (!parent || !selectable.value || !editing.value || disabled.value || !name.value.trim()) return
    loading.value = true
    let verify = false
    creating(true)
    createError.value = ''
    try {
      const result = await props.mkdir(props.scope, { parent, name: name.value.trim() }, controller.signal)
      if (controller.signal.aborted) return
      if (!selection(result)) throw new Error('新建目录未确认。')
      editing.value = false
      seen.clear()
      last = { directory: result.breadcrumbs.at(-1)!.token, cursor: null }
      page.value = result
      select(selectable.value)
      await resetScroll()
    } catch (e) {
      if (controller.signal.aborted) return
      verify = !props.notSent(e)
      createError.value = verify ? '创建结果未确认，请核对父目录，勿重复创建。' : (e as Error).message
    } finally {
      loading.value = false
      if (!controller.signal.aborted) creating(false)
    }
    if (verify) {
      editing.value = false
      await nextTick()
      if (!controller.signal.aborted) await load(parent)
    }
  }
  onMounted(() => load(null))
  onBeforeUnmount(() => controller.abort())

  return {
    page,
    showHidden,
    visible,
    parent,
    editing,
    name,
    createError,
    loading,
    error,
    disabled,
    selectable,
    load,
    editName,
    cancel,
    createFolder,
    retry,
    more,
  }
}
