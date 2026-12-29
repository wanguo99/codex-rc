<script setup lang="ts">
import { computed } from 'vue'
import { guardDecisionKey } from '../interactionFocus'
import type { Pending } from '../../../domain/session'
import { canDismissAsync } from '../../../domain/interactionWindows'

const props = defineProps<{ request?: Pending; disabled?: boolean; dismissDisabled?: boolean }>()
const emit = defineEmits<{ close: []; dismiss: [] }>()
const asyncQuestion = computed(() => props.request?.method === 'agentMessage/asyncQuestion')
</script>

<template>
  <button
    type="button"
    class="outline interaction-close"
    :disabled="disabled"
    :aria-label="asyncQuestion ? '收起异步提问' : '关闭待处理交互'"
    :title="asyncQuestion ? '仅在本页收起，保留待处理标记' : '关闭这条提示，保留待处理标记'"
    @click="emit('close')"
  >
    {{ asyncQuestion ? '收起' : '关闭' }}
  </button>
  <button
    v-if="canDismissAsync(request)"
    :key="request?.dismissVersion ?? undefined"
    type="button"
    class="outline interaction-close"
    :disabled="disabled || dismissDisabled || request?.submitted"
    aria-label="关闭异步提问"
    title="关闭本题，不发送答复"
    @keydown="guardDecisionKey"
    @click="$event.detail < 2 && emit('dismiss')"
  >
    关闭
  </button>
</template>

<style scoped>
.interaction-close {
  flex: none;
  min-height: 32px;
  padding: 4px 10px;
  font-size: 12px;
  white-space: nowrap;
}
</style>
