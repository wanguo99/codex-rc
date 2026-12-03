<script setup lang="ts">
import { useDialogFocus } from './dialogFocus'
const { dialog, trap } = useDialogFocus()
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { request } from './api'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Operation = Schema<'OperationView'>
const props = defineProps<{ initialTarget?: string }>()
const emit = defineEmits<{ close: [] }>()
const targets = ref<Schema<'TargetView'>[]>([])
const targetId = ref(props.initialTarget ?? ''),
  state = ref(''),
  rows = ref<Operation[]>([])
const cursor = ref<string | null>(null),
  loading = ref(false),
  busy = ref(false),
  error = ref('')
const base = computed(() => '/api/v2/targets/' + encodeURIComponent(targetId.value))
let ctl: AbortController | undefined
async function load(more = false) {
  if (!targetId.value || (more && (!cursor.value || loading.value))) return
  ctl?.abort()
  const requestScope = (ctl = new AbortController())
  const target = targetId.value
  loading.value = true
  error.value = ''
  if (!more) {
    rows.value = []
    cursor.value = null
  }
  try {
    const query = new URLSearchParams({
      ...(state.value ? { state: state.value } : {}),
      ...(more && cursor.value ? { cursor: cursor.value } : {}),
    })
    const result = await request<Schema<'OperationHistory'>>(
      base.value + '/operation-history?' + query,
      undefined,
      'GET',
      requestScope.signal,
    )
    if (
      requestScope.signal.aborted ||
      targetId.value !== target ||
      result.items.some((r) => r.targetId !== target)
    )
      return
    rows.value = more
      ? [
          ...rows.value,
          ...result.items.filter((r) => !rows.value.some((o) => o.operationId === r.operationId)),
        ]
      : result.items
    cursor.value = result.nextCursor ?? null
  } catch (e) {
    if (!requestScope.signal.aborted) error.value = e instanceof Error ? e.message : '操作记录暂不可用。'
  } finally {
    if (!requestScope.signal.aborted) loading.value = false
  }
}
async function start() {
  try {
    const result = await request<{ items: Schema<'TargetView'>[] }>('/api/v2/targets')
    targets.value = result.items.filter((t) => t.manageable)
    if (!targets.value.some((t) => t.id === targetId.value))
      targetId.value = targets.value.length === 1 ? targets.value[0].id : ''
    await load()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '环境列表暂不可用。'
  }
}
async function review(op: Operation) {
  if (busy.value || op.targetId !== targetId.value || !window.confirm('确认已在原终端核对该操作实际结果？'))
    return
  busy.value = true
  error.value = ''
  try {
    const result = await request<Operation>(
      base.value + '/operations/' + encodeURIComponent(op.operationId) + '/review',
      {},
    )
    if (result.targetId === targetId.value && result.operationId === op.operationId)
      rows.value = rows.value.map((r) => (r.operationId === op.operationId ? result : r))
  } catch (e) {
    error.value = e instanceof Error ? e.message : '核对失败。'
  } finally {
    busy.value = false
  }
}
watch([targetId, state], () => void load())
onMounted(() => void start())
onBeforeUnmount(() => ctl?.abort())
</script>
<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section
      class="dialog central-operation-history"
      ref="dialog"
      @keydown="trap"
      role="dialog"
      aria-modal="true"
      aria-label="目标操作记录"
      @keydown.esc="!busy && emit('close')"
    >
      <header class="dialog-header">
        <h2>目标操作记录</h2>
        <button
          class="dialog-close icon-btn"
          aria-label="关闭操作查询"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body">
        <label
          >运行环境<select v-model="targetId" :disabled="busy">
            <option value="">选择环境（支持离线）</option>
            <option v-for="target in targets" :key="target.id" :value="target.id">{{ target.label }}</option>
          </select></label
        >
        <label
          >操作状态<select v-model="state" :disabled="busy">
            <option value="">全部</option>
            <option value="unknown">结果未知</option>
            <option value="confirmed">已确认</option>
            <option value="rejected">已拒绝</option>
            <option value="awaiting_confirmation">等待确认</option>
            <option value="submitting">提交中</option>
          </select></label
        >
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="outline" :disabled="!targetId || loading || busy" @click="load()">刷新记录</button>
        <div v-for="op in rows" :key="op.operationId" class="operation-history-row">
          <strong
            >{{
              {
                create: '创建',
                rename: '重命名',
                archive: '归档',
                unarchive: '恢复归档',
                delete: '删除',
                resume: '恢复',
                message: '发送',
                interrupt: '中断',
                interaction: '交互',
                settings: '模型',
                permissions: '权限',
                queue_add: '添加队列',
                queue_update: '编辑队列',
                queue_delete: '移除队列',
                queue_reorder: '排序队列',
                queue_start: '开始队列',
              }[op.action]
            }}
            ·
            {{
              {
                confirmed: '已确认',
                rejected: '已拒绝',
                unknown: '结果未知',
                submitting: '提交中',
                awaiting_confirmation: '等待确认',
              }[op.state]
            }}</strong
          >
          <small
            >{{ new Date(op.updatedAt * 1000).toLocaleString() }} · {{ op.threadId ?? '环境级操作' }}</small
          >
          <small class="mono muted">{{ op.operationId }}</small>
          <button
            v-if="op.state === 'unknown' && !op.reviewed"
            class="outline"
            :disabled="busy"
            @click="review(op)"
          >
            已核对</button
          ><small v-else-if="op.reviewed" class="muted">已人工核对</small>
        </div>
        <p v-if="!rows.length && !loading" class="muted">暂无记录。</p>
        <button v-if="cursor" class="outline" :disabled="loading || busy" @click="load(true)">
          加载更多记录
        </button>
      </div>
      <footer class="dialog-footer">
        <button class="outline" :disabled="busy" @click="emit('close')">关闭</button>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.central-operation-history .dialog-body {
  display: grid;
  gap: 8px;
}
.central-operation-history select {
  display: block;
  width: 100%;
  max-width: 100%;
  font-size: 16px;
}
.operation-history-row {
  display: grid;
  gap: 4px;
  border-bottom: 1px solid var(--border);
  padding: 8px 0;
  overflow-wrap: anywhere;
}
</style>
