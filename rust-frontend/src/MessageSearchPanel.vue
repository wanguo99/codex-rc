<script setup lang="ts">
import { onMounted, ref } from 'vue'
const query = defineModel<string>({ required: true })
defineProps<{ count: number; index: number }>()
const emit = defineEmits<{ step: [number]; close: []; history: [MouseEvent] }>()
const input = ref<HTMLInputElement | null>(null)
function focusInput() {
  input.value?.focus({ preventScroll: true })
}
onMounted(focusInput)
defineExpose({ focusInput })
</script>
<template>
  <section class="message-search" aria-label="会话内查找" @keydown.esc.stop.prevent="emit('close')">
    <div class="message-search-controls">
      <input
        ref="input"
        v-model="query"
        maxlength="300"
        placeholder="仅查找已加载记录"
        aria-label="查找已加载消息"
        @keydown.enter.prevent="emit('step', $event.shiftKey ? -1 : 1)"
      />
      <span class="small muted" role="status">{{
        !query.trim()
          ? '查找消息'
          : !count
            ? '无匹配'
            : index < 0
              ? '共 ' + count + ' 条'
              : index + 1 + ' / ' + count
      }}</span>
      <button class="outline" aria-label="上一个匹配" :disabled="!count" @click="emit('step', -1)">↑</button>
      <button class="outline" aria-label="下一个匹配" :disabled="!count" @click="emit('step', 1)">↓</button>
      <button class="outline" aria-label="关闭消息查找" @click="emit('close')">×</button>
    </div>
    <small class="muted">只匹配已加载文字；可手动加载更早消息。</small>
    <button class="outline small" :disabled="!query.trim()" @click="emit('history', $event)">
      搜索更早历史
    </button>
  </section>
</template>
