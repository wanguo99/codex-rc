import { useTemplateRef, computed, nextTick, ref, type Ref } from 'vue'
import type WorkspaceListActions from './WorkspaceListActions.vue'

export function useListSearch(search: Ref<string>, query: Ref<string>, submitSearch: () => void) {
  const listActions = ref<InstanceType<typeof WorkspaceListActions> | null>(null)
  const listSearchInput = useTemplateRef<HTMLInputElement>('listSearchInput')
  const listSearchOpen = ref(false)
  const listSearchVisible = computed(() => listSearchOpen.value || !!search.value || !!query.value)
  function toggleListSearch() {
    if (listSearchVisible.value) {
      search.value = ''
      listSearchOpen.value = false
      submitSearch()
      void nextTick(() => listActions.value?.focusSearch())
    } else {
      listSearchOpen.value = true
      void nextTick(() => listSearchInput.value?.focus({ preventScroll: true }))
    }
  }

  return { listActions, listSearchVisible, toggleListSearch }
}
