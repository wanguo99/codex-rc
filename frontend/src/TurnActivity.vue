<script setup lang="ts">
import type { ContentField } from './domain/session'
import { useTemplateRef } from 'vue'
import { useTurnActivity } from './features/activity'
import ChatItem from './ChatItem.vue'
import type { Item, ActivityPage, ItemContentPage } from './types'

const props = defineProps<{
  connected: boolean
  inlineOutput?: boolean
  historical?: boolean
  liveItems?: Item[]
  loadPage: (cursor: string | null, signal: AbortSignal) => Promise<ActivityPage>
  loadContent?: (
    itemId: string,
    field: ContentField,
    offset: number,
    signal: AbortSignal,
  ) => Promise<ItemContentPage>
}>()
const {
  loaded,
  loading,
  error,
  cursor,
  load,
  retry,
  visibleItems,
  renderedItems,
  segment,
  reading,
  readOutput,
  outputErrors,
} = useTurnActivity(props, useTemplateRef<HTMLElement>('outputView'))
</script>

<template>
  <div
    class="turn-activity activity-body"
    :style="historical ? { maxHeight: '50dvh', overflow: 'auto' } : undefined"
    :class="{ 'activity-body-inline': inlineOutput }"
  >
    <div v-if="cursor || error" class="activity-actions">
      <button v-if="cursor" class="outline" :disabled="loading || !connected" @click="load(true)">
        加载更早执行记录
      </button>
      <button v-if="error" class="outline" :disabled="loading || !connected" @click="retry">重试</button>
    </div>
    <p v-if="loading && !visibleItems.length" class="muted small" role="status">正在加载执行记录…</p>
    <p v-if="error" class="error small" role="alert">{{ error }}</p>
    <p v-if="!connected && !loaded" class="muted small">后台未连接，暂时无法加载。</p>
    <p v-if="loaded && !visibleItems.length && !cursor" class="muted small">本轮暂无可用执行记录。</p>
    <div
      v-if="renderedItems.length"
      ref="outputView"
      :class="{ 'activity-scroll': inlineOutput }"
      :role="inlineOutput ? 'region' : undefined"
      :aria-label="inlineOutput ? '执行输出' : undefined"
      :tabindex="inlineOutput ? 0 : undefined"
    >
      <template v-for="item in renderedItems" :key="item.id"
        ><ChatItem
          :item="item"
          :inline-activity="inlineOutput || historical"
          :output-error="outputErrors.get(item.id)"
          :load-content="
            connected && loadContent
              ? (field, offset, signal) => loadContent!(item.id, field, offset, signal)
              : undefined
          "
        />
        <template v-if="historical && loadContent">
          <small v-if="segment?.id === item.id && segment.offset"
            >仅显示当前分段，从偏移 {{ segment.offset }} 开始。</small
          >
          <button
            v-if="item.truncatedOutput"
            type="button"
            class="outline"
            :disabled="!!reading || !connected"
            @click="readOutput(item.id)"
          >
            {{
              reading === item.id ? '正在读取…' : segment?.id === item.id ? '查看下一段输出' : '查看完整输出'
            }}
          </button>
        </template></template
      >
    </div>
  </div>
</template>
