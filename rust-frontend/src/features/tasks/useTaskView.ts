import { ref, shallowRef, watch } from 'vue'

// Start fetching alongside the scoped read. Only component code is cached
// across visits. Results and error state belong to this panel instance.
export function useTaskView<T>(active: () => boolean, load: () => Promise<{ default: T }>) {
  const component = shallowRef<T>()
  const failed = ref(false)
  watch(
    active,
    async (open, _, cleanup) => {
      failed.value = false
      if (!open || component.value) return
      let current = true
      cleanup(() => (current = false))
      try {
        const view = await load()
        if (current) component.value = view.default
      } catch {
        if (current) failed.value = true
      }
    },
    { immediate: true },
  )
  return { component, failed }
}
