<script setup lang="ts">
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
  connected: boolean
  tagsFor: (target: Target) => SessionTag[]
  applyPreference: (
    target: string,
    epoch: string,
    ids: string[],
    action: PreferenceAction,
    tagId: string,
  ) => Promise<boolean>
}>()
const emit = defineEmits<{ changed: []; history: [target: string] }>()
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
function rowChecked(row: Row) {
  return (
    row.target === targetId.value && row.epoch === target.value?.epoch && chosen.value.includes(row.thread.id)
  )
}
function rowDisabled(row: Row) {
  return (
    busy.value ||
    submitted.value ||
    !props.connected ||
    !props.targets.some((t) => t.id === row.target && t.epoch === row.epoch) ||
    (!!targetId.value && (row.target !== targetId.value || row.epoch !== target.value?.epoch)) ||
    !allowed(row) ||
    (!rowChecked(row) && chosen.value.length >= 20)
  )
}
function toggleRow(row: Row, checked: boolean) {
  if (rowDisabled(row)) return
  if (!targetId.value && checked) targetId.value = row.target
  chosen.value = checked
    ? [...new Set([...chosen.value, row.thread.id])]
    : chosen.value.filter((id) => id !== row.thread.id)
}
defineExpose({ rowChecked, rowDisabled, toggleRow, busy })
const resultTitles = ref<Record<string, string>>({})

const allSelected = computed(
  () =>
    eligible.value.length > 0 &&
    eligible.value.length <= 20 &&
    eligible.value.every((r) => chosen.value.includes(r.thread.id)),
)
function selectAll() {
  chosen.value = allSelected.value ? [] : eligible.value.slice(0, 20).map((r) => r.thread.id)
}
watch(
  targetId,
  () => {
    tagId.value = ''
    chosen.value = []
    result.value = []
    error.value = ''
    submitted.value = false
    resultTitles.value = {}
  },
  { flush: 'sync' },
)
watch(
  () => props.initialTarget,
  (value) => {
    if (!busy.value && !submitted.value)
      targetId.value = value || (props.targets.length === 1 ? props.targets[0].id : '')
  },
)
// Changing the action after selecting sessions retains only still-eligible rows.
// Changing the environment still clears the entire selection.
watch(eligible, (list) => {
  if (busy.value || submitted.value) return
  const ids = new Set(list.map((row) => row.thread.id))
  const remaining = chosen.value.filter((id) => ids.has(id))
  if (remaining.length !== chosen.value.length) chosen.value = remaining
})
watch(
  () => [targetId.value, target.value?.epoch] as const,
  ([id, epoch], [previousId, previousEpoch]) => {
    // A first checkbox may establish the target. Its own selection must
    // survive that target transition; only a new epoch of the same target
    // invalidates it here (target changes are handled synchronously above).
    if (id === previousId && epoch !== previousEpoch && !busy.value && !submitted.value) chosen.value = []
  },
)
async function submit() {
  const selected = target.value
  if (
    !selected ||
    !props.connected ||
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
  resultTitles.value = Object.fromEntries(
    eligible.value
      .filter((row) => ids.includes(row.thread.id))
      .map((row) => [row.thread.id, row.thread.title]),
  )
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
    chosen.value = []
  }
}
</script>
<template>
  <section class="inline-batch-toolbar central-batch" role="region" aria-label="批量管理">
    <template v-if="!submitted">
      <select v-model="targetId" aria-label="批量运行环境" :disabled="busy">
        <option value="">选择环境（或勾选会话）</option>
        <option v-for="t in targets" :key="t.id" :value="t.id">{{ t.label }}</option>
      </select>
      <div class="batch-action-row">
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
          :disabled="
            !target || !connected || !chosen.length || busy || (tagging && !tags.some((t) => t.id === tagId))
          "
          @click="submit"
        >
          确认
        </button>
      </div>
      <select v-if="tagging" v-model="tagId" aria-label="批量标签" :disabled="busy">
        <option value="">选择标签</option>
        <option v-for="tag in tags" :key="tag.id" :value="tag.id">{{ tag.label }}</option>
      </select>
      <div class="batch-selection-row">
        <button
          class="outline"
          :aria-label="allSelected ? '取消全选' : '选择可用项目（最多 20 项）'"
          :disabled="busy || !connected || !eligible.length"
          @click="selectAll"
        >
          {{ allSelected ? '取消全选' : '全选' }}
        </button>
        <button class="outline" aria-label="清空选择" :disabled="busy || !chosen.length" @click="chosen = []">
          清空
        </button>
        <span class="muted small" role="status">已选 {{ chosen.length }} / {{ eligible.length }}</span>
      </div>
      <p v-if="action === 'delete'" class="danger-text batch-warning">
        单环境最多 20 项，永久删除不可撤销、不回滚项目文件。结果未知时停止。
      </p>
      <p v-else class="muted batch-warning">仅处理所选环境内符合条件的会话（最多 20 项）。</p>
      <p v-if="error" class="error small" role="alert">{{ error }}</p>
    </template>
    <template v-else>
      <strong role="status"
        >已确认 {{ result.filter((item) => item.state === 'confirmed').length }} /
        {{ result.length }} 项</strong
      >
      <p v-if="error" class="error small" role="alert">{{ error }} 请核对结果，不要自动重试。</p>
      <div class="batch-result-list">
        <div v-for="item in result" :key="item.operationId" class="batch-result">
          <span>{{ resultTitles[item.threadId] ?? item.threadId }}</span>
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
      </div>
      <div v-if="!preferenceAction(action)" class="batch-selection-row">
        <button class="outline" :disabled="busy" @click="emit('history', targetId)">查看操作记录</button>
      </div>
    </template>
  </section>
</template>
