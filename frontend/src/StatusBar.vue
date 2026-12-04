<script setup lang="ts">
import { computed, nextTick, ref, watch, onBeforeUnmount } from 'vue'
import { request, type ApiSchema } from './api'
import type { ThreadSummary } from './types'
import { STATUS_FIELDS, type StatusField } from './appearance'
import {
  quotaSnapshot as limits,
  quotaStale,
  quotaRefreshing,
  refreshQuota,
  QUOTA_REFRESH_MS,
  type QuotaWindow as Window,
} from './quotaStore'
type Model = ApiSchema<'ModelView'>
const props = defineProps<{
  thread: ThreadSummary
  connected: boolean
  canChange: boolean
  readOnly?: boolean
  epoch?: string
  usageRevision?: number
  fields?: StatusField[]
  compact?: boolean
}>()
const emit = defineEmits<{ changed: [] }>()
const expandedChoice = ref<boolean | null>(null)
const detailsExpanded = computed(() => expandedChoice.value ?? !props.compact)
const availableFields = computed(() =>
  (props.fields ?? STATUS_FIELDS).filter((field) => field !== 'git' || !!props.thread.gitBranch),
)
const hasDetails = computed(() => availableFields.value.some((field) => field !== 'model'))
const visibleFields = computed(() =>
  detailsExpanded.value ? availableFields.value : availableFields.value.filter((field) => field === 'model'),
)
const primaryFields = computed(() =>
  visibleFields.value.filter((field) => field !== 'context' && field !== 'quota'),
)
const secondaryFields = computed(() =>
  visibleFields.value.filter((field) => field === 'context' || field === 'quota'),
)
function toggleDetails() {
  expandedChoice.value = !detailsExpanded.value
}
const activity = ref<ApiSchema<'UsageResponse'> | null>(null)
type Panel = 'model' | 'limits' | 'context' | 'permissions'
const titles = { model: '模型与推理', limits: '账户额度', context: '会话上下文', permissions: '选择权限模式' }
const profiles = ref<ApiSchema<'PermissionProfileView'>[]>([])
const selectedProfile = ref('')
const currentProfile = ref<string | null>(null)
const panel = ref<Panel | null>(null),
  models = ref<Model[]>([]),
  account = ref<ApiSchema<'AccountResponse'> | null>(null),
  error = ref(''),
  loading = ref(false),
  saving = ref(false),
  model = ref(''),
  effort = ref(''),
  serviceTier = ref('')
const dialogElement = ref<HTMLElement | null>(null)
let returnFocus: HTMLElement | null = null
watch(panel, async (value, previous) => {
  await nextTick()
  if (value && panel.value === value)
    dialogElement.value?.querySelector<HTMLElement>('.dialog-close')?.focus({ preventScroll: true })
  else if (!value && previous && !panel.value && returnFocus?.isConnected)
    returnFocus.focus({ preventScroll: true })
})
const activeModel = computed(() => models.value.find((m) => m.model === model.value))
// Use only the tier IDs actually advertised for this model. Fast's legacy
// request spelling is "priority"; the catalog can also advertise "fast".
function isFastId(value?: string | null) {
  return ['fast', 'priority'].includes(value?.trim().toLowerCase() ?? '')
}
function isFastTier(value?: string | null) {
  return (
    isFastId(value) ||
    models.value.some((m) =>
      m.serviceTiers?.some((tier) => tier.id === value && tier.name?.trim().toLowerCase() === 'fast'),
    )
  )
}
const fastTier = computed(() =>
  activeModel.value?.serviceTiers?.find(
    (tier) => isFastId(tier.id) || tier.name?.trim().toLowerCase() === 'fast',
  ),
)
const fastEnabled = computed(() => isFastTier(serviceTier.value))
const canToggleFast = computed(
  () =>
    props.canChange &&
    props.connected &&
    !loading.value &&
    !saving.value &&
    !!activeModel.value &&
    (!!fastTier.value || fastEnabled.value),
)
function toggleFast() {
  if (!canToggleFast.value) return
  serviceTier.value = fastEnabled.value ? '' : (fastTier.value?.id ?? '')
}
const last = computed(() => props.thread.tokenUsage?.last?.totalTokens),
  windowSize = computed(() => props.thread.tokenUsage?.modelContextWindow)
