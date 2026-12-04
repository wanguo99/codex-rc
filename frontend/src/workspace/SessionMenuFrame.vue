<script setup lang="ts">
import { useDialogFocus } from '../dialogFocus'

defineProps<{ title: string; busy?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const { dialog, trap } = useDialogFocus()
</script>

<template>
  <div class="modal-scrim session-menu-scrim" @click.self="!busy && emit('close')">
    <section
      ref="dialog"
      class="dialog session-menu-dialog"
      role="dialog"
      aria-modal="true"
      aria-label="会话管理"
      @keydown="trap"
      @keydown.esc.stop="!busy && emit('close')"
    >
      <header class="dialog-header">
        <div class="menu-heading">
          <h2>会话管理</h2>
          <p class="menu-session-title" :title="title">{{ title }}</p>
        </div>
        <button class="dialog-close icon-btn" title="关闭会话管理" :disabled="busy" @click="emit('close')">
          ×
        </button>
      </header>
      <div class="dialog-body session-menu-body"><slot /></div>
    </section>
  </div>
</template>
