<script setup lang="ts">
import { computed } from 'vue'
import { copyText, renderMarkdown } from './markdown'
const props = defineProps<{ text: string }>()
const html = computed(() => renderMarkdown(props.text))
async function handleClick(event: MouseEvent) {
  const target =
    event.target instanceof Element ? event.target.closest<HTMLButtonElement>('button[data-copy-code]') : null
  if (!target) return
  const code = target.closest('.code-block')?.querySelector('code')?.textContent ?? ''
  const copied = await copyText(code)
  target.textContent = copied ? '已复制' : '请手动选择复制'
  window.setTimeout(() => {
    if (target.isConnected) target.textContent = '复制'
  }, 1600)
}
</script>
<template><div class="markdown-body" v-html="html" @click="handleClick"></div></template>
