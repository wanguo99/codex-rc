<script setup lang="ts">
import type { NotificationPort } from '../../ports/notifications'
import VersionInfo from './VersionInfo.vue'
import AppearancePanel from './AppearancePanel.vue'
import WorkspacePanel from '../../shared/ui/WorkspacePanel.vue'
import type { Appearance } from '../../appearance'

import type { useServiceUpdates } from './useServiceUpdates'
defineProps<{
  notifications: NotificationPort
  panel: 'settings' | 'version'
  appearance: Appearance
  loading: boolean
  save: (value: Appearance) => Promise<boolean>
  exceptionTitle: (scope: { target: string; threadId: string }) => string
  saving: boolean
  syncError: string
  mobile: boolean
  updates?: ReturnType<typeof useServiceUpdates>
}>()
const emit = defineEmits<{ close: [] }>()
</script>

<template>
  <WorkspacePanel
    v-if="panel === 'settings'"
    class="settings-panel"
    title="系统设置"
    close-label="关闭设置"
    :mobile="mobile"
    @close="emit('close')"
  >
    <p v-if="syncError" role="alert">{{ syncError }}</p>
    <p v-if="loading" role="status">正在读取设置…</p>
    <AppearancePanel
      :notifications="notifications"
      v-else
      :saving="saving"
      :updates="updates"
      :appearance="appearance"
      :save="save"
      :exception-title="exceptionTitle"
    />
  </WorkspacePanel>
  <WorkspacePanel
    v-else
    class="version-panel"
    title="版本信息"
    close-label="关闭版本信息"
    :mobile="mobile"
    @close="emit('close')"
  >
    <VersionInfo :updates="updates" />
  </WorkspacePanel>
</template>

<style scoped>
.settings-panel:not(.mobile-panel) {
  padding: clamp(14px, 2.5vw, 32px);
}
.settings-panel :deep(.workspace-panel) {
  width: min(100%, 860px);
  height: min(100%, 560px);
}
.settings-panel :deep(.workspace-panel-body) {
  padding-block: 8px 10px;
  padding-inline-start: 12px;
  overflow: hidden;
  scrollbar-gutter: auto;
}
.settings-panel :deep(.workspace-panel-header) {
  background: var(--panel);
  padding-block: 7px;
}
.settings-panel :deep(.workspace-panel-header h2) {
  font-size: 16px;
}
.settings-panel :deep(.dialog-close) {
  font-size: 20px;
}
.version-panel :deep(.workspace-panel) {
  width: min(100%, 440px);
  height: auto;
}
</style>
