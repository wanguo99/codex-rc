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
  width: max-content;
  max-width: calc(100% - 24px);
  padding: 7px 14px;
  border: 1px solid var(--border);
  border-radius: 18px;
  color: var(--text);
  background: var(--panel);
  box-shadow: 0 2px 12px rgb(0 0 0 / 16%);
  font-size: 13px;
  line-height: 1.4;
  text-align: center;
}
.service-notice::before {
  content: '';
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-right: 8px;
  border-radius: 50%;
  background: var(--accent);
  vertical-align: 0.1em;
}
.service-notice[data-state='network']::before {
  background: var(--warning);
}
.service-notice[data-state='restored']::before {
  background: var(--success);
}
</style>
