<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { request } from './api'
import type { components } from './generated-api'
import type { DirectoryPage } from './domain/lifecycle'
import { scopeKey, type EnvironmentScope } from './domain/scope'
import { useDialogFocus } from './dialogFocus'
type Workspace = components['schemas']['WorkspaceView']
type Catalog = components['schemas']['WorkspaceCatalog']
type Operation = components['schemas']['OperationResponse']
const props = defineProps<{
  connected: boolean
  revision: string
  scoped?: {
    targets: (EnvironmentScope & { label: string })[]
    initialTarget: string
    showTarget: boolean
    read: (scope: EnvironmentScope, cursor: string | null, signal: AbortSignal) => Promise<DirectoryPage>
    create: (scope: EnvironmentScope, id: string, current: () => boolean) => Promise<void>
    pending: (scope: EnvironmentScope) => string[]
    check: (scope: EnvironmentScope, current: () => boolean) => Promise<void>
  }
}>()
const emit = defineEmits<{ close: []; created: [string]; records: [target?: string] }>()
const { dialog, trap } = useDialogFocus()
const targetId = ref(
  props.scoped?.initialTarget || (props.scoped?.targets.length === 1 ? props.scoped.targets[0].target : ''),
)
const target = computed(() => props.scoped?.targets.find((option) => option.target === targetId.value))
const targetKey = computed(() => (target.value ? scopeKey(target.value) : ''))
const unresolved = computed(() => (target.value ? (props.scoped?.pending(target.value) ?? []) : []))
const items = ref<Workspace[]>([]),
  selected = ref(''),
  loading = ref(true),
  busy = ref(false),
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
async function load(more = false) {
  const scope = target.value
  if (!props.connected || (props.scoped && !scope)) {
    loading.value = false
    return
  }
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
    const page = props.scoped && scope ? await props.scoped.read(scope, cursor, controller.signal) : null
    const result = page
      ? {
          ...page,
          items: page.items.map((entry) => ({
            ...entry,
            name: entry.cwd.split('/').filter(Boolean).at(-1) ?? entry.cwd,
          })),
        }
      : await request<Catalog>('/api/v1/workspaces', undefined, 'GET', controller.signal)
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
  if (
    !selected.value ||
    busy.value ||
    loading.value ||
    !catalogValid.value ||
    !props.connected ||
    !filtered.value.some((i) => i.id === selected.value) ||
    unresolved.value.length ||
    (props.scoped && !scope)
  )
    return
  busy.value = true
  error.value = ''
  const key = targetKey.value
  const generationAtClick = generation
  try {
    if (props.scoped && scope) {
      await props.scoped.create(
        scope,
        selected.value,
        () => key === targetKey.value && generation === generationAtClick,
      )
      return
    }
    const r = await request<Operation>('/api/v1/threads', { workspaceId: selected.value })
    if (r.state !== 'confirmed' || !r.resourceId) throw new Error('创建结果尚未确认，请刷新会话列表核对。')
    emit('created', r.resourceId)
  } catch (e) {
    if (key === targetKey.value && generation === generationAtClick) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function checkOperation() {
  const scope = target.value
  if (!props.scoped || !scope || busy.value) return
  const key = targetKey.value
  busy.value = true
  error.value = ''
  try {
    await props.scoped.check(scope, () => key === targetKey.value)
  } catch (e) {
    if (key === targetKey.value) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
watch(
  targetKey,
  () => {
    controller.abort()
    generation++
    items.value = []
    selected.value = ''
    error.value = ''
    readError.value = ''
    query.value = ''
    nextCursor.value = null
    complete.value = true
    catalogValid.value = false
    loading.value = false
    if (!busy.value) void load()
  },
  { flush: 'sync' },
)
watch(
  () => [props.connected, props.revision],
  () => {
    if (!props.connected) {
      controller.abort()
      generation++
      loading.value = false
      catalogValid.value = false
      items.value = []
      selected.value = ''
    } else if (!busy.value) void load()
  },
)
onMounted(() => {
  void load()
  timer = window.setInterval(() => {
    if (props.connected && !busy.value && !loading.value) void load()
  }, 60_000)
})
onBeforeUnmount(() => {
  generation++
  controller.abort()
  clearInterval(timer)
})
</script>
<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-label="新建会话"
      @keydown="trap"
      @keydown.esc.stop="!busy && emit('close')"
    >
      <header class="dialog-header">
        <div>
          <h2>新建会话</h2>
        </div>
        <button
          class="dialog-close icon-btn"
          aria-label="关闭新建会话"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body workspace-picker">
        <p class="muted">选择已授权工作目录。使用现有共享后台及默认执行配置，不自动开始任务。</p>
        <label v-if="scoped?.showTarget">
          运行环境
          <select v-model="targetId" :disabled="busy" aria-label="新建会话运行环境">
            <option value="">选择运行环境</option>
            <option v-for="option in scoped.targets" :key="scopeKey(option)" :value="option.target">
              {{ option.label }}
            </option>
          </select>
        </label>
        <div class="workspace-controls">
          <span class="muted small">{{ items.length }} 个可用目录</span>
          <button
            class="outline"
            :disabled="busy || loading || !connected || (!!scoped && !target)"
            @click="load()"
          >
            刷新目录
          </button>
        </div>
        <p v-if="!complete && !nextCursor" class="muted small">
          目录超过读取预算，仅显示当前已获取的可用目录。
        </p>
        <p v-if="error || readError" class="error" role="alert">{{ error || readError }}</p>
        <div v-if="unresolved.length" role="status" class="muted small">
          <p>操作结果待核对</p>
          <p v-for="id in unresolved" :key="id">{{ id }}</p>
          <button class="outline" :disabled="busy || !target || !connected" @click="checkOperation">
            核对新建操作
          </button>
        </div>
        <button
          v-if="(unresolved.length || error) && (!scoped || target)"
          class="outline"
          :disabled="busy"
          @click="emit('records', target?.target)"
        >
          查看操作记录
        </button>
        <p v-if="loading" class="muted">正在查找工作目录…</p>
        <p v-else-if="!items.length && (!scoped || target)" class="muted">
          没有可用目录。请先从终端打开项目或配置 CODEX_RC_WORKSPACES。
        </p>
        <input
          v-if="items.length"
          v-model="query"
          aria-label="查找授权工作目录"
          placeholder="按项目名称或路径筛选"
        />
        <p v-if="items.length && !filtered.length" class="muted">无匹配项目。</p>
        <label v-for="item in filtered" :key="item.id" class="workspace-choice"
          ><input v-model="selected" type="radio" :value="item.id" /><span
            ><strong>{{ item.name }}</strong
            ><small>{{ item.cwd }}</small></span
          ></label
        >
        <button v-if="nextCursor" class="outline" :disabled="loading || busy" @click="load(true)">
          加载更多目录
        </button>
        <p v-if="selected" class="muted small">将创建独立会话 ID，创建后进入聊天，可复制 ID 并从终端恢复。</p>
        <button
          class="primary"
          :disabled="
            busy ||
            loading ||
            !catalogValid ||
            !connected ||
            !!unresolved.length ||
            !filtered.some((i) => i.id === selected)
          "
          @click="create"
        >
          {{ busy ? '创建中…' : '创建空白会话' }}
        </button>
      </div>
    </section>
  </div>
</template>
<style scoped>
.workspace-picker {
  display: grid;
  gap: 12px;
}
.workspace-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.workspace-choice {
  display: flex;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  align-items: center;
}
.workspace-choice span {
  display: grid;
  overflow-wrap: anywhere;
}
.workspace-choice small {
  color: var(--muted);
}
</style>