const estimate = computed(() => props.thread.contextRemainingPercent ?? null)
const remaining = (w: Window) => Math.max(0, Math.min(100, 100 - w.usedPercent))
const duration = (w: Window) =>
  w.durationMinutes
    ? w.durationMinutes % 1440 === 0
      ? `${w.durationMinutes / 1440} 天`
      : w.durationMinutes % 60 === 0
        ? `${w.durationMinutes / 60} 小时`
        : `${w.durationMinutes} 分钟`
    : w.kind === 'primary'
      ? '主额度'
      : '次额度'
const quotaText = computed(() => {
  const windows = limits.value?.items?.[0]?.windows ?? []
  return windows.length
    ? windows
        .map((w) => {
          const d = w.durationMinutes
          const label = d ? (d % 1440 === 0 ? `${d / 1440}d` : d % 60 === 0 ? `${d / 60}h` : `${d}m`) : ''
          return `${label ? label + ' ' : ''}${remaining(w)}%`
        })
        .join(' · ')
    : '—'
})
const format = (n?: number | null) =>
  typeof n === 'number' && Number.isFinite(n) && n >= 0 ? n.toLocaleString('zh-CN') : '未知'
let generation = 0
async function loadLimits(refresh = false) {
  await refreshQuota(props.epoch, props.connected, refresh)
}
async function open(which: Panel) {
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  panel.value = which
  error.value = ''
  loading.value = true
  const before = ++generation
  try {
    if (which === 'model') {
      model.value = props.thread.model ?? ''
      effort.value = props.thread.reasoningEffort ?? ''
      serviceTier.value = props.thread.serviceTier ?? ''
      const r = await request<ApiSchema<'ModelsResponse'>>(
        `/api/v1/threads/${encodeURIComponent(props.thread.id)}/models`,
      )
      if (before === generation) models.value = r.items ?? []
    } else if (which === 'permissions') {
      profiles.value = []
      selectedProfile.value = ''
      currentProfile.value = null
      const catalog = await request<ApiSchema<'PermissionProfilesResponse'>>(
        `/api/v1/threads/${encodeURIComponent(props.thread.id)}/permission-profiles`,
      )
      if (before === generation) {
        profiles.value = catalog.items
        currentProfile.value = catalog.current
        selectedProfile.value = catalog.current ?? ''
      }
    } else if (which === 'limits') {
      await loadLimits()
      const r = await request<ApiSchema<'AccountResponse'>>('/api/v1/account')
      if (before === generation) account.value = r
      try {
        const usage = await request<ApiSchema<'UsageResponse'>>('/api/v1/account/usage')
        if (before === generation) activity.value = usage
      } catch {
        if (before === generation) activity.value = null
      }
    }
  } catch (e) {
    if (before === generation) error.value = (e as Error).message
  } finally {
    if (before === generation) loading.value = false
  }
}
const profileBlockReason = computed(() => {
  if (!props.connected) return '后台尚未连接，请等待自动恢复。'
  if (props.readOnly || !props.canChange) return '当前会话为只读或此设备没有设置权限。'
  if (!props.thread.attached || !['idle', 'active'].includes(props.thread.status ?? ''))
    return '请先接入会话并等待状态同步。'
  if (props.thread.needsAttention || props.thread.pendingUncertain)
    return '请先完成待处理交互，切换权限模式不能跳过当前审批。'
  if (!loading.value && !profiles.value.some((p) => p.allowed)) return '当前环境没有可选择的权限模式。'
  if (!loading.value && selectedProfile.value === currentProfile.value)
    return '已是当前模式，请选择其他模式。'
  if (!loading.value && !profiles.value.some((p) => p.allowed && p.id === selectedProfile.value))
    return '请选择可用权限模式。'
  return ''
})
const canApplyProfile = computed(
  () =>
    !profileBlockReason.value &&
    !loading.value &&
    !saving.value &&
    profiles.value.some((p) => p.allowed && p.id === selectedProfile.value),
)

