import { computed, nextTick, ref, watch, type Ref } from 'vue'
import { useActivityPages, type ActivityPages } from '../../application/queries/activityPages'
import { useActivityOutputs, type ActivityOutputs } from '../../application/queries/activityOutputs'
import { overlayActivity, recentActivity } from '../../domain/activity'
import type { Item } from '../../domain/session'

type Props = ActivityPages & ActivityOutputs & { liveItems?: Item[] }

export function useTurnActivity(props: Props, outputView: Readonly<Ref<HTMLElement | null>>) {
  const recent = ref<Item[]>([])
  watch(
    () => props.liveItems,
    (snapshot) => (recent.value = recentActivity(recent.value, snapshot)),
    { immediate: true },
  )
  const { items, ...pages } = useActivityPages(props)
  const visibleItems = computed(() => overlayActivity(items.value, recent.value))
  const outputs = useActivityOutputs(props, visibleItems)

  // A first live snapshot may already be present when the lazy panel mounts.
  watch(
    outputView,
    (view) => {
      if (props.inlineOutput && view) view.scrollTop = view.scrollHeight
    },
    { flush: 'post' },
  )
  watch(outputs.renderedItems, async () => {
    const view = outputView.value
    if (!props.inlineOutput || !view || view.scrollHeight - view.clientHeight - view.scrollTop > 16) return
    const position = view.scrollTop
    await nextTick()
    if (outputView.value === view && view.scrollTop === position) view.scrollTop = view.scrollHeight
  })
  return { ...pages, visibleItems, ...outputs }
}
