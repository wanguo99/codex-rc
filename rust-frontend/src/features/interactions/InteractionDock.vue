<script setup lang="ts">
import type { SessionRef } from '../../domain/scope'
import type { ApiError } from '../../shared/requestFailure'
import { interactionIssue } from '../../domain/interactionWindows'
import { type DockProps, previewTitle, requestError } from './dock'
import { useDock } from './useDock'
import InteractionPanel from './InteractionPanel.vue'
import PendingCard from './PendingCard.vue'

const props = defineProps<DockProps>()
const emit = defineEmits<{ resolved: []; denied: [scope: SessionRef, error: ApiError] }>()
const {
  answerInputOpen,
  answerInWorkspace,
  shortPanel,
  overlayStyle,
  holdBounds,
  front,
  windows,
  queued,
  previews,
  visiblePreviews,
  panelRef,
  rememberFocus,
  ownsManualFocus,
  bringForward,
  setPanelMode,
  canDeferAnswer,
  canUseRequest,
  answer,
  visibleDeferred,
  removeDeferred,
  close,
  open,
  clear,
  dismissFront,
  isDelivering,
} = useDock(
  props,
  () => emit('resolved'),
  (scope, error) => emit('denied', scope, error),
)
defineExpose({ open, clear, dismissFront, isDelivering })
</script>

<template>
  <div
    v-if="front || visibleDeferred.length"
    ref="stack"
    class="interaction-window-stack"
    :class="{
      'interaction-answer-in-workspace': answerInputOpen && answerInWorkspace,
      'interaction-compact': shortPanel,
    }"
    :style="{ ...overlayStyle, '--interaction-stack-depth': visiblePreviews.length }"
    @pointerdown.capture="holdBounds"
  >
    <InteractionPanel
      v-for="entry in front ? [front] : []"
      :key="entry.key"
      :ref="(panel) => panelRef(entry.key, panel)"
      title="待处理交互"
      :accessible-label="
        windows.length > 1 && entry.request
          ? entry.request.title + ' · ' + entry.group.source.title + ' · ' + entry.group.source.environment
          : undefined
      "
      :subtitle="[entry.group.source.environment, entry.group.source.title].filter(Boolean).join(' · ')"
      :notification-title="
        [
          entry.request?.approvalSource === 'subAgent' ? '子代理' : '',
          entry.group.source.title,
          entry.group.source.environment,
        ]
          .filter(Boolean)
          .join(' · ')
      "
      :defer-approval-focus="ownsManualFocus(entry)"
      :quick-request="entry.request"
      :status-alert="entry.group.unavailable"
      :quick-answer-disabled="!entry.request || !canUseRequest(entry.group, entry.request)"
      :status-text="
        requestError(entry) ||
        (entry.request?.submitted && '已提交，等待确认') ||
        (entry.request && entry.group.notices.get(entry.request.key)) ||
        entry.group.error ||
        (entry.request && interactionIssue(entry.request)) ||
        (entry.response
          ? '已提交，等待确认'
          : entry.group.lastStatus !== 'ready'
            ? '请求状态待核对，暂时无法提交。'
            : entry.group.snapshot?.blocked
              ? '请求或操作结果待核对。'
              : !entry.group.snapshot && entry.group.loading
                ? '正在核对请求…'
                : '')
      "
      @close="close(entry)"
      @focusin="rememberFocus(entry.key, $event)"
      @keydown.esc.stop.prevent="close(entry)"
      @quick-answer="(key, value) => answer(entry.group, key, value)"
      @panel-mode="setPanelMode(entry.key, $event)"
    >
      <template #default="{ openDetails }">
        <p v-if="entry.group.error" class="error" role="alert">{{ entry.group.error }}</p>
        <button
          v-if="entry.group.unavailable"
          type="button"
          :disabled="entry.group.loading || !['ready', 'preview'].includes(entry.group.lastStatus)"
          @click="open(entry.group.source)"
        >
          重新核验
        </button>
        <p v-if="!entry.group.snapshot && entry.group.loading" class="muted">正在核对请求…</p>
        <p v-if="entry.group.lastStatus !== 'ready'" class="muted">请求状态待核对，暂时无法提交。</p>
        <p v-else-if="entry.group.snapshot?.blocked" class="muted">请求或操作结果待核对。</p>
        <template v-if="entry.request">
          <p v-if="requestError(entry)" class="error" role="alert">{{ requestError(entry) }}</p>
          <p v-else-if="entry.group.notices.get(entry.request.key)" class="muted" role="status">
            {{ entry.group.notices.get(entry.request.key) }}
          </p>
          <PendingCard
            :key="entry.request.contextVersion ?? ''"
            :request="entry.response ? { ...entry.request, submitted: true } : entry.request"
            :batch="entry.batch"
            :draft="entry.group.drafts.get(entry.request.key)"
            :open-details="openDetails"
            :disabled="!canUseRequest(entry.group, entry.request)"
            :defer-answer="canDeferAnswer(entry.group, entry.request)"
            :source-session="entry.group.source.title"
            :source-environment="entry.group.source.environment"
            :source-thread-id="entry.group.source.scope.threadId"
            @answer="answer(entry.group, entry.request!.key, $event)"
          />
        </template>
        <p v-else-if="entry.group.snapshot && !entry.group.loading" class="dialog-empty">
          后台尚未提供可响应请求，请稍候或在原终端处理。
        </p>
      </template>
    </InteractionPanel>
    <button
      v-for="(entry, index) in visiblePreviews"
      :key="entry.key"
      type="button"
      class="interaction-stack-preview"
      :style="{ '--interaction-preview-index': index + 1 }"
      :aria-label="
        '显示 ' +
        [previewTitle(entry), entry.group.source.title, entry.group.source.environment]
          .filter(Boolean)
          .join(' · ')
      "
      @click="bringForward(entry)"
    >
      <span class="interaction-stack-copy">
        <strong>{{ previewTitle(entry) }}</strong>
        <small>{{
          [entry.group.source.title, entry.group.source.environment].filter(Boolean).join(' · ')
        }}</small>
      </span>
      <small v-if="queued && index === previews.length - 1" class="interaction-stack-more">
        另有 {{ queued }} 项
      </small>
    </button>
    <div v-for="[id, { group }] in visibleDeferred" :key="id" class="interaction-deferred-answer">
      <span class="small" role="status" :title="group.source.title">答案将在会话可接收时发送</span>
      <button type="button" class="outline" @click="removeDeferred(id)">取消排队</button>
    </div>
  </div>
</template>
