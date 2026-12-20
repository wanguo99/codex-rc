<script setup lang="ts">
import { computed } from 'vue'
import type { useServiceUpdates } from './workspace/serviceUpdates'

const props = defineProps<{ updates: ReturnType<typeof useServiceUpdates> }>()
const release = computed(() => {
  const status = props.updates.status.value
  if (!status?.latest || status.error || props.updates.error.value || props.updates.active.value) return
  if (!/^\d+\.\d+\.\d+(?:-rc(?:\.\d+)?)?$/.test(status.latest)) return
  return status.latest
})
</script>

<template>
  <div v-if="release" class="release-download">
    <a
      class="primary"
      :href="`https://github.com/wanguo99/codex-rc/releases/download/v${release}/codex-rc-linux-amd64.tar.gz`"
      download="codex-rc-linux-amd64.tar.gz"
      rel="noreferrer"
      referrerpolicy="no-referrer"
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4" />
      </svg>
      开始更新
    </a>
    <span class="muted small">下载 Linux x86_64 安装包到当前设备，需手动安装。</span>
  </div>
</template>
<style scoped>
.release-download {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}
.release-download a.primary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 9px 13px;
  min-height: 40px;
  color: var(--on-action);
  text-decoration: none;
  font-size: 14px;
}
svg {
  width: 17px;
  height: 17px;
}
span {
  flex: 1 1 140px;
}
</style>
