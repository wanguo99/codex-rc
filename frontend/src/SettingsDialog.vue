<script setup lang="ts">
import { ref } from 'vue'
import { version } from '../package.json'
import AppearancePanel from './AppearancePanel.vue'
import WorkspacePanel from './workspace/WorkspacePanel.vue'
import WorkspaceTabs from './workspace/WorkspaceTabs.vue'
import type { Appearance } from './appearance'

import type { useServiceUpdates } from './workspace/serviceUpdates'
const props = defineProps<{
  appearance: Appearance
  mobile: boolean
  updates?: ReturnType<typeof useServiceUpdates>
}>()
const phases = {
  idle: '',
  queued: '等待更新服务',
  checking: '正在检查',
  downloading: '正在下载',
  verifying: '正在验证签名',
  switching: '正在切换服务，请等待自动重连',
  completed: '操作完成',
  failed: '操作失败',
  rolledBack: '已回退到原版本',
  interrupted: '操作中断',
}
const confirming = ref('')
function install() {
  confirming.value = ''
  void props.updates?.refresh('install')
}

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
        <template v-if="updates">
          <p v-if="updates.status.value">
            {{ updates.status.value.channel === 'stable' ? '稳定版' : '含预发布版' }} ·
            {{ updates.status.value.currentCommit?.slice(0, 8) }} <br />{{
              updates.status.value.checkedAt
                ? '上次检查 ' + new Date(updates.status.value.checkedAt * 1000).toLocaleString()
                : '尚未检查'
            }}
          </p>
          <p v-if="updates.status.value?.latest">
            <a
              :href="'https://github.com/wanguo99/codex-rc/releases/tag/v' + updates.status.value.latest"
              target="_blank"
              rel="noopener noreferrer"
              >发现 v{{ updates.status.value.latest }} · 更新说明 ↗</a
            >
            <span v-if="!updates.status.value.installable"> 暂无匹配当前构建的签名更新包</span>
          </p>
          <p v-else-if="updates.status.value?.checkedAt && !updates.status.value.error">已是最新版本</p>
          <p role="status">
            {{
              updates.error.value ||
              updates.status.value?.error ||
              (updates.status.value && phases[updates.status.value.state])
            }}
          </p>
          <template
            v-if="
              confirming && confirming === updates.status.value?.latest && updates.status.value.installable
            "
          >
            <p>
              升级到 v{{ confirming }} 前将备份数据，网页会短暂断开。请先保存草稿。原生 Codex 任务继续运行。
            </p>
            <button class="outline" @click="confirming = ''">取消</button>
            <button class="primary" :disabled="updates.active.value" @click="install">确认升级</button>
          </template>
          <template v-else>
            <button class="outline" :disabled="updates.active.value" @click="updates.refresh('check')">
              检查更新
            </button>
            <button
              v-if="updates.status.value?.installable && updates.status.value.latest"
              class="primary"
              :disabled="updates.active.value"
              @click="confirming = updates.status.value.latest"
            >
              立即更新
            </button>
          </template>
        </template>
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
