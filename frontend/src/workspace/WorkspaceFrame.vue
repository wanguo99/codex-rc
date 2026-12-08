<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  listWidth: number
  mobile: boolean
  mobileChat: boolean
  railOpen: boolean
  contentInactive?: boolean
}>()
const emit = defineEmits<{ closeRail: [] }>()
const drawerOpen = computed(() => props.mobile && props.railOpen)
const railExpanded = computed(() => !props.mobile && props.railOpen)
function clickChatBackground(event: MouseEvent) {
  if (
    railExpanded.value &&
    event.target instanceof HTMLElement &&
    event.target.matches('.chat, .chat-empty, .transcript, .transcript-content')
  )
    emit('closeRail')
}
</script>

<template>
  <div
    class="workspace"
    :style="{ '--list-width': listWidth + 'px' }"
    :class="{
      'mobile-chat': mobileChat,
      'rail-expanded': railExpanded,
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
    <aside class="sessions" :inert="contentInactive || drawerOpen" aria-label="会话列表">
      <slot name="sessions" />
    </aside>
    <main
      class="chat"
      :inert="contentInactive || drawerOpen"
      aria-label="会话聊天"
      @click="clickChatBackground"
    >
      <slot name="chat" />
    </main>
    <slot />
  </div>
</template>
