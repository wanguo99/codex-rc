<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

const props = defineProps<{
  root: HTMLElement | null
  enabled: boolean
  pinned?: boolean
  signature: string
}>()
const element = ref<HTMLElement | null>(null),
  rendered = ref(true),
  measured = ref(0)
let width = 0,
  intersects = true
let intersection: IntersectionObserver | undefined, resize: ResizeObserver | undefined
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
  // Preserve focused controls and an explicitly expanded execution-history panel.
  if (el.contains(document.activeElement) || el.querySelector('.activity-toggle[aria-expanded="true"]'))
    return
  if (rendered.value) {
    measure()
    if (measured.value > 0) rendered.value = false
  }
}

async function remeasure() {
  rendered.value = true
  await nextTick()
  measure()
  evaluate()
}

function disconnect() {
  intersection?.disconnect()
  resize?.disconnect()
  intersection = undefined
  resize = undefined
}

watch(
  [element, () => props.root, () => props.enabled],
  ([el, root, enabled]) => {
    disconnect()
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
    measure()
    // Only evict blocks after their actual rendered height is measured. Never
    // use estimated placeholder sizes for a long turn or the first open.
    intersection = new IntersectionObserver(
      ([entry]) => {
        if (!entry) return
        intersects = entry.isIntersecting
        evaluate()
      },
      { root, rootMargin: '1000px 0px' },
    )
    resize = new ResizeObserver(() => {
      const currentWidth = el.getBoundingClientRect().width
      if (!rendered.value && currentWidth > 0 && Math.abs(currentWidth - width) > 0.5) void remeasure()
      else if (rendered.value) {
        measure()
        evaluate()
      }
    })
    intersection.observe(el)
    resize.observe(el)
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
onBeforeUnmount(disconnect)
</script>

<template>
  <section
    ref="element"
    class="turn"
    :class="{ 'turn-placeholder': !showContent }"
    :style="placeholderStyle"
    :aria-hidden="showContent ? undefined : true"
  >
    <slot v-if="showContent" />
  </section>
</template>
