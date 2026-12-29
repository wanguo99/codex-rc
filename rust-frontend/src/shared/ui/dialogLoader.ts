import { shallowRef, watch, type Component } from 'vue'

type Intent = boolean | string | object | null | undefined

// Each opening owns the module and any named exports. Closing, replacing
// the request or disposing its scope must also invalidate a pending failure.
export function useDialogLoader<T extends { default: Component }>(
  intent: () => Intent,
  load: () => Promise<T>,
  close: () => void,
  showToast: (message: string) => void,
  ready?: (module: T) => void,
) {
  const dialog = shallowRef<T['default']>()
  watch(
    intent,
    async (pending, _, cleanup) => {
      if (!pending || dialog.value) return
      let current = true
      cleanup(() => {
        current = false
      })
      // Observe same-tick close and reopen synchronously, but let the new
      // scope finish updating before starting a dynamic import.
      await Promise.resolve()
      if (!current) return
      try {
        const module = await load()
        if (!current) return
        ready?.(module)
        dialog.value = module.default
      } catch {
        if (!current) return
        close()
        showToast('会话操作加载失败，请刷新页面后重试。')
      }
    },
    { immediate: true, flush: 'sync' },
  )
  return dialog
}
