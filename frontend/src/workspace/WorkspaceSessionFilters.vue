<script setup lang="ts">
import { computed } from 'vue'
import type { SessionFilterGroup, SessionFilterKind, SessionFilterSelection } from '../features/catalog'
const props = defineProps<{
  groups: readonly SessionFilterGroup[]
  selection: SessionFilterSelection
  disabled?: boolean
}>()
const emit = defineEmits<{ kind: [SessionFilterKind]; value: [string] }>()
const group = computed(() => props.groups.find((entry) => entry.kind === props.selection.kind))
const option = computed(() => group.value?.options.find((entry) => entry.value === props.selection.value))
function chooseKind(event: Event) {
  const kind = (event.target as HTMLSelectElement).value as SessionFilterKind
  if (props.groups.some((entry) => entry.kind === kind)) emit('kind', kind)
}
function chooseValue(event: Event) {
  const select = event.target as HTMLSelectElement
  const value = group.value?.options.find((entry) => entry.value === select.value)
  if (!value) return
  emit('value', value.value)
  if (value.action) select.value = props.selection.value
}
</script>
<template>
  <div class="session-filters two-stage-session-filters" role="group" aria-label="会话筛选">
    <select aria-label="筛选类型" :value="selection.kind" :disabled="disabled" @change="chooseKind">
      <option v-for="entry in groups" :key="entry.kind" :value="entry.kind">{{ entry.label }}</option>
    </select>
    <select
      aria-label="筛选值"
      :disabled="disabled"
      :value="selection.value"
      :title="option?.title ?? option?.label ?? '全部'"
      :class="{ 'filter-selected': !!selection.value && selection.value !== 'all' }"
      @change="chooseValue"
    >
      <option
        v-for="entry in group?.options ?? []"
        :key="entry.value"
        :value="entry.value"
        :title="entry.title"
      >
        {{ entry.label }}
      </option>
    </select>
  </div>
</template>
