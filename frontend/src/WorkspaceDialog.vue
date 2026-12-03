<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { request } from './api'
import type { components } from './generated-api'
type Workspace = components['schemas']['WorkspaceView']
type Catalog = components['schemas']['WorkspaceCatalog']
type Operation = components['schemas']['OperationResponse']
const props = defineProps<{ connected: boolean; revision: string }>()
const emit = defineEmits<{ close: []; created: [string] }>()
const items = ref<Workspace[]>([]),
  selected = ref(''),
  loading = ref(true),
  busy = ref(false),
  error = ref(''),
  readError = ref(''),
  query = ref(''),
  complete = ref(true),
  catalogValid = ref(false)
let generation = 0,
  controller = new AbortController()
let timer: number | undefined
const filtered = computed(() =>
  items.value.filter((i) => (i.name + ' ' + i.cwd).toLowerCase().includes(query.value.trim().toLowerCase())),
)
async function load() {
  controller.abort()
  controller = new AbortController()
  const current = ++generation
  loading.value = true
  catalogValid.value = false
  readError.value = ''
  try {
    const result = await request<Catalog>('/api/v1/workspaces', undefined, 'GET', controller.signal)
    if (current !== generation) return
    items.value = result.items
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
  if (
    !selected.value ||
    busy.value ||
    loading.value ||
    !catalogValid.value ||
    !props.connected ||
    !filtered.value.some((i) => i.id === selected.value)
  )
    return
  busy.value = true
  error.value = ''
  try {
    const r = await request<Operation>('/api/v1/threads', { workspaceId: selected.value })
    if (r.state !== 'confirmed' || !r.resourceId) throw new Error('创建结果尚未确认，请刷新会话列表核对。')
    emit('created', r.resourceId)
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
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
    <section class="dialog" role="dialog" aria-modal="true" aria-label="新建会话">
      <header class="dialog-header">
        <div>
          <p class="eyebrow">NEW SESSION</p>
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
        <div class="workspace-controls">
          <span class="muted small">{{ items.length }} 个可用目录</span>
          <button class="outline" :disabled="busy || loading || !connected" @click="load">刷新目录</button>
        </div>
        <p v-if="!complete" class="muted small">目录超过读取预算，仅显示当前已获取的可用目录。</p>
        <p v-if="error || readError" class="error" role="alert">{{ error || readError }}</p>
        <p v-if="loading" class="muted">正在查找工作目录…</p>
        <p v-else-if="!items.length" class="muted">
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
        <p v-if="selected" class="muted small">将创建独立会话 ID，创建后进入聊天，可复制 ID 并从终端恢复。</p>
        <button
          class="primary"
          :disabled="
            busy || loading || !catalogValid || !connected || !filtered.some((i) => i.id === selected)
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
