import { useTemplateRef, computed, nextTick, ref } from 'vue'
import type { SessionAction, SessionMenuKey } from '../../domain/appearance'
import type { MenuLifecycleAction } from '../../domain/lifecycle'

interface MenuState {
  mobile: boolean
  preferences?: { busy: boolean }
  thread: { attached: boolean }
  progress?: unknown
  archived: boolean
  actions: { kind: MenuLifecycleAction; enabled: boolean }[]
  busy: boolean
  pending: string[]
  canCopy: boolean
  canInspect: boolean
  favorites: SessionAction[]
  order: SessionAction[]
  saveMenu: (key: SessionMenuKey, actions: SessionAction[], original: SessionAction[]) => Promise<boolean>
  settingsReady: boolean
  settingsBusy: boolean
}

export function useSessionMenu(props: MenuState) {
  const allOpen = ref(false)
  const editButton = useTemplateRef<HTMLButtonElement[]>('editButton')
  const editing = ref<{ key: SessionMenuKey; initial: SessionAction[] }>()
  const saving = ref(false)
  const failed = ref(false)
  function available(id: SessionAction) {
    switch (id) {
      case 'pin':
        return !!props.preferences
      case 'copyResume':
      case 'mute':
        return !props.archived
      case 'copyId':
        return true
      case 'details':
      case 'search':
        return props.canInspect
      case 'plan':
        return !!props.progress
      case 'goal':
      case 'children':
        return !!props.progress && props.thread.attached
      default:
        return props.actions.some((item) => item.kind === id)
    }
  }
  function disabled(id: SessionAction) {
    if (props.busy || saving.value) return true
    switch (id) {
      case 'pin':
        return props.preferences?.busy
      case 'copyId':
      case 'copyResume':
        return !props.canCopy
      case 'mute':
        return !props.settingsReady || props.settingsBusy
      case 'rename':
      case 'unarchive':
      case 'delete':
        return !!props.pending.length || !props.actions.find((item) => item.kind === id)?.enabled
      default:
        return false
    }
  }
  const groups = computed(() => {
    const all = props.order.filter(available)
    const more = !props.mobile && all.length > 4
    return [
      { common: false, title: '全部操作', ids: more && !allOpen.value ? all.slice(0, 4) : all, more },
      { common: true, title: '常用操作', ids: props.favorites.filter(available), more: false },
    ]
  })
  function edit(common: boolean) {
    failed.value = false
    editing.value = common
      ? { key: 'sessionMenuActions', initial: [...props.favorites] }
      : { key: 'sessionMenuOrder', initial: [...props.order] }
  }
  async function cancel() {
    const key = editing.value?.key
    editing.value = undefined
    await nextTick()
    editButton.value?.find((el) => el.dataset.key === key)?.focus({ preventScroll: true })
  }
  async function save(actions: SessionAction[]) {
    if (!editing.value || saving.value || props.settingsBusy) return
    saving.value = true
    try {
      const { key, initial } = editing.value
      failed.value = !(await props.saveMenu(key, actions, initial))
      if (!failed.value) await cancel()
    } finally {
      saving.value = false
    }
  }

  return { allOpen, editing, saving, failed, available, disabled, groups, edit, cancel, save }
}
