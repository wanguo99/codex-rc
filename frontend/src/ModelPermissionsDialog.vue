<script setup lang="ts">
import { backdropDismiss } from './backdropDismiss'
import { useDialogFocus } from './dialogFocus'
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { request } from './api'
import type { ModelOption, ModelCatalog, PermissionCatalog, SettingsCommand } from './domain/usage'
import type { ThreadSummary } from './domain/session'
const props = defineProps<{
  base?: string
  returnTo?: HTMLElement | null
  thread: Pick<ThreadSummary, 'id' | 'needsAttention'> &
    Partial<
      Pick<
        ThreadSummary,
        'model' | 'reasoningEffort' | 'serviceTier' | 'permissionProfile' | 'pendingUncertain'
      >
    >
  canChange: boolean
  muted?: boolean
  mutate?: (path: string, fields: Record<string, unknown>, method?: string) => Promise<void>
  readModels?: (signal: AbortSignal) => Promise<ModelCatalog>
  readProfiles?: (signal: AbortSignal) => Promise<PermissionCatalog>
  applySettings?: (command: SettingsCommand) => Promise<void>
}>()
const { trap } = useDialogFocus('dialog', () => props.returnTo)
const emit = defineEmits<{ close: [] }>()
const model = ref(props.thread.model ?? ''),
  effort = ref(props.thread.reasoningEffort?.trim() ?? ''),
  tier = ref(props.thread.serviceTier ?? '')
const initialTier = tier.value
const options = ref<ModelOption[]>([]),
  profiles = ref<PermissionCatalog['items']>([])
const currentProfile = ref<string | null>(null),
  selectedProfile = ref('')
const loading = ref(true),
  saving = ref(false),
  error = ref(''),
  profileError = ref('')
const scope = new AbortController()
const activeModel = computed(() => options.value.find((m) => m.model === model.value))
const efforts = computed(() => activeModel.value?.supportedReasoningEfforts ?? [])
const supportedEffort = computed(() => efforts.value.some((e) => e.reasoningEffort === effort.value))
const fastTier = computed(() =>
  activeModel.value?.serviceTiers?.find(
    (t) => ['fast', 'priority'].includes(t.id.toLowerCase()) || t.name?.toLowerCase() === 'fast',
  ),
)
const fast = computed(
  () => ['fast', 'priority'].includes(tier.value.toLowerCase()) || fastTier.value?.id === tier.value,
)
const enabled = computed(
  () =>
    props.canChange &&
    !loading.value &&
    !saving.value &&
    !props.thread.needsAttention &&
    !props.thread.pendingUncertain,
)
const canProfile = computed(
  () =>
    enabled.value &&
    selectedProfile.value !== currentProfile.value &&
    profiles.value.some((p) => p.id === selectedProfile.value && p.allowed),
)
function chooseModel() {
  effort.value = activeModel.value?.defaultReasoningEffort ?? ''
  if (!supportedEffort.value) effort.value = ''
  if (fast.value) tier.value = fastTier.value?.id ?? ''
}
async function load() {
  loading.value = true
  error.value = ''
  profileError.value = ''
  const [models, catalog] = await Promise.allSettled([
    props.readModels
      ? props.readModels(scope.signal)
      : request<ModelCatalog>(props.base + '/models', undefined, 'GET', scope.signal),
    props.readProfiles
      ? props.readProfiles(scope.signal)
      : request<PermissionCatalog>(props.base + '/permission-profiles', undefined, 'GET', scope.signal),
  ])
  if (scope.signal.aborted) return
  if (models.status === 'fulfilled') options.value = models.value.items.filter((item) => item.model?.trim())
  else error.value = models.reason instanceof Error ? models.reason.message : '模型目录不可用。'
  if (catalog.status === 'fulfilled') {
    profiles.value = catalog.value.items
    currentProfile.value = catalog.value.current
    selectedProfile.value = catalog.value.current ?? ''
  } else profileError.value = catalog.reason instanceof Error ? catalog.reason.message : '权限模式不可用。'
  loading.value = false
}
async function save(kind: 'model' | 'profile') {
  if (!enabled.value || (kind === 'profile' ? !canProfile.value : !activeModel.value)) return
  saving.value = true
  error.value = ''
  // Omission preserves the existing tier. Only a change to empty explicitly clears it.
  const changeTier = tier.value !== initialTier && (!tier.value || tier.value === fastTier.value?.id)
  const command: SettingsCommand =
    kind === 'profile'
      ? { kind: 'permissions', permissions: selectedProfile.value }
      : {
          kind: 'settings',
          model: model.value,
          ...(effort.value && supportedEffort.value ? { effort: effort.value } : {}),
          ...(changeTier ? { serviceTier: tier.value || null } : {}),
        }
  try {
    if (props.applySettings) await props.applySettings(command)
    else if (props.mutate && props.base) {
      const { kind: _, ...fields } = command
      await props.mutate(props.base + '/settings', fields, 'PATCH')
    } else throw new Error('设置接口不可用。')
    emit('close')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '设置未确认。'
  } finally {
    saving.value = false
  }
}
onMounted(() => void load())
onBeforeUnmount(() => scope.abort())

