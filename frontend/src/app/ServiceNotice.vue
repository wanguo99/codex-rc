<script setup lang="ts">
import { ref, watch } from 'vue'
import type { ConnectionIssue } from '../adapters/ports'

const props = defineProps<{ issue: ConnectionIssue | null }>()
const messages = {
  update: ['服务更新中，', '正在自动重连…'],
  restart: ['服务重启中，', '正在自动重连…'],
  network: ['正在恢复连接…'],
  restored: ['服务已恢复，', '已自动重连'],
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
    <div>
      <span v-for="part in messages[notice]" :key="part">{{ part }}</span>
    </div>
  </div>
</template>

<style>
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
  gap: 7px;
  width: max-content;
  max-width: calc(100% - 24px);
  min-height: 38px;
  padding: 7px 12px;
  border: 1px solid var(--dialog-border);
  border-radius: var(--radius);
  color: var(--text);
  background: var(--floating-bg);
  box-shadow: 0 3px 12px color-mix(in srgb, var(--backdrop) 22%, transparent);
  font-size: 13px;
  line-height: 1.4;
  font-weight: 500;
  text-align: center;
}
.service-notice span {
  display: inline-block;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.service-notice::before {
  content: '';
  flex: none;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 2px solid var(--border);
  border-top-color: var(--accent);
}
.service-notice[data-state='restored']::before {
  width: 7px;
  height: 12px;
  margin: -3px 4px 0 3px;
  border-radius: 0;
  border-color: var(--success);
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}
@media (prefers-reduced-motion: no-preference) {
  .service-notice:not([data-state='restored'])::before {
    animation: scan-spin 1s linear infinite;
  }
}
.list-notice .service-notice {
  position: static;
  transform: none;
  max-width: 100%;
  min-height: 30px;
  gap: 5px;
  padding: 3px 7px;
  font-size: 12px;
  line-height: 1.25;
  color: var(--accent);
  background: var(--surface-soft);
  border-color: var(--border);
  box-shadow: none;
}
</style>
