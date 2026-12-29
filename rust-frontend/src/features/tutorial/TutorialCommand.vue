<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue'
import { copyText } from '../../clipboard'

const props = defineProps<{ label: string; command: string }>()
const status = ref('')
let timer = 0
let active = true
async function copy() {
  const copied = await copyText(props.command)
  if (!active) return
  status.value = copied ? '已复制' : '复制失败，请手动选择文字'
  clearTimeout(timer)
  timer = window.setTimeout(() => (status.value = ''), 2500)
}
onBeforeUnmount(() => {
  active = false
  clearTimeout(timer)
})
</script>

<template>
  <div class="tutorial-command">
    <div class="tutorial-command-heading">
      <span>{{ label }}</span>
      <button type="button" class="outline" :aria-label="'复制' + label + '命令'" @click="copy">
        {{ status === '已复制' ? status : '复制' }}
      </button>
    </div>
    <pre><code>{{ command }}</code></pre>
    <span v-if="status && status !== '已复制'" class="small muted" role="status">{{ status }}</span>
  </div>
</template>

<style scoped>
.tutorial-command {
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  overflow: hidden;
}
.tutorial-command-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 10px;
  gap: 8px;
  color: var(--muted);
  font-size: 12px;
  border-bottom: 1px solid var(--border);
}
.tutorial-command-heading button {
  padding: 4px 9px;
  flex: none;
}
pre {
  margin: 0;
  padding: 10px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 13px;
  line-height: 1.6;
  user-select: text;
}
.tutorial-command > span {
  display: block;
  padding: 0 10px 8px;
}
</style>
