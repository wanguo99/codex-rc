<script setup lang="ts">
import { ref } from 'vue'
import { request } from './api'
import ChatItem from './ChatItem.vue'
import type { Item } from './types'
const props = defineProps<{ threadId: string; turnId: string; anchor?: string; time?: string }>()
const items = ref<Item[]>([]),
  cursor = ref<string | null>(null),
  loaded = ref(false),
  loading = ref(false),
  error = ref('')
async function more() {
  if (loading.value || (loaded.value && !cursor.value)) return
  loading.value = true
  error.value = ''
  try {
    const params = new URLSearchParams()
    if (loaded.value && cursor.value) params.set('cursor', cursor.value)
    else if (props.anchor) params.set('anchor', props.anchor)
    const data = await request<{ items: Item[]; nextCursor: string | null }>(
      `/api/v1/threads/${encodeURIComponent(props.threadId)}/turns/${encodeURIComponent(props.turnId)}/items?${params}`,
    )
    const byId = new Map<string, Item>()
    for (const i of [...data.items, ...items.value]) byId.set(i.id, i)
    items.value = [...byId.values()]
    cursor.value = data.nextCursor
    loaded.value = true
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}
</script>
<template>
  <div class="earlier-items">
    <button v-if="!loaded || cursor" class="outline" :disabled="loading" @click="more">
      {{ loading ? '正在加载…' : '加载本轮更早的项目' }}
    </button>
    <p v-if="error" class="error">{{ error }}</p>
    <p v-if="loaded && !cursor && !items.length" class="muted small">没有更多可见项目。</p>
    <ChatItem
      v-for="item in items"
      :key="item.id"
      :item="item"
      :thread-id="threadId"
      :turn-id="turnId"
      :time="time"
    />
  </div>
</template>
