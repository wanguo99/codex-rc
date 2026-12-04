<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { outstandingOperations, request, type ApiSchema } from './api'
import { queueRequest, type QueueCommand, type QueueSnapshot, type QueueItem } from './domain/queue'
const props = defineProps<{
  threadId: string
  connected: boolean
  canChange: boolean
  idle: boolean
  needsAttention?: boolean
  revision: number
  draft: string
  threadApiBase?: string
  mutate?: (path: string, body: Record<string, unknown>, method?: string) => Promise<void>
  externalBlocked?: boolean
  readQueue?: (signal: AbortSignal) => Promise<QueueSnapshot>
  applyQueue?: (command: QueueCommand) => Promise<void>
}>()
const emit = defineEmits<{ close: []; queued: [string]; copy: [string]; operations: [] }>()
const items = ref<QueueItem[]>([]),
  available = ref(false),
  loading = ref(false),
  busy = ref(false),
  error = ref(''),
  readError = ref(''),
  text = ref(props.draft),
  editId = ref<string | null>(null),
  snapshot = ref<string | null>(null),
  editSnapshot = ref<string | null>(null),
  drag = ref<{ id: string; snapshot: string | null } | null>(null)
const path = () => (props.threadApiBase ?? `/api/v1/threads/${encodeURIComponent(props.threadId)}`) + '/queue'
const write = (command: QueueCommand) => {
  if (props.applyQueue) return props.applyQueue(command)
  const { path: url, body, method } = queueRequest(path(), command)
  return props.mutate ? props.mutate(url, body, method) : request(url, body, method)
}
const unsettled = () =>
  !props.mutate &&
  !props.applyQueue &&
  outstandingOperations().some((o) => o.path === path() || o.path.startsWith(path() + '/'))
const blocked = ref(unsettled())
const canMutate = computed(
  () =>
    props.connected &&
    props.canChange &&
    available.value &&
    !!snapshot.value &&
    !loading.value &&
    !busy.value &&
    !blocked.value &&
    !props.externalBlocked,
)
const expected = (value: string | null) => {
  if (!value) throw new Error('队列状态已变化。')
  return { expectedSnapshot: value }
}
let timer: number | undefined,
  active = true
let readGeneration = 0,
  controller = new AbortController()
