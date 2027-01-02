<script setup lang="ts">
import { computed } from 'vue'
import type { useServiceUpdates } from './workspace/serviceUpdates'
const props = defineProps<{ updates: ReturnType<typeof useServiceUpdates> }>()
const current = computed(() => props.updates.status.value)
</script>
<template>
  <button
    v-if="updates.installing.value"
    type="button"
    class="primary"
    @click="updates.progressOpen.value = true"
  >
    更新中
  </button>
  <template
    v-else-if="!updates.checkMessage.value && current?.latest && !current.error && !updates.error.value"
  >
    <p v-if="!current.managed" class="muted small">服务器尚未启用托管升级。</p>
    <p v-else-if="!current.installable" class="muted small">暂无匹配当前构建的签名更新包。</p>
    <template v-else>
      <p v-if="current.requiresRefresh" role="status">
        本次需手动更新。请先保存草稿并结束内置终端中的工作，更新后刷新已打开的页面。
      </p>
      <button class="primary" :disabled="updates.active.value" @click="updates.refresh('install')">
        开始更新
      </button>
    </template>
  </template>
</template>