async function applyProfile() {
  if (!canApplyProfile.value) return
  const before = generation
  saving.value = true
  error.value = ''
  try {
    await request(
      `/api/v1/threads/${encodeURIComponent(props.thread.id)}/settings`,
      { permissions: selectedProfile.value },
      'PATCH',
    )
    if (before === generation) {
      panel.value = null
      emit('changed')
    }
  } catch (e) {
    if (before === generation) error.value = (e as Error).message
  } finally {
    saving.value = false
  }
}
function chooseModel() {
  effort.value =
    activeModel.value?.defaultReasoningEffort ??
    activeModel.value?.supportedReasoningEfforts?.[0]?.reasoningEffort ??
    ''
  serviceTier.value = fastEnabled.value && fastTier.value ? fastTier.value.id : ''
}
async function save() {
  if (!props.canChange || !props.connected || !activeModel.value || saving.value) return
  saving.value = true
  error.value = ''
  try {
    // Preserve an existing non-Fast/legacy tier when changing unrelated
    // settings. Only submit a supported tier or explicitly clear it.
    const selectedTier = fastEnabled.value && fastTier.value ? fastTier.value.id : serviceTier.value
    const tierFields =
      !selectedTier || activeModel.value.serviceTiers?.some((tier) => tier.id === selectedTier)
        ? { serviceTier: selectedTier || null }
        : {}
    await request(
      `/api/v1/threads/${encodeURIComponent(props.thread.id)}/settings`,
      {
        model: model.value,
        ...(effort.value ? { effort: effort.value } : {}),
        ...tierFields,
      },
      'PATCH',
    )
    panel.value = null
    emit('changed')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    saving.value = false
  }
}
watch(
  [() => props.thread.id, () => props.epoch, () => props.connected, () => props.readOnly],
  (current, previous) => {
    generation++
    panel.value = null
    models.value = []
    account.value = null
    activity.value = null
    // Refresh a stale quota once after recovery, not on every state event.
    void loadLimits(Boolean(current[2] && previous?.[2] === false && quotaStale.value))
  },
  { immediate: true },
)
const timer = window.setInterval(() => void loadLimits(), QUOTA_REFRESH_MS)
onBeforeUnmount(() => clearInterval(timer))
</script>
<template>
  <div
    v-if="availableFields.length"
    class="session-statusbar"
    :class="{ 'details-expanded': detailsExpanded }"
    role="group"
    aria-label="会话状态栏"
  >
    <div class="status-row status-row-primary">
      <template v-for="field in primaryFields" :key="field"
        ><template v-if="field === 'model'"
          ><button
            class="status-control model-control"
            :disabled="!connected || readOnly"
            @click="open('model')"
          >
            {{ thread.model ?? '模型未知' }}
            <span v-if="thread.reasoningEffort">· {{ thread.reasoningEffort }}</span> ▾
          </button>
          <button
            class="status-control permission-control"
            aria-label="选择权限模式"
            :disabled="!connected || readOnly || !canChange"
            @click="open('permissions')"
          >
            权限 {{ thread.permissionProfile ?? '模式' }} ▾
          </button> </template
        ><span
          v-else-if="field === 'git' && thread.gitBranch"
          class="status-branch"
          :title="'记录的 Git 分支：' + thread.gitBranch"
          >⑂ {{ thread.gitBranch }}</span
        ><span v-else-if="field === 'connection'" class="status-link" :class="{ offline: !connected }">{{
          connected ? '● 已连接' : '○ 离线'
        }}</span></template
      >
      <button
        v-if="hasDetails"
        type="button"
        class="status-control status-toggle"
        :aria-expanded="detailsExpanded"
        :aria-label="detailsExpanded ? '收起会话状态' : '展开会话状态'"
        :title="detailsExpanded ? '收起上下文、额度等信息' : '展开上下文、额度等信息'"
        @click="toggleDetails"
      >
        {{ detailsExpanded ? '收起' : '状态' }}
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <path
            :d="detailsExpanded ? 'm5 7 5 5 5-5' : 'm5 12 5-5 5 5'"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
      </button>
    </div>
    <div v-if="secondaryFields.length" class="status-row status-row-secondary">
      <template v-for="field in secondaryFields" :key="field">
        <button v-if="field === 'context'" class="status-control context-control" @click="open('context')">
          上下文 {{ estimate === null ? '—' : `剩余 ${estimate}%` }}
        </button>
        <button
          v-else-if="field === 'quota'"
          class="status-control quota-control"
          :title="quotaStale ? '上次有效额度，等待更新' : '额度每30秒刷新'"
          @click="open('limits')"
        >
          额度 {{ quotaText }} ▾
        </button>
      </template>
    </div>
  </div>
  <div v-if="panel" class="modal-scrim" @click.self="panel = null">
    <section
      ref="dialogElement"
      class="dialog status-dialog"
      role="dialog"
      aria-modal="true"
      @keydown.esc="panel = null"
      :aria-label="titles[panel]"
    >
      <header class="dialog-header">
        <div>
          <p class="eyebrow">SESSION STATUS</p>
          <h2>{{ titles[panel] }}</h2>
        </div>
        <button
          class="dialog-close icon-btn"
          title="关闭状态详情"
          aria-label="关闭状态详情"
          @click="panel = null"
        >
          ×
        </button>
      </header>
      <div class="dialog-body status-details">
        <p v-if="error" class="error">{{ error }}</p>
        <p v-if="loading" class="muted">正在读取后台数据…</p>
        <template v-if="panel === 'permissions'">
          <p>当前权限模式 · {{ currentProfile ?? thread.permissionProfile ?? '未知' }}</p>
          <label
            >后续轮次权限模式<select
              v-model="selectedProfile"
              :disabled="loading || saving || !profiles.length"
            >
              <option value="" disabled>请选择模式</option>
              <option v-for="p in profiles" :key="p.id" :value="p.id" :disabled="!p.allowed">
                {{ p.id }}{{ p.allowed ? '' : '（策略限制）' }}
              </option>
            </select></label
          >
          <p v-if="profiles.find((p) => p.id === selectedProfile)?.description" class="muted">
            {{ profiles.find((p) => p.id === selectedProfile)?.description }}
          </p>
          <p v-if="!loading && !error && !profiles.length" class="muted">当前环境未提供权限模式。</p>
          <p v-if="thread.status === 'active'" class="small muted">
            当前任务保持原来的权限模式；本次设置仅用于后续轮次。
          </p>
          <p v-if="profileBlockReason && !loading" class="small muted" role="status">
            {{ profileBlockReason }}
          </p>
          <button class="primary" :disabled="!canApplyProfile" @click="applyProfile">应用权限模式</button>
        </template>
        <template v-else-if="panel === 'model'"
          ><p class="muted small">
            后续轮次配置：{{ thread.model ?? '未知' }} ·
            {{ thread.reasoningEffort ?? '默认' }}。修改影响后续轮次，不中断当前任务。
          </p>
          <p v-if="thread.actualModel">本轮重路由至：{{ thread.actualModel }}</p>
          <p v-else-if="thread.activeTurnId" class="muted small">当前实际运行模型未由协议单独确认。</p>
          <label
            >模型<select
              aria-label="模型"
              v-model="model"
              :disabled="!canChange || !models.length"
              @change="chooseModel"
            >
              <option v-for="m in models" :key="m.model" :value="m.model">
                {{ m.displayName ?? m.model }}
              </option>
            </select></label
          >
          <p v-if="activeModel?.description" class="muted small">{{ activeModel.description }}</p>
          <label
            >推理强度<select
              aria-label="推理强度"
              v-model="effort"
              :disabled="!canChange || !activeModel?.supportedReasoningEfforts?.length"
            >
              <option
                v-for="e in activeModel?.supportedReasoningEfforts ?? []"
                :key="e.reasoningEffort"
                :value="e.reasoningEffort"
              >
                {{ e.reasoningEffort }}
              </option>
            </select></label
          >
          <div class="fast-setting">
            <div class="fast-setting-copy">
              <strong>Fast</strong>
              <small class="muted">{{
                fastTier
                  ? fastTier.description || '加速后续回复，可能消耗更多额度。'
                  : fastEnabled
                    ? '当前已配置 Fast，可关闭。'
                    : '当前模型不支持 Fast。'
              }}</small>
            </div>
            <button
              type="button"
              class="fast-switch"
              role="switch"
              aria-label="Fast"
              :aria-checked="fastEnabled"
              :disabled="!canToggleFast"
              :title="fastEnabled ? '关闭 Fast，恢复默认档位' : '开启 Fast'"
              @click="toggleFast"
            >
              <span aria-hidden="true"></span>
            </button>
          </div>
          <button
            v-if="canChange"
            class="primary"
            :disabled="saving || !activeModel || !connected || thread.needsAttention"
            @click="save"
          >
            {{ saving ? '提交中…' : '应用到后续轮次' }}
          </button>
          <p v-if="!loading && !models.length" class="muted">模型目录不可用，保留原配置。</p></template
        ><template v-else-if="panel === 'limits'"
          ><p>登录方式：{{ account?.type ?? '未知' }} · 套餐：{{ account?.plan ?? '未知' }}</p>
          <div v-for="group in limits?.items ?? []" :key="group.id" class="quota-group">
            <strong>{{ group.label }}</strong>
            <div v-for="w in group.windows" :key="w.kind" class="quota-window">
              <span>{{ duration(w) }} · {{ remaining(w) }}% 剩余</span
              ><progress :value="remaining(w)" max="100" /><small
                >重置时间：{{ w.resetsAt ? new Date(w.resetsAt * 1000).toLocaleString() : '未知' }}</small
              >
            </div>
          </div>
          <p v-if="!limits && !loading" class="muted">账户额度不可用（并非无限额度）。</p>
          <p v-if="limits?.updatedAt" class="muted small">
            更新于 {{ new Date(limits.updatedAt * 1000).toLocaleTimeString() }}
          </p>
          <p v-if="quotaStale" class="muted small">暂时无法更新，显示上次有效额度。</p>
          <button class="outline" :disabled="!connected || quotaRefreshing" @click="loadLimits(true)">
            {{ quotaRefreshing ? '正在刷新…' : '刷新额度' }}
          </button>
          <section v-if="activity?.available && activity.daily.length" class="usage-trend">
            <h3>最近每日 Token</h3>
            <div v-for="day in activity.daily.slice(-14)" :key="day.date" class="usage-day">
              <span>{{ day.date }}</span><progress
                :value="day.tokens"
                :max="Math.max(1, ...activity.daily.slice(-14).map((x) => x.tokens))"
              /><span>{{ format(day.tokens) }}</span>
            </div>
          </section></template
        ><template v-else
          ><p>模型上下文窗口：{{ format(windowSize) }}</p>
          <p>最近报告的 Token：{{ format(last) }}</p>
          <p v-if="thread.tokenUsage?.observedAt" class="muted small">
            RC 最近接收报告：{{ new Date(thread.tokenUsage.observedAt * 1000).toLocaleString() }}
          </p>
          <div class="quota-group">
            <strong>最近报告</strong>
            <p>
              输入：{{ format(thread.tokenUsage?.last?.inputTokens) }}（其中缓存
              {{ format(thread.tokenUsage?.last?.cachedInputTokens) }}）
            </p>
            <p>
              输出：{{ format(thread.tokenUsage?.last?.outputTokens) }}（其中推理
              {{ format(thread.tokenUsage?.last?.reasoningOutputTokens) }}）
            </p>
          </div>
          <p v-if="estimate !== null" class="muted small">
            按 Codex CLI 0.173.0 的固定基线口径估算，用户可用上下文剩余 {{ estimate }}%。
          </p>
          <div class="quota-group">
            <strong>会话累计</strong>
            <p>累计总计：{{ format(thread.tokenUsage?.total?.totalTokens) }}</p>
            <p>累计输入：{{ format(thread.tokenUsage?.total?.inputTokens) }}</p>
            <p>累计输出：{{ format(thread.tokenUsage?.total?.outputTokens) }}</p>
            <p>缓存输入：{{ format(thread.tokenUsage?.total?.cachedInputTokens) }}</p>
            <p>推理输出：{{ format(thread.tokenUsage?.total?.reasoningOutputTokens) }}</p>
            <small class="muted"
              >缓存输入和推理输出分别是输入、输出的子集，不重复累加；累计用量不是当前上下文。</small
            >
          </div></template
        >
      </div>
    </section>
  </div>