async function load(force = false) {
  if (!active || !props.connected || (loading.value && !force)) return
  if (busy.value && !force) return
  controller.abort()
  controller = new AbortController()
  const generation = ++readGeneration
  loading.value = true
  readError.value = ''
  try {
    const r = props.readQueue
      ? await props.readQueue(controller.signal)
      : await request<ApiSchema<'QueueResponse'>>(path(), undefined, 'GET', controller.signal)
    if (active && generation === readGeneration) {
      available.value = r.available
      items.value = r.items ?? []
      snapshot.value = r.snapshot ?? null
    }
  } catch (e) {
    if (active && generation === readGeneration) {
      available.value = false
      if (!controller.signal.aborted) readError.value = (e as Error).message
    }
  } finally {
    if (generation === readGeneration) loading.value = false
  }
}
async function submit() {
  if (!text.value.trim() || !canMutate.value) return
  busy.value = true
  error.value = ''
  try {
    await write(
      editId.value
        ? { kind: 'queue_update', itemId: editId.value, text: text.value, ...expected(editSnapshot.value) }
        : { kind: 'queue_add', text: text.value, ...expected(snapshot.value) },
    )
    if (!editId.value) emit('queued', text.value)
    text.value = ''
    editId.value = null
    await load(true)
  } catch (e) {
    error.value = (e as Error).message
    blocked.value = unsettled()
    if (!blocked.value) await load(true)
  } finally {
    busy.value = false
  }
}
function edit(item: QueueItem) {
  if (item.editable) {
    editId.value = item.id
    editSnapshot.value = snapshot.value
    text.value = item.text
  }
}
async function action(item: QueueItem, kind: 'delete' | 'start' | 'up' | 'down') {
  if (!canMutate.value) return
  if (kind === 'delete' && !window.confirm('移除这条尚未执行的队列消息？')) return
  if (kind === 'start' && !window.confirm('现在开始此队列任务？')) return
  busy.value = true
  error.value = ''
  try {
    if (kind === 'delete') await write({ kind: 'queue_delete', itemId: item.id, ...expected(snapshot.value) })
    else if (kind === 'start')
      await write({ kind: 'queue_start', itemId: item.id, ...expected(snapshot.value) })
    else {
      const order = items.value.map((x) => x.id),
        i = order.indexOf(item.id),
        j = i + (kind === 'up' ? -1 : 1)
      if (j < 0 || j >= order.length) return
      ;[order[i], order[j]] = [order[j], order[i]]
      await write({ kind: 'queue_reorder', order, ...expected(snapshot.value) })
    }
    await load(true)
  } catch (e) {
    error.value = (e as Error).message
    blocked.value = unsettled()
    if (!blocked.value) await load(true)
  } finally {
    busy.value = false
  }
}
onMounted(() => void load())
watch(
  () => [props.revision, props.connected],
  () => {
    clearTimeout(timer)
    if (!props.connected) {
      controller.abort()
      readGeneration++
      snapshot.value = null
      available.value = false
      loading.value = false
      return
    }
    timer = window.setTimeout(() => void load(), 250)
  },
)
onBeforeUnmount(() => {
  active = false
  controller.abort()
  clearTimeout(timer)
})
async function drop(target: QueueItem) {
  const source = drag.value
  drag.value = null
  if (!source || source.id === target.id || !canMutate.value) return
  const order = items.value.map((i) => i.id)
  const from = order.indexOf(source.id),
    to = order.indexOf(target.id)
  if (from < 0 || to < 0 || source.snapshot !== snapshot.value) {
    error.value = '队列已变化，请重新排序。'
    return
  }
  order.splice(from, 1)
  order.splice(to, 0, source.id)
  busy.value = true
  error.value = ''
  try {
    await write({ kind: 'queue_reorder', order, ...expected(source.snapshot) })
    await load(true)
  } catch (e) {
    error.value = (e as Error).message
    blocked.value = unsettled()
    if (!blocked.value) await load(true)
  } finally {
    busy.value = false
  }
}
function cancelEdit() {
  editId.value = null
  editSnapshot.value = null
  text.value = props.draft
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
        <p v-if="error || readError" class="error">{{ error || readError }}</p>
        <div v-if="blocked || externalBlocked" class="notice">
          存在待核对队列操作，不能重复提交。<button class="outline" @click="emit('operations')">
            查看操作记录
          </button>
        </div>
        <p class="muted small">
          共 {{ items.length }} 条 ·
          {{
            !connected
              ? '连接断开'
              : needsAttention
                ? '等待人工交互'
                : !idle
                  ? '当前会话尚未空闲'
                  : '可由你选择开始'
          }}
        </p>
        <button class="outline" :disabled="loading || !connected || busy" @click="load()">刷新队列</button>
        <p v-if="editId && editSnapshot !== snapshot" class="error">
          编辑期间原生队列已变化，请取消后重新选择该项目。
        </p>
        <p v-if="loading" class="muted">正在读取队列…</p>
        <p v-else-if="!available" class="muted">当前后台不支持队列或暂不可用。</p>
        <p v-else-if="!items.length" class="muted">暂无等待执行的消息。</p>
        <article
          v-for="(item, i) in items"
          :key="item.id"
          class="queue-item"
          :draggable="canMutate"
          @dragstart="drag = { id: item.id, snapshot }"
          @dragend="drag = null"
          @dragover.prevent
          @drop.prevent="drop(item)"
        >
          <div class="queue-number">{{ i + 1 }}</div>
          <div>
            <p>{{ item.text }}</p>
            <small v-if="!item.editable" class="muted">含附件或截断内容，请在原终端编辑。</small>
            <div class="queue-controls">
              <button class="outline" :disabled="!canMutate || i === 0" @click="action(item, 'up')">↑</button
              ><button
                class="outline"
                :disabled="!canMutate || i === items.length - 1"
                @click="action(item, 'down')"
              >
                ↓</button
              ><button class="outline" :disabled="!canMutate || !item.editable" @click="edit(item)">
                编辑</button
              ><button v-if="item.editable" class="outline" @click="emit('copy', item.text)">
                复制到草稿</button
              ><button class="outline" :disabled="!canMutate" @click="action(item, 'delete')">移除</button
              ><button class="outline" :disabled="!idle || !canMutate" @click="action(item, 'start')">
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
            ><button
              class="primary"
              :disabled="!canMutate || !text.trim() || (!!editId && editSnapshot !== snapshot)"
            >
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
