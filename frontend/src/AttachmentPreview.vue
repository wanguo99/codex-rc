<script setup lang="ts">
import { defineAsyncComponent, nextTick, ref, watch } from 'vue'
import type { FileAttachment } from './domain/fileAttachments'
const ImageViewer = defineAsyncComponent(() => import('./ImageViewer.vue'))
const props = defineProps<{
  images: string[]
  files: FileAttachment[]
  disabled: boolean
  history?: boolean
}>()
const emit = defineEmits<{ remove: [number]; replace: [number]; removeFile: [number] }>()
const opened = ref<number | null>(null)

let focus: HTMLElement | null = null
watch(
  () => props.images,
  () => {
    if (opened.value !== null) close()
  },
)
function open(i: number, event: MouseEvent) {
  focus = event.currentTarget as HTMLElement
  opened.value = i
}
function close() {
  opened.value = null
  void nextTick(() => focus?.isConnected && focus.focus({ preventScroll: true }))
}
function imageType(img: string) {
  return img.slice(11, img.indexOf(';')).toUpperCase()
}
function size(img: string) {
  return Math.round(((img.length - img.indexOf(',') - 1) * 3) / 4 / 1024)
}
</script>
<template>
  <div v-if="images.length" class="attachment-preview">
    <div v-for="(img, i) in images" :key="i">
      <button
        type="button"
        class="attachment-thumb"
        :aria-label="(history ? '查看会话图片 ' : '预览图片 ') + (i + 1)"
        @click="open(i, $event)"
      >
        <img :src="img" :alt="history ? '会话图片' : '待发送图片'" />
      </button>
      <small v-if="!history" class="muted">{{ imageType(img) }} · {{ size(img) }} KB</small>
      <div v-if="!history" class="attachment-controls">
        <button class="outline" :disabled="disabled" @click="emit('replace', i)">替换</button
        ><button class="outline" :disabled="disabled" @click="emit('remove', i)">移除</button>
      </div>
    </div>
  </div>
  <ul v-if="files.length" class="attached-files" aria-label="待发送文件">
    <li v-for="(file, i) in files" :key="i" class="attached-file">
      <span :title="file.name">{{ file.name }}</span>
      <button
        type="button"
        class="outline"
        :disabled="disabled"
        :aria-label="'移除文件 ' + file.name"
        @click="emit('removeFile', i)"
      >
        移除
      </button>
    </li>
  </ul>
  <ImageViewer
    v-if="opened !== null && images[opened]"
    :src="images[opened]"
    :history="history"
    @close="close"
  />
</template>
<style scoped>
.bubble .attachment-preview {
  flex-wrap: wrap;
  max-height: none;
  padding: 0;
  white-space: normal;
}
.bubble .attachment-preview img {
  width: 140px;
  height: 110px;
}
.attachment-thumb {
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}
.attachment-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.attachment-controls button {
  font-size: 12px;
}
.attachment-preview,
.attached-files {
  max-height: 18dvh;
  overflow: auto;
}
.attached-files {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0 0 6px;
  padding: 0;
  list-style: none;
}
.attached-file {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  max-width: 100%;
  padding: 4px 6px 4px 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 12px;
}
.attached-file span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.attached-file button {
  flex-shrink: 0;
}
</style>
