<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { outstandingOperations, releaseOperation, request, type ApiSchema } from './api'
const emit = defineEmits<{ close: [] }>()
const rows = ref<{ path: string; id: string; state: string }[]>([]),
  error = ref('')
let readController = new AbortController()
onBeforeUnmount(() => readController.abort())
async function load() {
  readController.abort()
  const controller = new AbortController()
  readController = controller
  const pending = outstandingOperations()
  rows.value = pending.map((row) => ({ ...row, state: 'checking' }))
  const result = await Promise.all(
    pending.map(async (row) => {
      try {
        const value = await request<ApiSchema<'OperationStatus'>>(
          `/api/v1/operations/${encodeURIComponent(row.id)}`,
          undefined,
          'GET',
          controller.signal,
        )
        return { ...row, state: value.state }
      } catch {
        return { ...row, state: 'unavailable' }
      }
    }),
  )
  if (!controller.signal.aborted) rows.value = result
}
function release(row: (typeof rows.value)[number]) {
  if (
    !['confirmed', 'rejected'].includes(row.state) &&
    !window.confirm(
      '只有在原终端核对后才能解除本机阻止。此操作不会再次提交，也不会把后台未知结果改为成功。确认已核对？',
    )
  )
    return
  releaseOperation(row.path, row.id)
  void load()
}
onMounted(load)
</script>
<template>
  <div class="modal-scrim" @click.self="emit('close')">
    <section class="dialog" role="dialog" aria-modal="true" aria-label="操作记录">
      <header class="dialog-header">
        <div>
          <p class="eyebrow">OPERATIONS</p>
          <h2>待核对操作</h2>
        </div>
        <button class="dialog-close icon-btn" aria-label="关闭操作记录" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body">
        <p class="muted">仅显示此浏览器尚未确定结果的操作，不会自动重发。可查询后台状态或在原终端核对。</p>
        <p v-if="error" class="error">{{ error }}</p>
        <p v-if="!rows.length" class="muted">暂无待核对操作。</p>
        <div v-for="row in rows" :key="row.id" class="operation-row">
          <code>{{ row.id }}</code><small>{{ row.state }}</small
          ><button class="outline" @click="release(row)">已核对，解除本机阻止</button>
        </div>
        <button class="outline" @click="load">刷新结果</button>
      </div>
    </section>
  </div>
</template>
<style scoped>
.operation-row {
  display: grid;
  gap: 8px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}
</style>
