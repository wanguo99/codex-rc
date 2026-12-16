<script setup lang="ts">
import { ref } from 'vue'
import { version } from '../package.json'
import AppearancePanel from './AppearancePanel.vue'
import WorkspacePanel from './workspace/WorkspacePanel.vue'
import WorkspaceTabs from './workspace/WorkspaceTabs.vue'
import type { Appearance } from './appearance'

defineProps<{ appearance: Appearance; mobile: boolean }>()
defineSlots<{ notifications(props: { setBusy: (busy: boolean) => void }): unknown }>()
const emit = defineEmits<{ close: []; save: [Appearance]; busy: [boolean] }>()
const tabs = [
  { id: 'appearance', label: '界面设置' },
  { id: 'notifications', label: '通知设置' },
  { id: 'about', label: '关于' },
] as const
type Section = (typeof tabs)[number]['id']
const section = ref<Section>('appearance')
const notificationsVisited = ref(false)
const busy = ref(false)

function select(value: Section) {
  section.value = value
  if (value === 'notifications') notificationsVisited.value = true
}
function setBusy(value: boolean) {
  busy.value = value
  emit('busy', value)
}
</script>

<template>
  <WorkspacePanel
    title="系统设置"
    close-label="关闭设置"
    :mobile="mobile"
    :busy="busy"
    @close="emit('close')"
  >
    <template #tabs>
      <WorkspaceTabs
        label="设置分类"
        :tabs="tabs"
        :active="section"
        controls="workspace-settings"
        :disabled="busy"
        @select="select"
      />
    </template>
    <div id="workspace-settings" role="tabpanel" :aria-labelledby="'workspace-settings-tab-' + section">
      <AppearancePanel
        v-show="section === 'appearance'"
        :appearance="appearance"
        @save="emit('save', $event)"
      />
      <section v-if="section === 'about'" class="settings-card">
        <h3>Codex RC</h3>
        <p>当前版本 v{{ version }}</p>
        <p>通过 SSH 连接多台设备，在浏览器中管理 Codex 会话。</p>
        <a href="https://github.com/wanguo99/codex-rc" target="_blank" rel="noopener noreferrer"
          >GitHub 仓库 ↗</a
        >
      </section>
      <div v-if="notificationsVisited" v-show="section === 'notifications'" class="settings-card">
        <slot name="notifications" :set-busy="setBusy" />
      </div>
    </div>
  </WorkspacePanel>
</template>

<style scoped>
.settings-card {
  display: grid;
  gap: 12px;
  padding: 16px;
  overflow-wrap: anywhere;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface);
}
.settings-card a {
  color: var(--chat-link);
}
.settings-card :deep(.notification-settings) {
  display: grid;
  gap: 10px;
}
.settings-card :deep(.notification-settings label) {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  overflow-wrap: anywhere;
}
</style>
