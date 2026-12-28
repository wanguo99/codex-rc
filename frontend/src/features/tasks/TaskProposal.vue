<script setup lang="ts">
import type { PlanProposal } from '../../domain/session'
import MessageContent from '../../MessageContent.vue'

defineProps<{ proposal: PlanProposal; title: string; open?: boolean }>()
</script>

<template>
  <details :open="open">
    <summary tabindex="0">{{ title }}</summary>
    <p v-if="proposal.truncated" class="muted">方案内容已截断，无法据此创建目标。</p>
    <slot v-else />
    <MessageContent :text="proposal.text" />
  </details>
</template>

<style scoped>
details {
  padding-inline: 12px;
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 12px;
  user-select: text;
}
details[open] {
  padding-bottom: 12px;
}
</style>
