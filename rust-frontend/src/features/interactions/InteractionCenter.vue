<script setup lang="ts">
import { UNKNOWN_INTERACTION } from '../../domain/interactionWindows'
import type { SessionRef } from '../../domain/scope'
import type { ApiError } from '../../shared/requestFailure'
import type { InlineProps } from './panel'
import { useInlineInteractions } from './useInlineInteractions'
import InteractionPanel from './InteractionPanel.vue'
import InteractionCloseButton from './questions/InteractionCloseButton.vue'
import PendingCard from './PendingCard.vue'

const props = defineProps<InlineProps>()
const emit = defineEmits<{ close: [key?: string]; denied: [scope: SessionRef, error: ApiError] }>()
const {
  view,
  error,
  notice,
  loading,
  unavailable,
  retry,
  answering,
  blocked,
  cards,
  unknown,
  settled,
  allowed,
  answer,
  closeCard,
} = useInlineInteractions(
  props,
  (key) => emit('close', key),
  (scope, error) => emit('denied', scope, error),
)
</script>
<template>
  <InteractionPanel
    v-if="!settled && (!preview || cards.length || unavailable)"
    :dock="false"
    title="待处理交互"
    :subtitle="[environment, title].filter(Boolean).join(' · ')"
    @close="emit('close')"
    @keydown.esc.stop.prevent="emit('close')"
  >
    <p v-if="error || unknown" class="error" role="alert">{{ error || UNKNOWN_INTERACTION }}</p>
    <p v-else-if="notice" class="muted" role="status">{{ notice }}</p>
    <button
      v-if="unavailable"
      type="button"
      :disabled="loading || !connected || (!complete && !preview)"
      @click="retry"
    >
      重新核验
    </button>
    <p v-if="loading && !view" class="muted">正在核对请求…</p>
    <p v-if="answering" class="muted small" role="status">正在提交…</p>
    <p v-if="!connected || !complete" class="muted">请求状态待核对。</p>
    <p v-if="blocked && !preview" class="muted">存在待核对操作，请先核对原操作结果。</p>
    <template v-if="view">
      <PendingCard
        v-for="(card, index) in cards"
        :key="JSON.stringify([card.key, card.request.contextVersion])"
        :draft="view.drafts?.get(card.request.key)"
        :request="card.request"
        :batch="card.batch"
        :index="index"
        :total="cards.length"
        :source-session="title"
        :source-environment="environment"
        :source-thread-id="scope.threadId"
        :disabled="!allowed(card.request)"
        @answer="answer(card.request.key, $event)"
      >
        <template #heading-action>
          <InteractionCloseButton
            :request="card.request"
            :disabled="answering"
            :dismiss-disabled="!allowed(card.request)"
            @close="closeCard(card)"
            @dismiss="answer(card.request.key, { dismiss: true })"
          />
        </template>
      </PendingCard>
    </template>
  </InteractionPanel>
</template>
