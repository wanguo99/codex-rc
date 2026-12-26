<script setup lang="ts">
import { ref } from 'vue'

const trigger = ref<HTMLButtonElement>()
const dialog = ref<HTMLDialogElement>()
const open = ref(false)

function show() {
  trigger.value?.focus({ preventScroll: true })
  open.value = true
  dialog.value?.showModal()
}
</script>

<template>
  <button ref="trigger" type="button" class="copy-tool" aria-haspopup="dialog" @click="show">
    查看输出详情
  </button>
  <dialog ref="dialog" class="output-review" aria-label="输出详情" @keydown.esc.stop @close="open = false">
    <button type="button" class="outline" autofocus @click="dialog?.close()">关闭详情</button>
    <slot v-if="open" />
  </dialog>
  <slot />
</template>

<style>
.tool-content {
  /* Keep long output from sizing the row. The top-layer dialog uses the
     viewport and needs no query container around changing text. */
  contain: inline-size;
}
.output-review {
  box-sizing: border-box;
  margin: 0 0 0 auto;
  width: 100%;
  height: 100dvh;
  max-width: none;
  max-height: none;
  color: var(--text);
  background: var(--panel);
  border: 0;
  padding: max(12px, env(safe-area-inset-top)) 12px max(12px, env(safe-area-inset-bottom));
  overscroll-behavior: contain;
}
.output-review::backdrop {
  background: #06132466;
}
.output-review button {
  position: sticky;
  top: 0;
  margin-bottom: 8px;
}
.tool-item .output-review pre {
  max-height: none;
}
@media (min-width: 720px) {
  .output-review {
    width: min(58vw, 820px);
  }
}
</style>