const backdropEvents = backdropDismiss(() => !saving.value && emit('close'))
</script>
<template>
  <div class="modal-scrim" v-on="backdropEvents">
    <section
      class="dialog model-permissions-dialog"
      ref="dialog"
      @keydown="trap"
      role="dialog"
      aria-modal="true"
      aria-label="模型与权限设置"
      @keydown.esc.stop.prevent="!saving && emit('close')"
    >
      <header class="dialog-header">
        <h2>模型与权限设置</h2>
        <button
          class="dialog-close icon-btn"
          :disabled="saving"
          aria-label="关闭模型与权限设置"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body">
        <p class="small muted">设置仅作用于当前连接和会话的后续轮次。</p>
        <p v-if="loading" class="muted small">读取原生配置…</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <label
          >模型<select v-model="model" :disabled="loading || saving || !options.length" @change="chooseModel">
            <option value="">请选择模型</option>
            <option v-if="model && !activeModel" :value="model" disabled>
              {{ model }}{{ loading ? '' : '（目录未提供）' }}
            </option>
            <option v-for="m in options" :key="m.model" :value="m.model">
              {{ m.displayName?.trim() || m.model }}
            </option>
          </select></label
        >
        <label
          >推理强度<select v-model="effort" :disabled="loading || saving || !efforts.length">
            <option v-if="!supportedEffort" :value="effort" disabled>
              {{ effort && !loading ? effort + '（当前值，目录未提供）' : effort || '默认' }}
            </option>
            <option v-for="e in efforts" :key="e.reasoningEffort" :value="e.reasoningEffort">
              {{ e.reasoningEffort }}
            </option>
          </select></label
        >
        <button
          class="outline"
          role="switch"
          aria-label="Fast"
          :aria-checked="!!fast"
          :disabled="!enabled || (!fastTier && !fast)"
          @click="tier = fast ? '' : (fastTier?.id ?? '')"
        >
          Fast {{ fast ? '开启' : '关闭' }}
        </button>
        <button class="primary" :disabled="!enabled || !activeModel" @click="save('model')">应用模型</button>
        <hr />
        <p class="small">当前权限模式：{{ currentProfile ?? thread.permissionProfile ?? '未知' }}</p>
        <p v-if="profileError" class="error small">{{ profileError }}</p>
        <label
          >后续轮次权限模式<select
            v-model="selectedProfile"
            :disabled="loading || saving || !profiles.length"
          >
            <option value="">请选择权限模式</option>
            <option v-for="p in profiles" :key="p.id" :value="p.id" :disabled="!p.allowed">
              {{ p.id }}{{ p.allowed ? '' : '（策略限制）' }}
            </option>
          </select></label
        >
        <p v-if="profiles.find((p) => p.id === selectedProfile)?.description" class="small muted">
          {{ profiles.find((p) => p.id === selectedProfile)?.description }}
        </p>
        <p v-if="!muted && (thread.needsAttention || thread.pendingUncertain)" class="small muted">
          请先处理实际待交互请求，无法通过更改权限跳过审批。
        </p>
        <button class="primary" :disabled="!canProfile" @click="save('profile')">应用权限模式</button>
      </div>
      <footer class="dialog-footer">
        <button class="outline" :disabled="saving" @click="emit('close')">关闭</button>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.model-permissions-dialog {
  width: min(100%, 30rem);
}
.model-permissions-dialog .dialog-body {
  display: grid;
  gap: 9px;
}
.model-permissions-dialog hr {
  margin: 8px 0;
  border: 0;
  border-top: 1px solid var(--border);
}
.model-permissions-dialog label {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.model-permissions-dialog select {
  font-size: 16px;
  width: 100%;
  max-width: 100%;
}
</style>
