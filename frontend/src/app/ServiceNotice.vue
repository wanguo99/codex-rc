<script setup lang="ts">
import { ref, watch } from 'vue'
import type { ConnectionIssue } from '../adapters/ports'

const props = defineProps<{ issue: ConnectionIssue | null }>()
const messages = {
  update: '服务更新中，正在自动重连…',
  restart: '服务重启中，正在自动重连…',
  network: '连接异常，正在自动重连…',
  restored: '服务已恢复，已自动重连',
}
const notice = ref<keyof typeof messages | null>(null)

watch(
  () => props.issue,
  (issue, _, onCleanup) => {
    const planned = notice.value === 'update' || notice.value === 'restart'
    let timer: number
    if (issue === 'update' || issue === 'restart' || (issue === 'network' && planned)) {
      // HTTP reads can still be recovering when the authenticated stream returns.
      if (issue !== 'network') notice.value = issue
      timer = window.setTimeout(() => (notice.value = 'network'), 45000)
    } else if (issue === 'network') {
      // A short wake-up probe or Wi-Fi handoff usually needs no alert.
      notice.value = null
      timer = window.setTimeout(() => (notice.value = 'network'), 700)
    } else {
      notice.value = planned ? 'restored' : null
      if (!planned) return
      timer = window.setTimeout(() => (notice.value = null), 2400)
    }
    onCleanup(() => clearTimeout(timer))
  },
  { immediate: true },
)
</script>

<template>
  <div
    v-if="notice"
    class="service-notice"
    :data-state="notice"
    role="status"
    aria-live="polite"
    aria-atomic="true"
  >
    {{ messages[notice] }}
  </div>
</template>

<style scoped>
.service-notice {
  /* The workspace already follows the mobile keyboard. Its last column is
     the chat on desktop and the single visible pane on mobile. */
  position: absolute;
  grid-column: -2 / -1;
  z-index: 90;
  top: calc(env(safe-area-inset-top, 0px) + min(76px, 30%));
  left: 50%;
  transform: translateX(-50%);
  pointer-events: none;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 420px;
  max-width: calc(100% - 24px);
  min-height: 56px;
  padding: 10px;
  border: 1px solid #d48018;
  border-radius: 12px;
  color: #532900;
  background: #ffebc2;
  box-shadow: 0 5px 18px rgb(0 0 0 / 22%);
  font-size: 16px;
  font-weight: 650;
}
.service-notice::before {
  content: '↻';
  font: 24px/1 sans-serif;
}
.service-notice[data-state='restored'] {
  color: #0e482f;
  background: #d9f7e8;
  border-color: #4d9975;
}
.service-notice[data-state='restored']::before {
  content: '✓';
}
.service-notice[data-state='network'] {
  width: max-content;
  min-height: 0;
  color: var(--text);
  background: var(--panel);
  border-color: var(--border);
  font-size: 13px;
}
</style>
