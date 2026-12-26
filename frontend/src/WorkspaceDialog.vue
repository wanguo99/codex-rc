<script setup lang="ts">
import { coreSessionsOnly } from './adapters/deployment'
import { backdropDismiss } from './backdropDismiss'
import { computed, nextTick, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { ModelChoice, ModelOption } from './domain/usage'
import type { LifecyclePort } from './adapters/ports'
import type { DirectorySelection } from './domain/lifecycle'
import { scopeKey, type EnvironmentScope } from './domain/scope'
import { directoryName } from './sessionGroups'
import { useDialogFocus } from './dialogFocus'

const DirectoryBrowser = defineAsyncComponent(() => import('./workspace/DirectoryBrowser.vue'))
type Workspace = { id: string; cwd: string; name: string }
const props = defineProps<{
  scoped: {
    targets: (EnvironmentScope & { label: string })[]
    initialTarget: string
    models: LifecyclePort['readCreationModels']
    read: LifecyclePort['readDirectories']
    mkdir: LifecyclePort['createDirectory']
    browse: LifecyclePort['browseDirectories']
    create: (
      scope: EnvironmentScope,
      choice: DirectorySelection,
      name: string,
      settings: ModelChoice | null,
      current: () => boolean,
    ) => Promise<void>
    pending: (scope: EnvironmentScope) => string[]
    check: (scope: EnvironmentScope, id: string, current: () => boolean) => Promise<void>
  }
}>()
const emit = defineEmits<{ close: []; records: [target?: string] }>()
const { trap } = useDialogFocus()
const targetId = ref(
  props.scoped.initialTarget || (props.scoped.targets.length === 1 ? props.scoped.targets[0].target : ''),
)
const target = computed(() => props.scoped.targets.find((option) => option.target === targetId.value))
const targetKey = computed(() => (target.value ? scopeKey(target.value) : ''))
const models = ref<ModelOption[]>([])
const model = ref('')
const effort = ref('')
const selectedModel = computed(() => models.value.find((item) => item.model === model.value))
const efforts = computed(() => selectedModel.value?.supportedReasoningEfforts ?? [])
const loadingModels = ref(false)
const retryModels = ref(0)
watch(
  [targetKey, retryModels],
  (_, __, cleanup) => {
    if (coreSessionsOnly) return
    const scope = target.value
    models.value = []
    model.value = ''
    effort.value = ''
    loadingModels.value = !!scope
    if (!scope) return
    const ctl = new AbortController()
    cleanup(() => ctl.abort())
    void props.scoped
      .models(scope, ctl.signal)
      .then((result) => {
        if (!ctl.signal.aborted && result.available) models.value = result.items.filter((item) => item.model)
      })
      .catch(() => {
        /* Creation with target defaults stays available. */
      })
      .finally(() => {
        if (!ctl.signal.aborted) loadingModels.value = false
      })
  },
  { immediate: true, flush: 'sync' },
)
const unresolved = computed(() => (target.value ? props.scoped.pending(target.value) : []))
const browsing = ref(false)
const browsed = ref<DirectorySelection | null>(null)
const items = ref<Workspace[]>([]),
  selected = ref(''),
  loading = ref(true),
  working = ref(false),
  makingDirectory = ref(false),
  busy = computed(() => working.value || makingDirectory.value),
  error = ref(''),
  readError = ref(''),
  query = ref(''),
  complete = ref(true),
  catalogValid = ref(false),
  nextCursor = ref<string | null>(null)
const seen = new Set<string>()
let generation = 0,
  controller = new AbortController()
let timer: number | undefined
const filtered = computed(() =>
  items.value.filter((i) => (i.name + ' ' + i.cwd).toLowerCase().includes(query.value.trim().toLowerCase())),
)
const choice = computed(() => {
  if (browsing.value) return browsed.value
  if (!catalogValid.value || !filtered.value.some((item) => item.id === selected.value)) return null
  return { directoryId: selected.value }
})
const picking = ref(false)
const opener = ref<HTMLButtonElement>()
const closeButton = ref<HTMLButtonElement>()
const chosen = ref<DirectorySelection | null>(null)
const name = ref('')
const tooLong = computed(() => Array.from(name.value.trim()).length > 120)
const canCreate = computed(
  () =>
    !tooLong.value &&
    !!target.value &&
    !!chosen.value &&
    !busy.value &&
    !loading.value &&
    !unresolved.value.length,
)
function selectDirectory(value: DirectorySelection | null) {
  browsed.value = value
  error.value = ''
}
async function load(more = false) {
  const scope = target.value
  if (browsing.value || !scope) return
  const cursor = more ? nextCursor.value : null
  if (more && (!cursor || seen.has(cursor))) return
  controller.abort()
  controller = new AbortController()
  const current = ++generation
  loading.value = true
  if (!more) {
    catalogValid.value = false
    nextCursor.value = null
    seen.clear()
  }
  readError.value = ''
  try {
    const page = await props.scoped.read(scope, cursor, controller.signal)
    const result = {
      ...page,
      items: page.items.map((entry) => ({
        ...entry,
        name: directoryName(entry.cwd),
      })),
    }
    if (current !== generation) return
    if (cursor && page?.nextCursor === cursor) throw new Error('目录分页未推进。')
    if (cursor) seen.add(cursor)
    items.value = more
      ? [...new Map([...items.value, ...result.items].map((item) => [item.id, item])).values()]
      : result.items
    nextCursor.value = page?.nextCursor && !seen.has(page.nextCursor) ? page.nextCursor : null
    complete.value = result.complete
    catalogValid.value = true
    if (!items.value.some((item) => item.id === selected.value)) selected.value = ''
  } catch (e) {
    if (current === generation) {
      readError.value = (e as Error).message
    }
  } finally {
    if (current === generation) loading.value = false
  }
}
async function create() {
  const scope = target.value
  if (!canCreate.value || !chosen.value || !scope) return
  working.value = true
  error.value = ''
  const key = targetKey.value
  const generationAtClick = generation
  try {
    await props.scoped.create(
      scope,
      chosen.value,
      name.value.trim(),
      selectedModel.value ? { model: model.value, ...(effort.value ? { effort: effort.value } : {}) } : null,
      () => key === targetKey.value && generation === generationAtClick,
    )
  } catch (e) {
    if (key === targetKey.value && generation === generationAtClick) error.value = (e as Error).message
  } finally {
    if (generation === generationAtClick) working.value = false
  }
}
async function checkOperation(id: string) {
  const scope = target.value
  if (!scope || busy.value) return
  const key = targetKey.value
  const attempt = generation
  const current = () => key === targetKey.value && generation === attempt
  working.value = true
  error.value = ''
  try {
    await props.scoped.check(scope, id, current)
  } catch (e) {
    if (current()) error.value = (e as Error).message
  } finally {
    if (current()) working.value = false
  }
}
function resetPicker(browse: boolean) {
  controller.abort()
  generation++
  makingDirectory.value = false
  browsing.value = browse
  selectDirectory(null)
  items.value = []
  selected.value = ''
  readError.value = ''
  query.value = ''
  nextCursor.value = null
  complete.value = true
  catalogValid.value = false
  loading.value = false
  if (picking.value && !browse && target.value) void load()
}
function showPicker() {
  picking.value = true
  resetPicker(false)
  if (matchMedia('(max-width: 760px)').matches)
    history.pushState({ ...history.state, directoryPicker: true }, '')
  void nextTick(() => closeButton.value?.focus())
}
function leavePicker() {
  picking.value = false
  resetPicker(false)
  if (history.state?.directoryPicker) history.back()
  void nextTick(() => opener.value?.focus())
}
function dismiss() {
  if (busy.value) return
  if (picking.value) leavePicker()
  else emit('close')
}
function back() {
  if (!picking.value) return
  if (busy.value) history.pushState({ ...history.state, directoryPicker: true }, '')
  else leavePicker()
}
function confirmChoice() {
  if (!choice.value || busy.value || loading.value) return
  chosen.value = choice.value
  leavePicker()
}
watch(
  targetKey,
  () => {
    chosen.value = null
    working.value = false
    resetPicker(false)
  },
  { immediate: true, flush: 'sync' },
)
onMounted(() => {
  window.addEventListener('popstate', back)
  timer = window.setInterval(() => {
    if (picking.value && !browsing.value && !busy.value && !loading.value) void load()
  }, 60_000)
})
onBeforeUnmount(() => {
  generation++
  controller.abort()
  window.removeEventListener('popstate', back)
  if (picking.value && history.state?.directoryPicker) history.back()
  clearInterval(timer)
})

const backdropEvents = backdropDismiss(dismiss)
</script>
<template>
  <div class="modal-scrim" :class="{ picking }" v-on="backdropEvents">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      :aria-label="picking ? '选择工作目录' : '新建会话'"
      @keydown="trap"
      @keydown.esc.stop="dismiss"
    >
      <header class="dialog-header">
        <div>
          <h2>{{ picking ? '选择工作目录' : '新建会话' }}</h2>
        </div>
        <button
          class="dialog-close icon-btn"
          ref="closeButton"
          :aria-label="picking ? '取消选择目录' : '关闭新建会话'"
          :disabled="busy"
          @click="dismiss"
        >
          ×
        </button>
      </header>
      <div class="dialog-body workspace-picker">
        <template v-if="!picking"
          ><label class="connection">
            设备
            <select v-model="targetId" :disabled="busy" aria-label="新建会话连接">
              <option value="">选择连接</option>
              <option v-for="option in scoped.targets" :key="scopeKey(option)" :value="option.target">
                {{ option.label }}
              </option>
            </select>
          </label>
          <div class="connection">
            工作目录<button
              ref="opener"
              class="path"
              aria-label="工作目录"
              :disabled="busy || !target"
              @click="showPicker"
            >
              <span>{{ chosen?.directoryId || '请选择目录' }}</span>
              <svg
                aria-hidden="true"
                width="16"
                height="16"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path d="M4.5 6 8 2.5 11.5 6 M4.5 10 8 13.5 11.5 10" />
              </svg>
            </button>
          </div>
          <label v-if="!coreSessionsOnly" class="connection"
            >会话名（可选）<input v-model="name" :disabled="busy" :aria-invalid="tooLong"
          /></label>
          <p v-if="tooLong" class="error" role="alert">会话名最多 120 个字符。</p>
          <template v-if="target && !coreSessionsOnly">
            <p v-if="loadingModels" role="status" class="muted small">正在读取可用模型…</p>
            <div v-else-if="!models.length" role="status" class="muted small">
              模型列表不可用，将沿用设备默认设置。
              <button class="outline" :disabled="busy" @click="retryModels++">重试</button>
            </div>
            <template v-else>
              <label class="connection"
                >初始模型<select v-model="model" aria-label="初始模型" :disabled="busy" @change="effort = ''">
                  <option value="">沿用设备默认</option>
                  <option v-for="item in models" :key="item.model" :value="item.model">
                    {{ item.displayName || item.model }}{{ item.isDefault ? '（默认）' : '' }}
                  </option>
                </select></label
              >
              <label class="connection"
                >推理强度<select v-model="effort" aria-label="推理强度" :disabled="busy || !efforts.length">
                  <option value="">{{ !model ? '请先选择模型' : '沿用设备设置' }}</option>
                  <option v-for="item in efforts" :key="item.reasoningEffort" :value="item.reasoningEffort">
                    {{ item.reasoningEffort }}
                  </option>
                </select></label
              >
              <p v-if="model" class="muted small">创建后应用于此会话的后续轮次，权限保持不变。</p>
            </template>
          </template>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <div v-if="unresolved.length" role="status" class="muted small">
            <p>{{ busy ? '正在等待新建回执…' : '操作结果待核对' }}</p>
            <div v-for="id in unresolved" :key="id">
              <p>{{ id }}</p>
              <button class="outline" :disabled="busy || !target" @click="checkOperation(id)">
                核对新建操作
              </button>
            </div>
          </div>
          <button
            v-if="(unresolved.length || error) && target"
            class="outline"
            :disabled="busy"
            @click="emit('records', target?.target)"
          >
            查看操作记录
          </button>
          <p v-if="!target" class="muted">
            {{ scoped.targets.length ? '请选择连接。' : '暂无可用连接。' }}
          </p> </template
        ><template v-else
          ><p v-if="readError" class="error" role="alert">{{ readError }}</p>
          <div class="workspace-source" role="group" aria-label="工作目录来源">
            <button
              :aria-label="browsing ? '返回常用目录' : '常用目录'"
              :aria-pressed="!browsing"
              :disabled="busy || !target"
              @click="browsing && resetPicker(false)"
            >
              常用目录
            </button>
            <button
              :aria-pressed="browsing"
              :disabled="busy || !target"
              @click="!browsing && resetPicker(true)"
            >
              浏览目录
            </button>
          </div>
          <p v-if="!target" class="muted">设备暂不可用，请返回选择设备。</p>
          <DirectoryBrowser
            v-else-if="target && browsing"
            :key="targetKey"
            :scope="target"
            :read="scoped.browse"
            :busy="busy"
            :mkdir="scoped.mkdir"
            @creating="makingDirectory = $event"
            @select="selectDirectory"
          />
          <template v-else>
            <div class="workspace-controls">
              <input
                v-if="items.length"
                v-model="query"
                aria-label="查找授权工作目录"
                placeholder="按项目名称或路径筛选"
                :disabled="busy"
              />
              <span v-else-if="loading" class="muted small">正在查找常用目录…</span>
              <span v-else-if="!readError" class="muted small">暂无常用目录，请使用「浏览目录」。</span>
              <button class="outline" :disabled="busy || loading" @click="load()">刷新目录</button>
            </div>
            <p v-if="!complete && !nextCursor" class="muted small">
              目录超过读取预算，仅显示当前已获取的可用目录。
            </p>
            <div v-if="items.length || nextCursor" class="workspace-list">
              <p v-if="items.length && !filtered.length" class="muted">无匹配项目。</p>
              <label v-for="item in filtered" :key="item.id" class="workspace-choice">
                <input v-model="selected" type="radio" :value="item.id" :disabled="busy || !catalogValid" />
                <span>
                  <strong>{{ item.name }}</strong>
                  <small>{{ item.cwd }}</small>
                </span>
              </label>
              <button v-if="nextCursor" class="outline" :disabled="loading || busy" @click="load(true)">
                加载更多目录
              </button>
            </div>
          </template>
        </template>
      </div>
      <footer v-if="picking" class="dialog-footer">
        <output v-if="choice" aria-label="已选工作目录">{{ choice.directoryId }}</output>
        <button class="primary" :disabled="!choice || busy || loading" @click="confirmChoice">
          选择此目录
        </button>
      </footer>
      <footer v-else class="dialog-footer">
        <span class="muted small">选定工作目录后创建，不自动开始任务。</span>
        <button class="primary" :disabled="!canCreate" @click="create">
          {{ working ? '创建中…' : '创建会话' }}
        </button>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.path {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.path svg {
  flex: none;
}
.path span {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  text-align: left;
}
@media (max-width: 760px) {
  .picking {
    padding: 0;
  }
  .picking .dialog {
    width: 100%;
    max-width: none;
    height: 100dvh;
    max-height: 100dvh;
    border-radius: 0;
  }
}
.workspace-picker {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  overflow-wrap: anywhere;
}
.connection,
.workspace-controls {
  display: flex;
  align-items: center;
  gap: 8px;
}
.connection .path,
.connection input,
.connection select,
.workspace-controls input {
  flex: 1;
  min-width: 0;
  padding: 7px 9px;
  border: 1px solid var(--field-border);
  background: var(--field-bg);
  color: var(--field-text);
  border-radius: 7px;
  font-size: 16px;
}
.workspace-controls button,
.dialog-footer button {
  flex: none;
  margin-left: auto;
}
.workspace-source {
  display: grid;
  grid-template-columns: 1fr 1fr;
  background: var(--surface-soft);
  padding: 3px;
  border-radius: 9px;
}
.workspace-source button {
  min-height: 36px;
  border-radius: 7px;
  color: var(--muted);
  font-size: 14px;
}
.workspace-source button[aria-pressed='true'] {
  background: var(--accent-bg);
  color: var(--text);
  font-weight: 650;
}
.workspace-list {
  display: grid;
  gap: 6px;
  overflow: auto;
  max-height: 40dvh;
  padding: 2px;
}
.workspace-choice {
  display: flex;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  align-items: center;
  cursor: pointer;
}
.workspace-choice:has(:checked) {
  background: var(--accent-bg);
  border-color: var(--accent);
}
.workspace-choice span {
  display: grid;
  min-width: 0;
}
.workspace-choice small {
  color: var(--muted);
}
.dialog-footer output {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 4.5em;
  overflow: auto;
  font-size: 13px;
}
</style>
