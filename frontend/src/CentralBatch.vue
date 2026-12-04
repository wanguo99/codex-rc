<script setup lang="ts">
import { useDialogFocus } from './dialogFocus'
const { dialog, trap } = useDialogFocus()
import { computed, ref, watch } from 'vue'
import { opaqueId, request } from './api'
import type { SessionTag } from './sessionTags'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Row = { target: string; label: string; epoch: string; thread: Schema<'ThreadSummary'> }
type Target = { id: string; label: string; epoch: string }
type PreferenceAction = 'tag-add' | 'tag-remove' | 'pin' | 'unpin' | 'read'
type LifecycleAction = 'archive' | 'unarchive' | 'delete'
const props = defineProps<{
  targets: Target[]
  rows: Row[]
  initialTarget: string
  archived: boolean
  tagsFor: (target: Target) => SessionTag[]
  applyPreference: (
    target: string,
    epoch: string,
    ids: string[],
    action: PreferenceAction,
    tagId: string,
  ) => Promise<boolean>
}>()
const emit = defineEmits<{ close: []; changed: []; history: [target: string] }>()
const targetId = ref(props.initialTarget || (props.targets.length === 1 ? props.targets[0].id : ''))
const target = computed(() => props.targets.find((t) => t.id === targetId.value))
const rows = computed(() =>
  props.rows.filter((r) => r.target === targetId.value && r.epoch === target.value?.epoch),
)
const action = ref<LifecycleAction | PreferenceAction>('delete')
const chosen = ref<string[]>([])
const tagId = ref('')
const tagging = computed(() => action.value === 'tag-add' || action.value === 'tag-remove')
const tags = computed(() => (target.value ? props.tagsFor(target.value) : []))
watch(tags, (list) => {
  if (tagId.value && !list.some((t) => t.id === tagId.value)) tagId.value = ''
})
const busy = ref(false),
  submitted = ref(false),
  error = ref('')
const result = ref<Schema<'BatchResultItem'>[]>([])
const labels = {
  archive: '归档',
  unarchive: '恢复归档',
  delete: '永久删除',
  'tag-add': '添加标签',
  'tag-remove': '移除标签',
  pin: '置顶',
  unpin: '取消置顶',
  read: '标记已读',
}
function preferenceAction(value: LifecycleAction | PreferenceAction): value is PreferenceAction {
  return !['archive', 'unarchive', 'delete'].includes(value)
}
const allowed = (row: Row) =>
  (preferenceAction(action.value) ? action.value !== 'read' || !!row.thread.lastAgentVersion : false) ||
  action.value === 'unarchive' ||
  (!preferenceAction(action.value) &&
    !(row.thread.needsAttention || row.thread.pendingUncertain || row.thread.status === 'active'))
