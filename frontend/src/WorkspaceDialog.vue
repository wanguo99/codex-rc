<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { request } from './api'
interface Workspace {
  id: string
  name: string
  cwd: string
}
const props = defineProps<{ connected: boolean }>()
const emit = defineEmits<{ close: []; created: [string | null] }>()
const items = ref<Workspace[]>([]),
  selected = ref(''),
  loading = ref(true),
  busy = ref(false),
  error = ref(''),
  query = ref('')
const filtered = computed(() =>
  items.value.filter((i) => (i.name + ' ' + i.cwd).toLowerCase().includes(query.value.trim().toLowerCase())),
)
async function load() {
  try {
    const result = await request<{ items: Workspace[] }>('/api/v1/workspaces')
    items.value = result.items ?? []
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}
async function create() {
  if (
    !selected.value ||
    busy.value ||
    !props.connected ||
    !filtered.value.some((i) => i.id === selected.value)
  )
    return
  busy.value = true
  error.value = ''
  try {
    const r = await request<{ resourceId?: string }>('/api/v1/threads', { workspaceId: selected.value })
    emit('created', r.resourceId ?? null)
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
onMounted(load)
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
        <p v-if="error" class="error">{{ error }}</p>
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
          :disabled="busy || !connected || !filtered.some((i) => i.id === selected)"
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
