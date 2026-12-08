<script setup lang="ts">
defineProps<{
  listWidth: number
  mobileChat: boolean
  railOpen: boolean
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
    }"
  >
    <button
      v-if="railOpen"
      class="rail-scrim"
      type="button"
      aria-label="关闭导航侧栏"
      tabindex="-1"
      @click="emit('closeRail')"
    />
    <slot name="rail" />
    <aside class="sessions" :inert="contentInactive || railOpen" aria-label="会话列表">
      <slot name="sessions" />
    </aside>
    <main
      class="chat"
      :inert="contentInactive || railOpen"
      aria-label="会话聊天"
      @click.self="emit('chatBackground')"
    >
      <slot name="chat" />
    </main>
    <slot />
  </div>
</template>
