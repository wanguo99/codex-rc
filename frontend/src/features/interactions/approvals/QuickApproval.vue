<script setup lang="ts">
import { computed, useTemplateRef } from 'vue'
import type { Answer, Pending } from '../../../domain/session'
import { interactionIssue } from '../../../domain/interactionWindows'
import { approvalSummary, offered } from './approvalPresentation'

const props = defineProps<{ request: Pending; disabled?: boolean }>()
const emit = defineEmits<{ details: []; quickAnswer: [key: string, answer: Answer] }>()
const approvalPreview = computed(() => approvalSummary(props.request))
const rejection = computed(() =>
  props.request.options.includes('decline')
    ? 'decline'
    : props.request.options.includes('cancel')
      ? 'cancel'
      : '',
)
const hasAccept = computed(() => !!props.request.options.includes('accept'))
const canQuickAccept = computed(() => hasAccept.value && !props.request.contextIncomplete)

const quickDisabled = computed(
  () =>
    props.disabled ||
    !!interactionIssue(props.request) ||
    props.request.submitted ||
    props.request.responseDisabled,
)
const accept = useTemplateRef<HTMLButtonElement>('accept')
defineExpose({ accept: computed(() => (canQuickAccept.value && !quickDisabled.value ? accept.value : null)) })
function quickAnswer(choice: string) {
  if (quickDisabled.value || !offered(props.request, choice)) return
  if (choice !== 'accept' && choice !== rejection.value) return
  emit('quickAnswer', props.request.key, { choice })
}
</script>
<template>
  <div class="interaction-banner-actions">
    <p v-if="approvalPreview" class="interaction-banner-context">{{ approvalPreview }}</p>
    <div class="interaction-banner-buttons">
      <button type="button" class="outline" @click="emit('details')">查看详情</button>
      <button
        v-if="rejection"
        type="button"
        class="outline"
        :disabled="quickDisabled"
        @click="quickAnswer(rejection)"
      >
        {{ request.approvalKind === 'mcpTool' ? '取消调用' : rejection === 'cancel' ? '拒绝并中断' : '拒绝' }}
      </button>
      <button
        v-if="hasAccept"
        ref="accept"
        type="button"
        class="primary"
        :disabled="quickDisabled || !canQuickAccept"
        @keydown.enter="($event.repeat || $event.isComposing) && $event.preventDefault()"
        @click="quickAnswer('accept')"
      >
        同意本次
      </button>
    </div>
  </div>
</template>