</template>
<style scoped>
.session-statusbar {
  display: grid;
  gap: 1px;
  padding: 2px 12px;
  background: var(--surface-soft);
  border-top: 1px solid var(--border);
  font-size: 12px;
  color: var(--muted);
  min-height: 34px;
  flex-shrink: 0;
}
.status-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.status-row-secondary {
  gap: 12px;
}
.context-control {
  flex: none;
}
.quota-control {
  min-width: 0;
  flex-shrink: 1;
}
.status-control {
  border: 0;
  background: transparent;
  font-size: inherit;
  color: inherit;
  padding: 4px 6px;
  cursor: pointer;
  border-radius: 4px;
  max-width: 100%;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.status-control:hover {
  background: var(--accent-bg);
}
.status-toggle {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  margin-inline-start: auto;
  flex: none;
}
.status-toggle svg {
  width: 15px;
  height: 15px;
  flex: none;
}
.status-branch {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.status-link {
  margin-left: auto;
  color: #28684e;
  white-space: nowrap;
}
.status-link.offline {
  color: #9b4c43;
}
.status-details {
  display: grid;
  gap: 12px;
}
.status-details label {
  display: grid;
  gap: 8px;
}
.status-details select {
  padding: 10px;
  border: 1px solid #c6d1e0;
  border-radius: 8px;
  max-width: 100%;
}
.fast-setting {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
}
.fast-setting-copy {
  display: grid;
  min-width: 0;
  gap: 4px;
}
.fast-switch {
  position: relative;
  flex: none;
  width: 44px;
  height: 26px;
  border-radius: 99px;
  background: #7d8b9d;
  padding: 3px;
  transition: background 0.15s;
}
.fast-switch span {
  display: block;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 1px 3px #0002;
  transition: transform 0.15s;
}
.fast-switch[aria-checked='true'] {
  background: var(--accent);
}
.fast-switch[aria-checked='true'] span {
  transform: translateX(18px);
}
.quota-group {
  display: grid;
  gap: 9px;
  padding: 12px;
  border: 1px solid #dce3ee;
  border-radius: 10px;
}
.quota-window {
  display: grid;
  gap: 5px;
}
.quota-window progress {
  width: 100%;
  height: 10px;
  accent-color: #4282d0;
}
@media (max-width: 760px) {
  .session-statusbar {
    gap: 0;
    padding: 1px max(5px, env(safe-area-inset-right)) max(2px, env(safe-area-inset-bottom))
      max(5px, env(safe-area-inset-left));
    font-size: 11px;
  }
  .status-row {
    gap: 4px;
  }
  .status-row .status-control {
    padding: 3px 4px;
    min-height: 26px;
  }
  .model-control {
    max-width: 50%;
  }
  .permission-control {
    max-width: 44%;
  }
  .status-link {
    margin-inline-start: 0;
  }
}
</style>
