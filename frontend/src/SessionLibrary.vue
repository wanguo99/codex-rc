<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ThreadSummary } from './types'
import type { SessionTag } from './sessionTags'
import { MAX_BATCH, isLifecycleBatch, type BatchAction } from './sessionSelection'
import { lifecycleEligible, type BatchResult } from './threadLifecycle'
const props = defineProps<{
  threads: ThreadSummary[]
  tags: SessionTag[]
  scope: string
  restricted: boolean
  archived: boolean
  connected: boolean
  canDelete: boolean
  busy: boolean
  results: BatchResult[]
  error: string
}>()
const emit = defineEmits<{ close: []; apply: [ids: string[], action: BatchAction, tagId: string] }>()
const chosen = ref<string[]>([]),
  query = ref(''),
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
const filtered = computed(() =>
  props.threads.filter((t) =>
    (t.title + ' ' + t.cwd + ' ' + t.id).toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase()),
  ),
)
function eligible(thread: ThreadSummary) {
  return !isLifecycleBatch(action.value) || lifecycleEligible(thread, action.value, props.archived)
}
const selectable = computed(() => filtered.value.filter(eligible))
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
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section class="dialog session-library" role="dialog" aria-modal="true" aria-label="批量管理会话">
      <header class="dialog-header">
        <div>
          <h2>批量管理会话</h2>
          <p class="muted small">{{ scope }}{{ restricted ? ' · 受限范围' : '' }}</p>
        </div>
        <button
          class="dialog-close icon-btn"
          aria-label="关闭批量管理"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body">
        <div class="library-controls">
          <input
            v-model="query"
            aria-label="筛选管理会话"
            placeholder="标题、工作目录、ID"
            :disabled="busy"
          />
        </div>
        <div class="library-controls">
          <button
            class="outline"
            :disabled="busy || !selectable.length"
            @click="chosen = selectable.slice(0, MAX_BATCH).map((t) => t.id)"
          >
            选择当前可操作会话（最多 100）
          </button>
          <button class="outline" :disabled="busy" @click="chosen = []">清空选择</button>
          <span class="muted small" role="status">已选 {{ chosen.length }} / {{ selectable.length }}</span>
        </div>
        <div class="library-rows">
          <label v-for="t in filtered" :key="t.id" class="library-row" :class="{ unavailable: !eligible(t) }">
            <input
              type="checkbox"
              v-model="chosen"
              :value="t.id"
              :disabled="busy || !eligible(t) || (chosen.length >= MAX_BATCH && !chosen.includes(t.id))"
            />
            <span
              ><b>{{ t.title }}</b
              ><small>{{ t.cwd }} · {{ t.status }}{{ !eligible(t) ? ' · 当前不可操作' : '' }}</small></span
            >
            <span v-if="t.needsAttention" class="red-dot" aria-label="等待交互"></span>
          </label>
          <p v-if="!filtered.length" class="muted">当前视图无会话。</p>
        </div>
        <template v-if="action === 'delete'">
          <p class="error small">
            永久删除所选会话及其派生会话历史，不可撤销，不回滚项目文件。后台逐个检查状态、权限和派生会话；可能部分成功，结果未知时停止。
          </p>
        </template>
        <p v-else-if="destructive" class="muted small">
          归档可恢复，不会中断正在执行的任务。每个会话独立检查和确认。
        </p>
        <p v-else class="muted small">仅调整列表偏好，不改变任务状态；待处理红点不受影响。</p>
        <div v-if="tagging" class="library-controls">
          <select v-model="tagId" aria-label="批量标签" :disabled="busy">
            <option value="">选择标签</option>
            <option v-for="tag in tags" :key="tag.id" :value="tag.id">{{ tag.label }}</option>
          </select>
          <small v-if="!tags.length" class="muted">请先创建标签。</small>
        </div>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <section v-if="results.length" class="batch-results" aria-label="批量操作结果">
          <strong role="status"
            >已确认 {{ results.filter((r) => r.state === 'confirmed').length }} /
            {{ results.length }} 项</strong
          >
          <div v-for="result in results" :key="result.id" class="batch-result">
            <b>{{ result.title }} · {{ stateLabel[result.state] }}</b>
            <small v-if="result.message" class="muted">{{ result.message }}</small>
          </div>
        </section>
      </div>
      <footer class="dialog-footer batch-action-row">
        <select v-model="action" aria-label="批量操作" :disabled="busy">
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
      </footer>
    </section>
  </div>
</template>
<style scoped>
.library-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin: 8px 0;
}
.library-controls input {
  flex: 1;
  width: 100%;
  min-width: 0;
  min-height: 32px;
  margin: 0;
  border-radius: 7px;
  border: 1px solid var(--border);
  padding: 4px 9px;
}
.library-rows,
.batch-results {
  max-height: 32vh;
  overflow: auto;
}
.library-row {
  display: flex;
  align-items: center;
  gap: 8px;
  border-bottom: 1px solid var(--border);
  padding: 9px 3px;
  overflow-wrap: anywhere;
}
.library-row.unavailable {
  color: var(--muted);
}
.library-row span:not(.red-dot) {
  flex: 1;
  min-width: 0;
  display: grid;
}
.library-row small {
  color: var(--muted);
}
.batch-results {
  margin-top: 12px;
  padding-top: 8px;
  border-top: 1px solid var(--border);
}
.batch-result {
  display: grid;
  gap: 4px;
  font-size: 12px;
  overflow-wrap: anywhere;
  padding: 5px 0;
}
</style>
