import { computed, nextTick, ref, watch, type Ref } from 'vue'
import { observeVisibility } from '../../observeVisibility'

export type VirtualBlockProps = {
  root: HTMLElement | null
  enabled: boolean
  pinned?: boolean
  signature: string
}

export function useVirtualBlock(props: VirtualBlockProps, element: Readonly<Ref<HTMLElement | null>>) {
  const rendered = ref(true),
    measured = ref(0)
  let width = 0,
    intersects = true
  let generation = 0
  const showContent = computed(() => props.pinned || rendered.value)
  const placeholderStyle = computed(() => (showContent.value ? undefined : { height: `${measured.value}px` }))

  function measure() {
    const rect = element.value?.getBoundingClientRect()
    if (showContent.value && rect && rect.width > 0 && rect.height > 0) {
      width = rect.width
      measured.value = rect.height
    }
  }

  function evaluate() {
    const el = element.value
    if (!el || !props.enabled || props.pinned || intersects || !measured.value) {
      rendered.value = true
      return
    }
    if (el.contains(document.activeElement)) return
    const selection = window.getSelection()
    if (selection && !selection.isCollapsed && selection.containsNode(el, true)) return
    if (rendered.value) {
      measure()
      if (measured.value > 0) rendered.value = false
    }
  }

  async function remeasure() {
    const started = generation
    rendered.value = true
    await nextTick()
    if (generation !== started) return
    measure()
    evaluate()
  }

  watch(
    [element, () => props.root, () => props.enabled],
    ([el, root, enabled], _, cleanup) => {
      const visible = showContent.value
      measured.value = width = 0
      intersects = true
      rendered.value = true
      if (
        !el ||
        !root ||
        !enabled ||
        typeof IntersectionObserver === 'undefined' ||
        typeof ResizeObserver === 'undefined'
      )
        return
      const started = generation
      if (visible) measure()
      else void remeasure()
      // Only evict blocks after their actual rendered height is measured. Never
      // use estimated placeholder sizes for a long turn or the first open.
      const intersection = observeVisibility(
        el,
        (visible) => {
          if (generation !== started) return
          intersects = visible
          evaluate()
        },
        { root, rootMargin: '1000px 0px' },
      )
      const resize = new ResizeObserver(() => {
        if (generation !== started) return
        const currentWidth = el.getBoundingClientRect().width
        if (!rendered.value && currentWidth > 0 && Math.abs(currentWidth - width) > 0.5) void remeasure()
        else if (rendered.value) {
          measure()
          evaluate()
        }
      })
      resize.observe(el)
      cleanup(() => {
        generation++
        intersection.disconnect()
        resize.disconnect()
      })
    },
    { flush: 'post' },
  )

  watch(
    () => props.signature,
    () => {
      if (!rendered.value) void remeasure()
    },
  )
  watch(() => props.pinned, evaluate, { flush: 'post' })
  return { showContent, placeholderStyle }
}
