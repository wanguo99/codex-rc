<script setup lang="ts">
import { connectionText } from '../../connectionText'
import { isLifecycleBatch } from '../../domain/sessionSelection'
import { lifecycleBatchLabels, batchResultLabels, type useSessionBatch } from './useSessionBatch'

const props = defineProps<{
  controller: ReturnType<typeof useSessionBatch>
  archived: boolean
  manageThreads: boolean
  deleteThreads: boolean
  temporaryNotice: string
}>()
const emit = defineEmits<{ check: [key: string] }>()
const {
  batch,
  batchAction,
  batchBusy,
  batchRows,
  batchPanels,
  cannotCommitBatch,
  selectableBatch,
  selectBatchRows,
  commitBatch,
} = props.controller
</script>

<template>
  <div class="session-filters">
    <select v-model="batchAction" aria-label="批量操作" :disabled="batchBusy">
      <option v-if="manageThreads && !archived" value="archive">归档</option>
      <option v-if="manageThreads && archived" value="unarchive">恢复归档</option>
      <option v-if="deleteThreads" value="delete">永久删除</option>
      <option value="pin">置顶</option>
      <option value="unpin">取消置顶</option>
      <option value="seen">标记已读</option>
    </select>
    <button
      class="outline"
      :class="{ 'danger-text': batchAction === 'delete' }"
      :disabled="cannotCommitBatch"
      @click="commitBatch"
    >
      {{
        isLifecycleBatch(batchAction)
          ? `确认${lifecycleBatchLabels[batchAction]} ${batchRows.length} 项`
          : `确认（${batchRows.length}）`
      }}
    </button>
    <button class="outline" :disabled="batchBusy || !selectableBatch.length" @click="selectBatchRows">
      全选
    </button>
    <button class="outline" :disabled="batchBusy || !batchRows.length" @click="batch.clear()">清空</button>
    <p v-if="batchAction === 'delete'" class="muted small reader-batch-wide">
      永久删除会话及其派生会话历史，操作不可撤销。
    </p>
    <p v-if="!isLifecycleBatch(batchAction) && temporaryNotice" class="muted small reader-batch-wide">
      {{ temporaryNotice }}
    </p>
    <p v-if="batchBusy" class="muted small reader-batch-wide" role="status">正在处理所选会话…</p>
  </div>
  <section
    v-for="receipt in batchPanels"
    :key="receipt.key"
    role="region"
    aria-label="批量操作结果"
    class="reader-batch-results"
  >
    <strong>批量操作结果</strong>
    <code>{{ receipt.batchId }}</code>
    <p v-if="!receipt.unverifiable" role="status">
      已确认 {{ receipt.confirmed }} · 已拒绝 {{ receipt.rejected }} · 已跳过 {{ receipt.skipped }} · 待核对
      {{ receipt.waiting }}<span v-if="receipt.reviewed"> · 已人工核对 {{ receipt.reviewed }}</span>
    </p>
    <button
      v-if="receipt.waiting"
      class="outline"
      :disabled="batchBusy || receipt.checking"
      @click="emit('check', receipt.key)"
    >
      核对批次
    </button>
    <p v-if="receipt.error" role="alert" class="error">{{ receipt.error }}</p>
    <ul v-if="!receipt.unverifiable">
      <li v-for="item in receipt.items" :key="item.threadId">
        {{ item.title }} · {{ batchResultLabels[item.state] }}
        <span v-if="item.reviewed"> · 已人工核对</span>
        <code
          v-if="
            !item.reviewed &&
            ['unknown', 'pending', 'submitting', 'awaiting_confirmation'].includes(item.state)
          "
          >{{ item.id }}</code
        >
        <small v-if="item.message" class="muted">{{ connectionText(item.message) }}</small>
      </li>
    </ul>
  </section>
</template>
<style scoped>
.reader-batch-wide {
  grid-column: 1 / -1;
}
.reader-batch-results {
  padding: 8px 0;
  max-height: min(35vh, 240px);
  overflow: auto;
  overflow-wrap: anywhere;
}
.reader-batch-results code {
  display: block;
  overflow-wrap: anywhere;
  user-select: all;
}
.reader-batch-results small {
  display: block;
}
</style>
