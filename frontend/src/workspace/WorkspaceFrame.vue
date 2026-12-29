<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { LIST_WIDTH } from '../appearance'

import { chatSwipe } from './touchNavigation'
const props = defineProps<{
  listWidth: number
  chatWidth: number
  mobile: boolean
  mobileChat: boolean
  chatScope?: string
  railOpen: boolean
  contentInactive?: boolean
}>()
const emit = defineEmits<{
  chatBack: []
  chatForward: []
  previewForward: [open: boolean]
  closeRail: []
  'update:listWidth': [width: number]
}>()
const drawerOpen = computed(() => props.mobile && props.railOpen)
const railSwipe = chatSwipe(
  () => (drawerOpen.value && !props.contentInactive ? 'rail' : undefined),
  () => emit('closeRail'),
  'rail',
)
const swipe = chatSwipe(
  () =>
    props.mobile && props.mobileChat && !props.contentInactive && !drawerOpen.value
      ? props.chatScope
      : undefined,
  (back) => (back ? emit('chatBack') : emit('chatForward')),
  (open) => emit('previewForward', open),
)
const railExpanded = computed(() => !props.mobile && props.railOpen)
const sessions = ref<HTMLElement | null>(null)
const listId = useId()
const dragWidth = ref<number | null>(null)
let drag: { pointer: number; x: number; width: number } | undefined

function boundedWidth(width: number) {
  return Math.min(LIST_WIDTH.max, Math.max(LIST_WIDTH.min, Math.round(width)))
}
function beginResize(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0 || !sessions.value) return
  const separator = event.currentTarget as HTMLElement
  const width = sessions.value.offsetWidth
  separator.focus({ preventScroll: true })
  separator.setPointerCapture(event.pointerId)
  drag = { pointer: event.pointerId, x: event.clientX, width }
}
function resizeList(event: PointerEvent) {
  if (drag?.pointer !== event.pointerId) return
  dragWidth.value = boundedWidth(drag.width + event.clientX - drag.x)
}
function cancelResize() {
  drag = undefined
  dragWidth.value = null
}
function finishResize(event: PointerEvent) {
  if (drag?.pointer !== event.pointerId) return
  const width = sessions.value?.offsetWidth
  if (dragWidth.value !== null && width !== undefined && width !== drag.width) emit('update:listWidth', width)
  cancelResize()
}
function resizeByKey(event: KeyboardEvent) {
  if (!sessions.value || drag) return
  const width = sessions.value.offsetWidth
  const widths: Record<string, number | undefined> = {
    ArrowLeft: width - 12,
    ArrowRight: width + 12,
    Home: LIST_WIDTH.min,
    End: LIST_WIDTH.max,
  }
  const nextWidth = widths[event.key]
  if (nextWidth === undefined) return
  event.preventDefault()
  emit('update:listWidth', boundedWidth(nextWidth))
}
watch(() => props.mobile, cancelResize)
</script>

<template>
  <div
    v-on="railSwipe"
    class="workspace"
    :style="{
      '--list-width': (dragWidth ?? listWidth) + 'px',
      '--list-min-width': LIST_WIDTH.min + 'px',
      '--chat-page-margin': (100 - chatWidth) / 2 + '%',
    }"
    :class="{
      'mobile-layout': mobile,
      'mobile-chat': mobileChat,
      'rail-expanded': railExpanded,
      'resizing-list': dragWidth !== null,
    }"
  >
    <button
      v-if="drawerOpen"
      class="rail-scrim"
      type="button"
      aria-label="关闭导航侧栏"
      tabindex="-1"
      @click="emit('closeRail')"
    />
    <slot name="rail" />
    <aside
      :id="listId"
      ref="sessions"
      class="sessions"
      :inert="contentInactive || drawerOpen || (mobile && mobileChat)"
      aria-label="会话列表"
    >
      <slot name="sessions" />
      <div
        v-if="!mobile"
        class="list-resize-handle"
        role="separator"
        tabindex="0"
        aria-label="调整会话列表宽度"
        aria-orientation="vertical"
        :aria-controls="listId"
        :aria-valuemin="LIST_WIDTH.min"
        :aria-valuemax="LIST_WIDTH.max"
        :aria-valuenow="dragWidth ?? listWidth"
        @pointerdown.prevent="beginResize"
        @pointermove="resizeList"
        @pointerup="finishResize"
        @pointercancel="cancelResize"
        @lostpointercapture="cancelResize"
        @keydown="resizeByKey"
      />
    </aside>
    <main v-on="swipe" class="chat" :inert="contentInactive || drawerOpen" aria-label="会话聊天">
      <slot name="chat" />
    </main>
    <slot />
  </div>
</template>
