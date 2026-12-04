<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ThreadSummary } from './types'
import type { SessionTag } from './sessionTags'
import { MAX_BATCH, isLifecycleBatch, type BatchAction } from './sessionSelection'
import { lifecycleEligible, type BatchResult } from './threadLifecycle'
const props = defineProps<{
  threads: ThreadSummary[]
  tags: SessionTag[]
  archived: boolean
  connected: boolean
  canDelete: boolean
  busy: boolean
  results: BatchResult[]
  error: string
}>()
const emit = defineEmits<{ apply: [ids: string[], action: BatchAction, tagId: string] }>()
const chosen = ref<string[]>([]),
  action = ref<BatchAction>(props.canDelete ? 'delete' : 'pin'),
  tagId = ref('')
const tagging = computed(() => action.value === 'tag-add' || action.value === 'tag-remove')
watch(
  () => props.tags,
  (tags) => {
    if (tagId.value && !tags.some((t) => t.id === tagId.value)) tagId.value = ''
  },
)
const destructive = computed(() => isLifecycleBatch(action.value))
const labels = computed(() => [
  { id: 'tag-add', label: '添加标签' },
  { id: 'tag-remove', label: '移除标签' },
  { id: 'pin', label: '置顶' },
  { id: 'unpin', label: '取消置顶' },
  { id: 'seen', label: '标记已读' },
  props.archived ? { id: 'unarchive', label: '取消归档' } : { id: 'archive', label: '归档' },
  ...(props.canDelete ? [{ id: 'delete', label: '永久删除' }] : []),
])
function eligible(thread: ThreadSummary) {
  return !isLifecycleBatch(action.value) || lifecycleEligible(thread, action.value, props.archived)
}
const selectable = computed(() => props.threads.filter(eligible))
const completed = computed(() => !props.busy && props.results.length > 0)
const selectedIds = computed(() => new Set(chosen.value))
const eligibleIds = computed(() => new Set(selectable.value.map((thread) => thread.id)))
function rowChecked(id: string) {
  return selectedIds.value.has(id)
}
function rowDisabled(id: string) {
  return (
    props.busy ||
    completed.value ||
    !eligibleIds.value.has(id) ||
    (!rowChecked(id) && chosen.value.length >= MAX_BATCH)
  )
}
function toggleRow(id: string, checked: boolean) {
  if (rowDisabled(id)) return
  chosen.value = checked ? [...new Set([...chosen.value, id])] : chosen.value.filter((value) => value !== id)
}
defineExpose({ rowChecked, rowDisabled, toggleRow })

watch(selectable, (list) => {
  if (props.busy) return
  const ids = new Set(list.map((t) => t.id))
  const remaining = chosen.value.filter((id) => ids.has(id))
  // Preserve the selection when only directory metadata has refreshed.
  if (remaining.length !== chosen.value.length) chosen.value = remaining
})
watch(
  () => props.busy,
  (busy) => {
    if (!busy && props.results.length) {
      chosen.value = []
    }
  },
)
const canApply = computed(
  () =>
    !props.busy &&
    !completed.value &&
    chosen.value.length > 0 &&
    (!destructive.value || props.connected) &&
    (!tagging.value || props.tags.some((tag) => tag.id === tagId.value)) &&
    (action.value !== 'delete' || props.canDelete) &&
    chosen.value.every((id) => selectable.value.some((t) => t.id === id)),
)
const stateLabel = { confirmed: '已确认', rejected: '未执行', unknown: '结果未知', skipped: '已跳过' }
function apply() {
  if (canApply.value) emit('apply', [...chosen.value], action.value, tagId.value)
}
</script>
<template>
  <section class="inline-batch-toolbar session-library" role="region" aria-label="批量管理会话">
    <div class="batch-action-row">
      <select v-model="action" aria-label="批量操作" :disabled="busy || completed">
        <option v-for="item in labels" :key="item.id" :value="item.id">{{ item.label }}</option>
      </select>
      <button
        type="button"
        :class="action === 'delete' ? 'batch-delete-button' : 'primary'"
        :aria-label="
          busy
            ? '处理中'
            : action === 'delete'
              ? '确认删除 ' + chosen.length + ' 个会话'
              : '确认' + labels.find((a) => a.id === action)?.label + ' ' + chosen.length + ' 个会话'
        "
        :disabled="!canApply"
        @click="apply"
      >
        {{ busy ? '处理中…' : '确认' }}
      </button>
    </div>
    <select v-if="tagging" v-model="tagId" aria-label="批量标签" :disabled="busy || completed">
      <option value="">选择标签</option>
      <option v-for="tag in tags" :key="tag.id" :value="tag.id">{{ tag.label }}</option>
    </select>
    <div class="batch-selection-row">
      <button
        class="outline"
        aria-label="选择当前可操作会话（最多 100）"
        :disabled="busy || completed || !selectable.length"
        @click="chosen = selectable.slice(0, MAX_BATCH).map((t) => t.id)"
      >
        全选
      </button>
      <button
        class="outline"
        aria-label="清空选择"
        :disabled="busy || completed || !chosen.length"
        @click="chosen = []"
      >
        清空
      </button>
      <span class="muted small" role="status">已选 {{ chosen.length }} / {{ selectable.length }}</span>
    </div>
    <p v-if="action === 'delete'" class="danger-text batch-warning">
      永久删除会话及派生历史，不可撤销、不回滚项目文件。后台逐项校验，结果未知时停止。
    </p>
    <p v-else-if="destructive" class="muted batch-warning">仅处理符合条件的会话，不中断正在执行的任务。</p>
    <p v-else-if="tagging && !tags.length" class="muted batch-warning">请先创建标签。</p>
    <p v-if="error" class="error small" role="alert">{{ error }}</p>
    <section v-if="results.length" class="batch-results" aria-label="批量操作结果">
      <strong role="status"
        >已确认 {{ results.filter((r) => r.state === 'confirmed').length }} / {{ results.length }} 项</strong
      >
      <div class="batch-result-list">
        <div v-for="result in results" :key="result.id" class="batch-result">
          <b>{{ result.title }} · {{ stateLabel[result.state] }}</b>
          <small v-if="result.message" class="muted">{{ result.message }}</small>
        </div>
      </div>
    </section>
  </section>
</template>
