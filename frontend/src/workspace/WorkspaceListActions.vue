<script setup lang="ts">
import { ref } from 'vue'
import type { Appearance } from '../appearance'
import type { SortMode } from '../sessionSorting'

defineProps<{
  canBatch: boolean
  batchOpen: boolean
  batchBusy: boolean
  layout?: Appearance['sessionLayout']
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
  layout: [Appearance['sessionLayout']]
  sort: [Event]
  fold: []
  toggleSearch: []
  scan: []
}>()
const search = ref<HTMLButtonElement | null>(null)
defineExpose({ focusSearch: () => search.value?.focus({ preventScroll: true }) })
</script>

<template>
  <div class="list-meta group-toolbar">
    <slot />
    <div
      class="list-actions"
      :class="{ 'has-fold': foldable, 'no-batch': !canBatch }"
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
        <div v-if="layout" class="session-view-toggle" role="group" aria-label="会话显示方式">
          <button
            type="button"
            :aria-pressed="layout === 'flat'"
            title="不分组，平铺全部会话"
            @click="emit('layout', 'flat')"
          >
            不分组
          </button>
          <button
            type="button"
            :aria-pressed="layout === 'directory'"
            title="按工作目录显示"
            @click="emit('layout', 'directory')"
          >
            按目录
          </button>
        </div>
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
      <div class="list-quick-controls">
        <button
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
          class="scan-button"
          :title="scanTitle"
          :aria-label="scanLabel"
          :disabled="scanDisabled"
          @click="emit('scan')"
        >
          <span :class="{ spinning: scanning }" aria-hidden="true">↻</span>
        </button>
      </div>
    </div>
  </div>
</template>
