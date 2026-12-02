<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { request } from './api'
interface QueueItem {
  id: string
  text: string
  editable: boolean
  truncated: boolean
}
const props = defineProps<{
  threadId: string
  connected: boolean
  canChange: boolean
  idle: boolean
  revision: number
  draft: string
}>()
const emit = defineEmits<{ close: []; queued: [] }>()
const items = ref<QueueItem[]>([]),
  available = ref(false),
  loading = ref(false),
  busy = ref(false),
  error = ref(''),
  text = ref(props.draft),
  editId = ref<string | null>(null)
const path = () => `/api/v1/threads/${encodeURIComponent(props.threadId)}/queue`
let timer: number | undefined,
  active = true
async function load() {
  if (!active || loading.value) return
  loading.value = true
  try {
    const r = await request<{ available: boolean; items: QueueItem[] }>(path())
    if (active) {
      available.value = r.available
      items.value = r.items ?? []
    }
  } catch (e) {
    if (active) {
      available.value = false
      error.value = (e as Error).message
    }
  } finally {
    loading.value = false
  }
}
async function submit() {
  if (!text.value.trim() || busy.value || !available.value || !props.canChange) return
  busy.value = true
  error.value = ''
  try {
    await request(
      editId.value ? path() + '/' + encodeURIComponent(editId.value) : path(),
      { text: text.value },
      editId.value ? 'PATCH' : 'POST',
    )
    if (!editId.value) emit('queued')
    text.value = ''
    editId.value = null
    await load()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
function edit(item: QueueItem) {
  if (item.editable) {
    editId.value = item.id
    text.value = item.text
  }
}
async function action(item: QueueItem, kind: 'delete' | 'start' | 'up' | 'down') {
  if (busy.value || !props.canChange) return
  if (kind === 'delete' && !window.confirm('移除这条尚未执行的队列消息？')) return
  if (kind === 'start' && !window.confirm('现在开始此队列任务？')) return
  busy.value = true
  error.value = ''
  try {
    if (kind === 'delete') await request(path() + '/' + encodeURIComponent(item.id), {}, 'DELETE')
    else if (kind === 'start') await request(path() + '/start', { itemId: item.id })
    else {
      const order = items.value.map((x) => x.id),
        i = order.indexOf(item.id),
        j = i + (kind === 'up' ? -1 : 1)
      if (j < 0 || j >= order.length) return
      ;[order[i], order[j]] = [order[j], order[i]]
      await request(path() + '/reorder', { order })
    }
    await load()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
onMounted(load)
watch(
  () => props.revision,
  () => {
    clearTimeout(timer)
    timer = window.setTimeout(() => void load(), 250)
  },
)
onBeforeUnmount(() => {
  active = false
  clearTimeout(timer)
})
function cancelEdit() {
  editId.value = null
  text.value = ''
}
</script>
<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section class="dialog" role="dialog" aria-modal="true" aria-label="原生消息队列">
      <header class="dialog-header">
        <div>
          <p class="eyebrow">NATIVE QUEUE</p>
          <h2>待执行消息</h2>
          <p class="muted small">与 Codex 后台共享队列，不在浏览器自动发送。</p>
        </div>
        <button class="dialog-close icon-btn" aria-label="关闭队列" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body queue-body">
        <p v-if="error" class="error">{{ error }}</p>
        <p v-if="loading" class="muted">正在读取队列…</p>
        <p v-else-if="!available" class="muted">当前后台不支持队列或暂不可用。</p>
        <p v-else-if="!items.length" class="muted">暂无等待执行的消息。</p>
        <article v-for="(item, i) in items" :key="item.id" class="queue-item">
          <div class="queue-number">{{ i + 1 }}</div>
          <div>
            <p>{{ item.text }}</p>
            <small v-if="!item.editable" class="muted">含附件或截断内容，请在原终端编辑。</small>
            <div class="queue-controls">
              <button
                class="outline"
                :disabled="!connected || !canChange || busy || i === 0"
                @click="action(item, 'up')"
              >
                ↑</button
              ><button
                class="outline"
                :disabled="!connected || !canChange || busy || i === items.length - 1"
                @click="action(item, 'down')"
              >
                ↓</button
              ><button
                class="outline"
                :disabled="!connected || !canChange || busy || !item.editable"
                @click="edit(item)"
              >
                编辑</button
              ><button
                class="outline"
                :disabled="!connected || !canChange || busy"
                @click="action(item, 'delete')"
              >
                移除</button
              ><button
                class="outline"
                :disabled="!idle || !connected || !canChange || busy"
                @click="action(item, 'start')"
              >
                开始
              </button>
            </div>
          </div>
        </article>
        <form v-if="available && canChange" @submit.prevent="submit" class="queue-form">
          <label
            >{{ editId ? '编辑队列消息' : '追加待执行消息'
            }}<textarea v-model="text" maxlength="16000" rows="4" />
          </label>
          <div class="queue-controls">
            <button v-if="editId" type="button" class="outline" @click="cancelEdit">取消编辑</button
            ><button class="primary" :disabled="busy || !connected || !text.trim()">
              {{ editId ? '保存修改' : '加入队列' }}
            </button>
          </div>
        </form>
      </div>
    </section>
  </div>
</template>
<style scoped>
.queue-body {
  display: grid;
  gap: 12px;
}
.queue-item {
  display: grid;
  grid-template-columns: 28px 1fr;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
}
.queue-number {
  color: var(--muted);
  font-weight: 600;
}
.queue-item p {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  margin: 0 0 8px;
}
.queue-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.queue-form {
  display: grid;
  gap: 10px;
}
.queue-form label {
  display: grid;
  gap: 8px;
}
.queue-form textarea {
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel);
  color: var(--text);
}
</style>
