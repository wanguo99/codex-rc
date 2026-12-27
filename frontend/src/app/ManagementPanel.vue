<script lang="ts">
export type ManagementTab = 'targets' | 'users'
</script>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import EnvironmentManager from './EnvironmentManager.vue'
import { ApiError, request } from '../api'
import type { components } from '../generated-api-v2'
import WorkspacePanel from '../shared/ui/WorkspacePanel.vue'
import WorkspaceTabs from '../shared/ui/WorkspaceTabs.vue'
import { AdministrationView, userTabs } from '../features/administration'
import { useManagement } from './useManagement'
import type { IdentityContext } from '../domain/scope'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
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
const targets = ref<Schema<'TargetView'>[]>([])

const { administration, enrollmentPort } = useManagement(props, () => emit('expired'))
const { userTab, selectUserTab, busy: locked } = administration
const error = ref('')
const loading = ref(false)
const detailTarget = ref<string | null>(null)
const enrolling = ref(false)
const panelBlocked = computed(() => enrolling.value || detailTarget.value !== null)
const lifetime = new AbortController()
let read: AbortController | undefined
const labels = { targets: '连接管理', users: '用户管理' }
function failure(value: unknown) {
  if (lifetime.signal.aborted) return
  if (value instanceof ApiError && value.status === 401) {
    emit('expired')
    return
  }
  error.value = value instanceof Error ? value.message : '连接暂不可用。'
}
async function refresh() {
  read?.abort()
  error.value = ''

  if (props.panel !== 'targets') {
    loading.value = false
    return
  }
  const controller = (read = new AbortController())
  const signal = AbortSignal.any([lifetime.signal, controller.signal, AbortSignal.timeout(15000)])
  const identity = props.identity
  const current = () => props.identityCurrent(identity, signal) && props.panel === 'targets'
  loading.value = true
  try {
    if (!current()) return
    const result = await request<Schema<'TargetList'>>('/api/v2/targets', undefined, 'GET', signal)
    if (current()) targets.value = result.items
  } catch (cause) {
    if (!controller.signal.aborted && current()) {
      if (cause instanceof ApiError && [403, 404].includes(cause.status)) targets.value = []
      failure(cause)
    }
  } finally {
    if (read === controller) loading.value = false
  }
}
function environmentChanged() {
  void refresh()
  emit('changed')
}
function environmentStatus(value: Schema<'ConnectionStatus'>) {
  targets.value = targets.value.map((target) =>
    target.id === value.targetId
      ? { ...target, connectionState: value.state, lastVerifiedAt: value.lastVerifiedAt }
      : target,
  )
  environmentChanged()
}
function environmentFailure(value: unknown) {
  if (value instanceof ApiError && value.status === 404) environmentChanged()
  else failure(value)
}
function close() {
  if (!locked.value) emit('close')
}
watch(
  () => locked.value || panelBlocked.value,
  (value) => emit('locked', value),
  { flush: 'sync' },
)
watch(
  () => [props.panel, props.admin],
  () => {
    targets.value = []
    detailTarget.value = null
    enrolling.value = false
    void refresh()
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  lifetime.abort()
})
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
        :enroll="enroll"
        v-if="panel === 'targets'"
        v-model:detail-target="detailTarget"
        v-model:enrolling="enrolling"
        :targets="targets"
        :loading="loading"
        :locked="locked"
        @refresh="refresh"
        @changed="environmentChanged"
        @status="environmentStatus"
        @fail="environmentFailure"
        @view="(target, create) => emit('view', target, create)"
      />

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
