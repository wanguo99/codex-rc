import { ref, shallowRef, watch } from 'vue'

// Start fetching alongside the scoped read. Only component code is cached
// across visits. Results and error state belong to this panel instance.
export function useAgentView(active: () => boolean) {
  const AgentDetails = shallowRef<(typeof import('./AgentDetails.vue'))['default']>()
  const failed = ref(false)
  watch(
    active,
    async (open, _, cleanup) => {
      failed.value = false
      if (!open || AgentDetails.value) return
      let current = true
      cleanup(() => (current = false))
      try {
        const view = await import('./AgentDetails.vue')
        if (current) AgentDetails.value = view.default
      } catch {
        if (current) failed.value = true
      }
    },
    { immediate: true },
  )
  return { AgentDetails, failed }
}
