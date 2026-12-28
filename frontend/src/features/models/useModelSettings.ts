import { computed, inject, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  fastOption,
  modelOptions,
  modelSettings,
  permissionOptions,
  supportsEffort,
} from '../../domain/modelSettings'
import type { ModelOption, ModelCatalog, PermissionCatalog, SettingsCommand } from '../../domain/usage'
import type { ThreadSummary } from '../../domain/session'
import { standaloneCatalogKey, type StandaloneCatalogPort } from '../../ports/models'

export interface ModelSettings {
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
}

export function useModelSettings(props: Readonly<ModelSettings>, close: () => void) {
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
  const retired = ref(false)
  const catalogs = inject<StandaloneCatalogPort | null>(standaloneCatalogKey, null)
  const device = props.base && catalogs ? catalogs.deviceLifetime() : null

  // The workspace remounts by target, epoch and thread. Direct users of the
  // component may replace props in place, so retire the old form on a new scope.
  function retire() {
    scope.abort()
    retired.value = true
    saving.value = false
    model.value = effort.value = tier.value = ''
    profileError.value = ''
    loading.value = false
    options.value = []
    profiles.value = []
    selectedProfile.value = ''
    currentProfile.value = null
    error.value = '会话已变化，请重新打开设置。'
  }
  watch([() => props.base, () => props.thread.id], retire, { flush: 'sync' })
  device?.addEventListener('abort', retire, { once: true })
  const activeModel = computed(() => options.value.find((m) => m.model === model.value))
  const efforts = computed(() => activeModel.value?.supportedReasoningEfforts ?? [])
  const supportedEffort = computed(() => supportsEffort(activeModel.value, effort.value))
  const fastTier = computed(() => fastOption(activeModel.value))
  const fast = computed(
    () => ['fast', 'priority'].includes(tier.value.toLowerCase()) || fastTier.value?.id === tier.value,
  )
  const enabled = computed(
    () =>
      props.canChange &&
      !retired.value &&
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

  // Capture synchronous throws as rejections too. A failed catalog must not
  // prevent the other read or leave the dialog permanently loading.
  async function read<T>(
    current: ((signal: AbortSignal) => Promise<T>) | undefined,
    standalone: ((base: string, signal: AbortSignal) => Promise<T>) | undefined,
  ) {
    if (current) return current(scope.signal)
    if (standalone && props.base) return standalone(props.base, scope.signal)
    throw new Error('设置接口不可用。')
  }
  async function load() {
    const [models, catalog] = await Promise.allSettled([
      read(props.readModels, catalogs?.readModels).then(modelOptions),
      read(props.readProfiles, catalogs?.readProfiles).then(permissionOptions),
    ])
    if (scope.signal.aborted) return
    if (models.status === 'fulfilled') options.value = models.value
    else error.value = models.reason instanceof Error ? models.reason.message : '模型目录不可用。'
    if (catalog.status === 'fulfilled') {
      profiles.value = catalog.value.items
      currentProfile.value = catalog.value.current
      selectedProfile.value = catalog.value.current ?? ''
    } else profileError.value = catalog.reason instanceof Error ? catalog.reason.message : '权限模式不可用。'
    loading.value = false
  }
  async function save(kind: 'model' | 'profile') {
    if (!enabled.value) return
    let command: SettingsCommand
    if (kind === 'profile') {
      if (!canProfile.value) return
      command = { kind: 'permissions', permissions: selectedProfile.value }
    } else {
      if (!activeModel.value) return
      command = modelSettings(activeModel.value, effort.value, tier.value, initialTier)
    }
    saving.value = true
    error.value = ''
    try {
      if (props.applySettings) await props.applySettings(command)
      else if (props.mutate && props.base) {
        const { kind: _, ...fields } = command
        await props.mutate(props.base + '/settings', fields, 'PATCH')
      } else throw new Error('设置接口不可用。')
      if (!scope.signal.aborted) close()
    } catch (e) {
      if (!scope.signal.aborted) error.value = e instanceof Error ? e.message : '设置未确认。'
    } finally {
      saving.value = false
    }
  }
  onMounted(() => void load())
  onBeforeUnmount(() => {
    device?.removeEventListener('abort', retire)
    scope.abort()
  })
  return {
    model,
    effort,
    tier,
    options,
    profiles,
    currentProfile,
    selectedProfile,
    loading,
    saving,
    error,
    profileError,
    activeModel,
    efforts,
    supportedEffort,
    fastTier,
    fast,
    enabled,
    canProfile,
    chooseModel,
    save,
  }
}
