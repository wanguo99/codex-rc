<script setup lang="ts">
import { computed, ref } from 'vue'
import type { useTranscriptReader } from './transcriptStore'
const props = defineProps<{ reader: ReturnType<typeof useTranscriptReader> }>()
const roundedProgress = computed(() => Math.round(props.reader.progress.value ?? 0))
const dragging = ref(false)
function seek(percent: number) {
  props.reader.seek(Math.min(100, Math.max(0, percent)))
}
function scrub(e: PointerEvent) {
  const track = e.currentTarget as HTMLElement
  if (e.type === 'pointerdown') {
    if (!e.isPrimary || e.button !== 0) return
    track.setPointerCapture(e.pointerId)
    dragging.value = true
  }
  if (!track.hasPointerCapture(e.pointerId)) return
  const rect = track.getBoundingClientRect()
  seek((100 * (e.clientY - rect.top - 7)) / Math.max(1, rect.height - 14))
}
function step(delta: number) {
  seek((props.reader.progress.value ?? 0) + delta)
}
</script>
<template>
  <div
    class="transcript-jumps"
    :class="{ idle: reader.jumpsIdle.value && !dragging && !reader.unseen.value, dragging }"
  >
    <button v-if="reader.progress.value" type="button" aria-label="跳到回复开头" @click="reader.seek(0)">
      <span aria-hidden="true">↑</span> 回复开头
    </button>
    <div
      v-if="reader.showTrack.value && reader.progress.value !== undefined"
      class="reply-track"
      role="slider"
      tabindex="0"
      aria-label="当前回复阅读进度"
      aria-orientation="vertical"
      :aria-valuenow="roundedProgress"
      :aria-valuetext="roundedProgress + '%'"
      :style="{ '--progress': reader.progress.value + '%' }"
      @keydown.up.left.stop.prevent="step(-1)"
      @keydown.down.right.stop.prevent="step(1)"
      @keydown.home.stop.prevent="reader.seek(0)"
      @keydown.end.stop.prevent="reader.seek(100)"
      @pointerdown.stop.prevent="scrub"
      @pointermove="scrub"
      @lostpointercapture="dragging = false"
    >
      <div>
        <output aria-hidden="true">{{ roundedProgress }}%</output>
      </div>
    </div>
    <button
      v-if="reader.showLatest.value"
      class="jump-latest"
      type="button"
      aria-label="跳到最新消息"
      aria-live="polite"
      @click="reader.jumpLatest"
    >
      <span aria-hidden="true">↓</span> {{ reader.unseen.value ? reader.unseen.value + ' 条新消息' : '最新' }}
    </button>
  </div>
</template>
<style>
.transcript-jumps {
  position: absolute;
  /* Keep room for both buttons when a collapsed dock or a short viewport
     reduces the space available for navigation. */
  --clearance: var(--transcript-dock-space, 0px);
  top: clamp(0px, 100% - 96px - var(--clearance), 48px);
  right: 14px;
  bottom: clamp(10px, 10px + var(--clearance), 100% - 46px);
  display: flex;
  flex-flow: column wrap-reverse;
  /* With wrap-reverse the cross axis starts at the right edge. */
  align-content: flex-start;
  column-gap: 6px;
  align-items: flex-start;
  z-index: 3;
  pointer-events: none;
}
/* Leave room for two 40px buttons and the 10px bottom inset. */
@container transcript (height < 90px) {
  .transcript-jumps {
    display: none;
  }
}
.transcript-jumps.idle:not(:focus-within) {
  opacity: 0;
  visibility: hidden;
}
@media (prefers-reduced-motion: no-preference) {
  .transcript-jumps.idle:not(:focus-within) {
    transition:
      opacity 160ms ease-out,
      visibility 0s 160ms;
  }
}
.transcript-jumps button {
  display: flex;
  align-items: center;
  gap: 5px;
  pointer-events: auto;
  border: 1px solid var(--dialog-border);
  background: color-mix(in srgb, var(--floating-bg) 65%, transparent);
  opacity: 0.68;
  color: var(--text);
  border-radius: 22px;
  padding: 0 11px;
  min-height: 40px;
  font-size: 13px;
  font-weight: 500;
}
.transcript-jumps .jump-latest {
  margin-top: auto;
}
.transcript-jumps button:is(:active, :focus-visible) {
  opacity: 1;
  background: var(--floating-bg);
}
@media (hover: hover) {
  .transcript-jumps button:hover {
    opacity: 1;
    background: var(--floating-bg);
  }
}
.transcript-jumps span {
  font-size: 18px;
  color: var(--chat-link);
}

.reply-track {
  position: absolute;
  inset: 48px -10px 48px auto;
  width: 36px;
  pointer-events: auto;
  touch-action: none;
  user-select: none;
  cursor: ns-resize;
}
/* Two button insets need 96px. When they would leave less than a
   40px drag target, put the track alongside both buttons instead. */
.transcript-jumps:has(.reply-track) {
  left: 0;
  container: jumps / size;
}
@container jumps (height < 136px) {
  .transcript-jumps button {
    /* Clear the track and its percentage once, even if the buttons wrap. */
    translate: calc(-32px - 4em) 0;
  }
  .reply-track {
    inset-block: 0;
  }
}
/* Below two button heights both actions share one row, including 99+ unread. */
@container jumps (height < 80px) {
  .transcript-jumps button {
    padding-inline: 5px;
    gap: 3px;
  }
}
.reply-track > div {
  position: absolute;
  inset: 7px auto 7px 50%;
  width: 3px;
  transform: translateX(-50%);
  background: var(--dialog-border);
  border-radius: 3px;
}
.reply-track > div::before {
  content: '';
  position: absolute;
  top: var(--progress);
  left: 50%;
  transform: translate(-50%, -50%);
  width: 13px;
  height: 13px;
  border: 2px solid var(--floating-bg);
  border-radius: 50%;
  background: var(--chat-link);
}
.reply-track output {
  display: none;
  pointer-events: none;
  position: absolute;
  right: 22px;
  top: var(--progress);
  transform: translateY(-50%);
  padding: 3px 8px;
  border-radius: 12px;
  background: var(--floating-bg);
  color: var(--text);
  font: 12px system-ui;
}
.dragging .reply-track output,
.reply-track:focus-visible output {
  display: block;
}
</style>
