<script setup lang="ts">
import ReleaseInstall from './ReleaseInstall.vue'
import { version } from '../../../package.json'
import type { useServiceUpdates } from './useServiceUpdates'

defineProps<{ updates?: ReturnType<typeof useServiceUpdates> }>()
</script>
<template>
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
    <a href="https://github.com/wanguo99/codex-rc" target="_blank" rel="noopener noreferrer">GitHub 仓库 ↗</a>
  </section>
</template>
<style scoped>
.settings-card {
  display: grid;
  gap: 12px;
  overflow-wrap: anywhere;
}
.settings-card a {
  color: var(--chat-link);
}
</style>
