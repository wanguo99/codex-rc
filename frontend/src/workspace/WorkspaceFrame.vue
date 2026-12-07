<script setup lang="ts">
defineProps<{
  listWidth: number
  railExpanded: boolean
  mobile: boolean
  mobileChat: boolean
  mobileRailOpen: boolean
  contentInactive?: boolean
}>()
const emit = defineEmits<{ closeRail: []; chatBackground: [] }>()
</script>

<template>
  <div
    class="workspace"
    :style="{ '--list-width': listWidth + 'px' }"
    :class="{
      'mobile-chat': mobileChat,
      'rail-expanded': !mobile && railExpanded,
      'rail-open-mobile': mobile && mobileRailOpen,
    }"
  >
    <button
      v-if="mobile && mobileRailOpen"
      class="rail-scrim"
      type="button"
      aria-label="关闭导航侧栏"
      tabindex="-1"
      @click="emit('closeRail')"
    />
    <slot name="rail" />
    <aside class="sessions" :inert="contentInactive || (mobile && mobileRailOpen)" aria-label="会话列表">
      <slot name="sessions" />
    </aside>
    <main
      class="chat"
      :inert="contentInactive || (mobile && mobileRailOpen)"
      aria-label="会话聊天"
      @click.self="emit('chatBackground')"
    >
      <slot name="chat" />
    </main>
    <slot />
  </div>
</template>
