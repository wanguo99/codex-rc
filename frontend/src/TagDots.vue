<script setup lang="ts">
import { tagColor, type SessionTag } from './sessionTags'
defineProps<{ tags: SessionTag[]; full?: boolean }>()
</script>
<template>
  <span
    v-if="tags.length"
    class="tag-dots"
    :class="{ 'tag-dots-full': full }"
    role="group"
    aria-label="会话标签"
  >
    <span
      v-for="tag in full ? tags : tags.slice(0, 4)"
      :key="tag.id"
      class="tag-dot-item"
      :title="tag.label"
      :role="full ? undefined : 'img'"
      :aria-label="full ? undefined : tag.label"
      :style="{ '--tag-color': tagColor(tag.color) }"
    >
      <span v-if="tag.symbol" class="tag-symbol" aria-hidden="true">{{ tag.symbol }}</span>
      <span v-else class="tag-color-dot" aria-hidden="true"></span>
      <span v-if="full" class="tag-label">{{ tag.label }}</span>
    </span>
    <small v-if="!full && tags.length > 4" class="tag-overflow">+{{ tags.length - 4 }}</small>
  </span>
</template>
<style scoped>
.tag-dots {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  vertical-align: middle;
}
.tag-dot-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: none;
}
.tag-color-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--tag-color);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--tag-color) 75%, var(--text));
}
.tag-symbol {
  color: var(--text);
  font-size: 10px;
  line-height: 1.15;
  background: color-mix(in srgb, var(--tag-color) 24%, var(--panel));
  border-bottom: 1px solid var(--tag-color);
  border-radius: 3px;
  padding: 0 2px;
  max-width: 45px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tag-overflow {
  color: var(--muted);
  font-size: 10px;
}
.tag-dots-full {
  flex-wrap: wrap;
}
.tag-dots-full .tag-dot-item {
  background: var(--surface-soft);
  padding: 3px 6px;
  border: 1px solid var(--border);
  border-radius: 6px;
  max-width: 100%;
}
.tag-label {
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 12px;
}
</style>
