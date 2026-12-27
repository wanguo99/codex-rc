<script lang="ts">
export type ManagementTab = 'targets' | 'users'
</script>

<script setup lang="ts">
import { defineAsyncComponent, watch } from 'vue'
import { EnvironmentManager, useConnectionDirectory } from '../features/connections'
import WorkspacePanel from '../shared/ui/WorkspacePanel.vue'
import WorkspaceTabs from '../shared/ui/WorkspaceTabs.vue'
import { AdministrationView, userTabs } from '../features/administration'
import { useManagement } from './useManagement'
import type { IdentityContext } from '../domain/scope'

const PlanToolSettings = defineAsyncComponent(() => import('../workspace/PlanToolSettings.vue'))
const props = defineProps<{
  enroll?: boolean
  panel: ManagementTab | null
  mobile: boolean
  identity: IdentityContext
  identityCurrent: (identity: IdentityContext, signal?: AbortSignal) => boolean
  identityWriteReady: (identity: IdentityContext, signal?: AbortSignal) => boolean
  name: string
  admin: boolean
  accountTickets: boolean
  accountRecovery: boolean
  canOffboard: boolean
  randomPassword: boolean
  verifySensitive: (identity: IdentityContext, signal: AbortSignal) => Promise<boolean>
}>()
const emit = defineEmits<{
  close: []
  expired: []
  changed: []
  view: [target: string, create?: boolean]
  locked: [value: boolean]
}>()
const labels = { targets: '连接管理', users: '用户管理' }
const { administration, enrollmentPort, connectionPort } = useManagement(props, () => emit('expired'))
const { userTab, selectUserTab, busy: locked } = administration
const { targets, detailTarget, enrolling, error, loading, panelBlocked, refresh, changed, publish, report } =
  useConnectionDirectory(connectionPort, props, (event) =>
    event === 'changed' ? emit('changed') : emit('expired'),
  )
function close() {
  if (!locked.value) emit('close')
}
watch(
  () => locked.value || panelBlocked.value,
  (value) => emit('locked', value),
  { flush: 'sync' },
)
</script>

<template>
  <WorkspacePanel
    v-if="panel && (panel !== 'users' || admin)"
    :title="labels[panel]"
    close-label="关闭管理面板"
    :mobile="mobile"
    :busy="locked"
    :blocked="panelBlocked"
    @close="close"
  >
    <template v-if="panel === 'users'" #tabs>
      <WorkspaceTabs
        label="用户管理"
        :tabs="userTabs"
        :active="userTab"
        controls="workspace-management"
        :disabled="locked"
        @select="selectUserTab"
      />
    </template>
    <div
      id="workspace-management"
      class="management-content"
      :role="panel === 'users' ? 'tabpanel' : undefined"
      :aria-labelledby="panel === 'users' ? 'workspace-management-tab-' + userTab : undefined"
    >
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="loading" class="muted" role="status">正在读取…</p>
      <EnvironmentManager
        :enrollment-port="enrollmentPort"
        :port="connectionPort"
        :enroll="enroll"
        v-if="panel === 'targets'"
        v-model:detail-target="detailTarget"
        v-model:enrolling="enrolling"
        :targets="targets"
        :loading="loading"
        :locked="locked"
        @refresh="refresh"
        @changed="changed"
        @status="publish"
        @fail="report"
        @view="(target, create) => emit('view', target, create)"
      >
        <template #tools="{ scope, label, disabled }">
          <PlanToolSettings :key="scope.epoch" :scope="scope" :label="label" :disabled="disabled" />
        </template>
      </EnvironmentManager>
      <AdministrationView v-else-if="admin" :model="administration" />
    </div>
  </WorkspacePanel>
</template>
<style scoped>
.management-content {
  display: grid;
  gap: 12px;
}
</style>
