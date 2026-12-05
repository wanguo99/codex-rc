<script setup lang="ts">
import { ref } from 'vue'
import AppearancePanel from './AppearancePanel.vue'
import { useDialogFocus } from './dialogFocus'
import type { Appearance } from './appearance'

defineProps<{ appearance: Appearance }>()
defineSlots<{ notifications(props: { setBusy: (busy: boolean) => void }): unknown }>()
const emit = defineEmits<{ close: []; save: [Appearance] }>()
const { dialog, trap } = useDialogFocus()
const section = ref<'appearance' | 'notifications'>('appearance')
const notificationsVisited = ref(false)
const busy = ref(false)

function showNotifications() {
  section.value = 'notifications'
  notificationsVisited.value = true
}
function setBusy(value: boolean) {
  busy.value = value
}
function close() {
  if (!busy.value) emit('close')
}
</script>

<template>
  <div class="modal-scrim" @click.self="close">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-label="设置"
      @keydown="trap"
      @keydown.esc.stop="close"
    >
      <header class="dialog-header">
        <h2>设置</h2>
        <button class="dialog-close icon-btn" aria-label="关闭设置" :disabled="busy" @click="close">×</button>
      </header>
      <nav class="settings-nav" aria-label="设置分类">
        <button
          class="outline"
          :aria-pressed="section === 'appearance'"
          :disabled="busy"
          @click="section = 'appearance'"
        >
          界面设置
        </button>
        <button class="outline" :aria-pressed="section === 'notifications'" @click="showNotifications">
          通知设置
        </button>
      </nav>
      <div class="dialog-body">
        <AppearancePanel
          v-show="section === 'appearance'"
          :appearance="appearance"
          @save="emit('save', $event)"
        />
        <div v-if="notificationsVisited" v-show="section === 'notifications'">
          <slot name="notifications" :set-busy="setBusy" />
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.settings-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 12px 22px;
  border-bottom: 1px solid var(--border);
}
.settings-nav [aria-pressed='true'] {
  background: var(--accent-bg);
  border-color: var(--accent);
  color: var(--accent);
}
.dialog-body :deep(.notification-settings) {
  display: grid;
  gap: 10px;
}
.dialog-body :deep(.notification-settings label) {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  overflow-wrap: anywhere;
}
</style>
