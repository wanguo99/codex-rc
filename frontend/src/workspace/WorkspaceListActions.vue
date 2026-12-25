<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import type { SortMode } from '../sessionSorting'

defineProps<{
  mobile: boolean
  quickTarget: HTMLElement | null
  canBatch: boolean
  canCreate: boolean
  createDisabled: boolean
  batchOpen: boolean
  batchBusy: boolean
  sort: SortMode
  sortOptions: readonly { id: SortMode; label: string }[]
  resetSort?: boolean
  foldable: boolean
  folded: boolean
  searchOpen: boolean
  scanTitle: string
  scanLabel: string
  scanning: boolean
  scanDisabled: boolean
}>()
const emit = defineEmits<{
  batch: []
  create: []
  sort: [Event]
  fold: []
  toggleSearch: []
  scan: []
}>()
const search = ref<HTMLButtonElement | null>(null)
const create = ref<HTMLButtonElement | null>(null)
// Narrow mouse and keyboard layouts cannot use touch pull-to-refresh.
const pointer = matchMedia('(any-pointer: fine), (pointer: none), (hover: hover)')
const showCompactScan = ref(pointer.matches)
function updatePointer() {
  showCompactScan.value = pointer.matches
}
pointer.addEventListener('change', updatePointer)
onBeforeUnmount(() => pointer.removeEventListener('change', updatePointer))
defineExpose({
  focusSearch: () => search.value?.focus({ preventScroll: true }),
  focusCreate: () => create.value?.focus({ preventScroll: true }),
})
</script>

<template>
  <slot v-if="!mobile" name="search" />
  <div class="list-meta group-toolbar">
    <slot />
    <div
      class="list-actions"
      :class="{ 'has-fold': foldable, 'no-batch': !canBatch, 'has-create': canCreate }"
      role="group"
      aria-label="会话整理操作"
    >
      <button
        v-if="canBatch"
        class="group-add"
        :class="{ 'batch-mode-active': batchOpen }"
        :aria-pressed="batchOpen"
        :aria-label="batchOpen ? '关闭批量管理' : '批量管理'"
        :disabled="batchBusy"
        @click="emit('batch')"
      >
        {{ batchOpen ? '退出批量' : '批量管理' }}
      </button>
      <div class="list-view-controls">
        <select class="session-sort" aria-label="会话排序" :value="sort" @change="emit('sort', $event)">
          <option v-for="option in sortOptions" :key="option.id" :value="option.id">
            {{ option.label }}
          </option>
          <option v-if="resetSort" value="reset">恢复自动排序</option>
        </select>
        <button
          v-if="foldable"
          class="outline fold-all"
          :title="folded ? '展开全部目录' : '折叠全部目录'"
          :aria-label="folded ? '展开全部目录' : '折叠全部目录'"
          @click="emit('fold')"
        >
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
            <path
              :d="folded ? 'M5 5l5 5 5-5M5 10l5 5 5-5' : 'M5 10l5-5 5 5M5 15l5-5 5 5'"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
        </button>
      </div>
      <slot v-if="mobile" name="search" />
      <Teleport :to="quickTarget" :disabled="!quickTarget">
        <div class="list-quick-controls" role="group" aria-label="会话快捷操作">
          <button
            v-if="canCreate"
            ref="create"
            type="button"
            class="outline list-create-toggle"
            aria-label="新建会话"
            title="新建会话"
            aria-haspopup="dialog"
            :disabled="createDisabled"
            @click="emit('create')"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true">
              <path d="M12 5v14M5 12h14" stroke-linecap="round" />
            </svg>
          </button>
          <button
            v-if="!mobile"
            ref="search"
            type="button"
            class="outline list-search-toggle"
            :class="{ active: searchOpen }"
            :aria-expanded="searchOpen"
            :aria-label="searchOpen ? '关闭会话搜索' : '搜索会话'"
            :title="searchOpen ? '关闭会话搜索' : '搜索会话'"
            @click="emit('toggleSearch')"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <template v-if="!searchOpen">
                <circle cx="10.5" cy="10.5" r="6.5" />
                <path d="m15.5 15.5 4.5 4.5" stroke-linecap="round" />
              </template>
              <path v-else d="m6 6 12 12M18 6 6 18" stroke-linecap="round" />
            </svg>
          </button>
          <button
            type="button"
            v-if="!mobile || showCompactScan"
            class="scan-button"
            :title="scanTitle"
            :aria-label="scanLabel"
            :disabled="scanDisabled"
            @click="emit('scan')"
          >
            <span :class="{ spinning: scanning }" aria-hidden="true">↻</span>
          </button>
        </div>
      </Teleport>
    </div>
  </div>
</template>
