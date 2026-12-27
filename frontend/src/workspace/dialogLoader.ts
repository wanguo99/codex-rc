import { shallowRef, watch, type Component } from 'vue'

// Loading a dialog must never start an operation. Drop a late result after
// cancellation, revocation or unmount, including a stale load error.
export function useDialogLoader<T extends Component>(
  open: () => boolean,
  load: () => Promise<{ default: T }>,
  close: () => void,
  showToast: (message: string) => void,
) {
  const dialog = shallowRef<T>()
  watch(open, async (pending, _, cleanup) => {
    if (!pending || dialog.value) return
    let current = true
    cleanup(() => {
      current = false
    })
    try {
      const module = await load()
      if (current) dialog.value = module.default
    } catch {
      if (current) {
        close()
        showToast('会话操作加载失败，请刷新页面后重试。')
      }
    }
  })
  return dialog
}
