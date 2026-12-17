<script setup lang="ts">
import { backdropDismiss } from './backdropDismiss'
import { nextTick, ref, watch } from 'vue'
import type { FileAttachment } from './domain/fileAttachments'
const props = defineProps<{
  images: string[]
  files: FileAttachment[]
  disabled: boolean
  history?: boolean
}>()
const emit = defineEmits<{ remove: [number]; replace: [number]; removeFile: [number] }>()
const opened = ref<number | null>(null),
  scale = ref(1),
  closer = ref<HTMLButtonElement | null>(null)
let focus: HTMLElement | null = null
watch(
  () => props.images,
  () => {
    if (opened.value !== null) close()
  },
)
async function open(i: number, event: MouseEvent) {
  focus = event.currentTarget as HTMLElement
  opened.value = i
  scale.value = 1
  await nextTick()
  closer.value?.focus()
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

const backdropEvents = backdropDismiss(close)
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
  <Teleport to="body">
    <div v-if="opened !== null && images[opened]" class="modal-scrim" v-on="backdropEvents">
      <section
        class="dialog attachment-reader"
        role="dialog"
        aria-modal="true"
        :aria-label="history ? '会话图片预览' : '待发送图片预览'"
        @keydown.esc.stop.prevent="close"
      >
        <header class="dialog-header">
          <div>
            <h2>图片预览</h2>
            <p v-if="!history" class="muted small">仅当前草稿 · 未上传</p>
          </div>
          <button ref="closer" class="dialog-close icon-btn" aria-label="关闭图片预览" @click="close">
            ×
          </button>
        </header>
        <div class="dialog-body">
          <div class="attachment-controls">
            <button class="outline" :disabled="scale <= 1" @click="scale = Math.max(1, scale - 0.5)">
              缩小</button
            ><button class="outline" :disabled="scale >= 3" @click="scale = Math.min(3, scale + 0.5)">
              放大</button
            ><span>{{ Math.round(scale * 100) }}%</span>
          </div>
          <div class="attachment-reader-scroll" tabindex="0" role="region" aria-label="图片查看区">
            <img
              :src="images[opened]"
              :alt="history ? '会话图片大图' : '待发送图片大图'"
              :style="{ width: scale * 100 + '%' }"
            />
          </div>
        </div>
      </section>
    </div>
  </Teleport>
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
.attachment-reader-scroll {
  max-height: 60vh;
  overflow: auto;
  margin-top: 8px;
}
.attachment-reader-scroll img {
  display: block;
  height: auto;
  max-width: none;
}
</style>
