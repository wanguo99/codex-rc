<script setup lang="ts">
import type { NotificationPort } from './ports/notifications'
import ReleaseInstall from './ReleaseInstall.vue'
import { version } from '../package.json'
import AppearancePanel from './AppearancePanel.vue'
import WorkspacePanel from './shared/ui/WorkspacePanel.vue'
import type { Appearance } from './appearance'

import type { useServiceUpdates } from './workspace/serviceUpdates'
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
    <section class="settings-card">
      <h3>Codex RC</h3>
      <p>当前版本 v{{ version }}</p>
      <template v-if="updates">
        <p v-if="updates.status.value">
          {{ updates.status.value.channel === 'stable' ? '稳定版' : '含预发布版' }} ·
          {{ updates.status.value.currentCommit?.slice(0, 8) }} <br />{{
            updates.status.value.checkedAt
              ? '上次检查 ' + new Date(updates.status.value.checkedAt * 1000).toLocaleString()
              : '尚未检查'
          }}
        </p>
        <p v-if="updates.checkMessage.value" role="status">{{ updates.checkMessage.value }}</p>
        <p v-else-if="updates.status.value?.latest && !updates.error.value && !updates.status.value.error">
          <span v-if="updates.status.value.source === 'local'"
            >本地构建 v{{ updates.status.value.latest }} ·
            {{ updates.status.value.localCommit?.slice(0, 8) }}</span
          >
          <a
            v-else
            :href="'https://github.com/wanguo99/codex-rc/releases/tag/v' + updates.status.value.latest"
            target="_blank"
            rel="noopener noreferrer"
            >发现 v{{ updates.status.value.latest }} · 更新说明 ↗</a
          >
        </p>
        <p v-else-if="updates.status.value?.checkedAt && !updates.status.value.error && !updates.error.value">
          已是最新版本
        </p>
        <p
          v-if="
            updates.error.value ||
            (!updates.checkMessage.value && !updates.outcome.value && updates.status.value?.error)
          "
          role="status"
        >
          {{ updates.error.value || updates.status.value?.error }}
        </p>
        <ReleaseInstall :updates="updates" />
        <button class="outline" :disabled="updates.active.value" @click="updates.refresh('check')">
          检查更新
        </button>
      </template>
      <a href="https://github.com/wanguo99/codex-rc" target="_blank" rel="noopener noreferrer"
        >GitHub 仓库 ↗</a
      >
    </section>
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
.settings-card {
  display: grid;
  gap: 12px;
  overflow-wrap: anywhere;
}
.settings-card a {
  color: var(--chat-link);
}
</style>