const eligible = computed(() => rows.value.filter(allowed))
const allSelected = computed(
  () =>
    eligible.value.length > 0 &&
    eligible.value.length <= 20 &&
    eligible.value.every((r) => chosen.value.includes(r.thread.id)),
)
function selectAll() {
  chosen.value = allSelected.value ? [] : eligible.value.slice(0, 20).map((r) => r.thread.id)
}
watch(targetId, () => {
  tagId.value = ''
  chosen.value = []
  result.value = []
  error.value = ''
  submitted.value = false
})
// Changing the action after selecting sessions retains only still-eligible rows.
// Changing the environment still clears the entire selection.
watch(eligible, (list) => {
  if (busy.value || submitted.value) return
  const ids = new Set(list.map((row) => row.thread.id))
  const remaining = chosen.value.filter((id) => ids.has(id))
  if (remaining.length !== chosen.value.length) chosen.value = remaining
})
watch(
  () => target.value?.epoch,
  () => {
    if (!busy.value && !submitted.value) chosen.value = []
  },
)
async function submit() {
  const selected = target.value
  if (
    !selected ||
    busy.value ||
    submitted.value ||
    !chosen.value.length ||
    chosen.value.length > 20 ||
    (tagging.value && !tags.value.some((t) => t.id === tagId.value))
  )
    return
  const ids = chosen.value.filter((id) => eligible.value.some((r) => r.thread.id === id))
  if (ids.length !== chosen.value.length) {
    error.value = '部分会话状态已变化，请重新选择。'
    return
  }
  const items = ids.map((threadId) => ({ threadId, operationId: opaqueId(), archived: props.archived }))
  submitted.value = true
  busy.value = true
  error.value = ''
  result.value = items.map((i) => ({ ...i, state: 'submitting' }))
  try {
    if (preferenceAction(action.value)) {
      const ok = await props.applyPreference(selected.id, selected.epoch, ids, action.value, tagId.value)
      result.value = items.map((i) => ({ ...i, state: ok ? 'confirmed' : 'unknown' }))
      if (!ok) error.value = '偏好未确认，请刷新列表核对。'
      else emit('changed')
      return
    }
    const r = await request<Schema<'BatchResult'>>(
      '/api/v2/targets/' + encodeURIComponent(selected.id) + '/batch',
      { connectionEpoch: selected.epoch, action: action.value, confirmed: true, items },
    )
    if (
      r.targetId !== selected.id ||
      r.epoch !== selected.epoch ||
      r.items.length !== items.length ||
      r.items.some(
        (item, index) =>
          item.threadId !== items[index].threadId ||
          item.operationId.replaceAll('-', '') !== items[index].operationId.replaceAll('-', ''),
      )
    )
      throw new Error('批量结果范围不匹配，需核对操作记录。')
    result.value = r.items
    emit('changed')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '批量结果尚未确认。'
    result.value = result.value.map((i) => ({ ...i, state: 'unknown' }))
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section
      class="dialog central-batch"
      ref="dialog"
      @keydown="trap"
      role="dialog"
      aria-modal="true"
      aria-label="批量管理"
      @keydown.esc="!busy && emit('close')"
    >
      <header class="dialog-header">
        <h2>批量管理</h2>
        <button
          class="dialog-close icon-btn"
          :disabled="busy"
          aria-label="关闭批量管理"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body">
        <label
          >运行环境<select v-model="targetId" :disabled="busy || submitted">
            <option value="">选择一个环境</option>
            <option v-for="t in targets" :key="t.id" :value="t.id">{{ t.label }}</option>
          </select></label
        >
        <p class="small muted">
          仅当前环境及筛选中已读取的会话，每批最多 20 项；任何未知结果均停止后续操作。
        </p>
        <template v-if="!submitted">
          <button class="outline" :disabled="!eligible.length" @click="selectAll">
            {{ allSelected ? '取消全选' : '选择可用项目（最多 20 项）' }}
          </button>
          <label v-for="row in rows" :key="row.thread.id" class="batch-row"
            ><input
              type="checkbox"
              v-model="chosen"
              :value="row.thread.id"
              :disabled="!allowed(row) || (!chosen.includes(row.thread.id) && chosen.length >= 20)"
            /><span
              >{{ row.thread.title
              }}<small v-if="!allowed(row)" class="muted"> · 活动/待交互，不可移除</small></span
            ></label
          >
          <label v-if="tagging"
            >标签<select v-model="tagId" aria-label="批量标签" :disabled="busy">
              <option value="">选择标签</option>
              <option v-for="tag in tags" :key="tag.id" :value="tag.id">{{ tag.label }}</option>
            </select></label
          >
          <p class="muted small">
            已选择 {{ chosen.length }} 个会话。<span v-if="action === 'delete'" class="danger-text"
              >永久删除后无法恢复。</span
            >
          </p>
        </template>
        <template v-else>
          <p v-if="error" class="error" role="alert">{{ error }} 请在操作记录核对，不要自动重试。</p>
          <div v-for="item in result" :key="item.operationId" class="batch-result">
            <span>{{ rows.find((r) => r.thread.id === item.threadId)?.thread.title ?? item.threadId }}</span>
            <strong>{{
              {
                confirmed: '已确认',
                rejected: '未执行',
                unknown: '结果未知',
                submitting: '提交中',
                awaiting_confirmation: '等待确认',
                skipped: '已跳过',
              }[item.state]
            }}</strong>
          </div>
          <button
            v-if="!preferenceAction(action)"
            class="outline"
            :disabled="busy"
            @click="emit('history', targetId)"
          >
            查看操作记录
          </button>
        </template>
      </div>
      <footer class="dialog-footer batch-action-row">
        <template v-if="!submitted">
          <select v-model="action" aria-label="批量操作" :disabled="busy">
            <option v-if="!archived" value="archive">归档</option>
            <option v-else value="unarchive">恢复归档</option>
            <option value="delete">永久删除</option>
            <option value="tag-add">添加标签</option>
            <option value="tag-remove">移除标签</option>
            <option value="pin">置顶</option>
            <option value="unpin">取消置顶</option>
            <option value="read">标记已读</option>
          </select>
          <button
            type="button"
            :class="action === 'delete' ? 'batch-delete-button' : 'primary'"
            :aria-label="'确认' + labels[action] + ' ' + chosen.length + ' 项'"
            :disabled="!target || !chosen.length || busy || (tagging && !tags.some((t) => t.id === tagId))"
            @click="submit"
          >
            确认
          </button>
        </template>
        <button v-else class="outline" :disabled="busy" @click="emit('close')">关闭</button>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.central-batch .dialog-body {
  display: grid;
  gap: 8px;
}
.central-batch select {
  display: block;
  width: 100%;
  max-width: 100%;
  font-size: 16px;
}
.batch-row,
.batch-result {
  display: flex;
  gap: 7px;
  align-items: center;
  overflow-wrap: anywhere;
}
.batch-result {
  justify-content: space-between;
}
.batch-result strong {
  flex: none;
  font-size: 12px;
}
</style>
