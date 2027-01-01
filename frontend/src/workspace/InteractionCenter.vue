<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import {
  INTERACTION_REFRESH_MS,
  UNKNOWN_INTERACTION,
  canDismissAsync,
  dismissQuestion,
  interactionCards,
  InteractionChanged,
  InteractionUnavailable,
  interactionIssue,
  reuseInteractionSnapshot,
  sameRequestKeys,
  type RequestWindowSnapshot,
  type InteractionCard,
} from '../interactionWindows'
import InteractionPanel from '../InteractionPanel.vue'
import InteractionCloseButton from '../InteractionCloseButton.vue'
import PendingCard from '../PendingCard.vue'
import { ApiError } from '../api'
import type { Answer, Pending } from '../domain/session'
import type { CommandRecord, OperationState } from '../domain/operation'
import type { SessionRef } from '../domain/scope'

const props = defineProps<{
  scope: SessionRef
  title: string
  environment: string
  revision: number
  pendingKeys: readonly string[]
  hiddenKeys: readonly string[]
  complete: boolean
  connected: boolean
  busy: boolean
  read: (scope: SessionRef, signal: AbortSignal, current: () => boolean) => Promise<RequestWindowSnapshot>
  responseState: (scope: SessionRef, key: string) => OperationState | undefined
  respond: (
    scope: SessionRef,
    request: Pending,
    answer: Answer,
    current: () => boolean,
  ) => Promise<CommandRecord>
}>()
const emit = defineEmits<{ close: [key?: string]; denied: [scope: SessionRef, error: ApiError] }>()
const view = shallowRef<RequestWindowSnapshot | null>(null)
const verifiedKeys = shallowRef<readonly string[] | null>(null)
const error = ref('')
const notice = ref('')
const loading = ref(false)
const blocked = ref(false)
const unavailable = ref(false)
const answering = ref(false)
let active = true
let request: AbortController | undefined
let timer: number | undefined
let lastReadAt = 0
const pending = computed(() =>
  (view.value?.pending ?? []).filter(
    (item) =>
      !props.hiddenKeys.includes(item.key) && props.responseState(props.scope, item.key) !== 'confirmed',
  ),
)
const cards = computed(() =>
  pending.value.flatMap((item) => interactionCards(item, view.value?.drafts?.get(item.key))),
)
const unknown = computed(() =>
  pending.value.some((item) => props.responseState(props.scope, item.key) === 'unknown'),
)
function closeCard(card: InteractionCard) {
  const key = card.request.key
  if (!dismissQuestion(card, view.value?.drafts?.get(key))) emit('close', key)
}
function current() {
  return active && props.connected && props.complete
}
const canAnswer = computed(
  () =>
    current() &&
    !!verifiedKeys.value &&
    sameRequestKeys(verifiedKeys.value, props.pendingKeys) &&
    !!view.value?.permitted &&
    view.value.complete &&
    !blocked.value &&
    !props.busy &&
    !answering.value,
)
function allowed(item: Pending) {
  return (
    canAnswer.value &&
    !props.responseState(props.scope, item.key) &&
    (item.method !== 'agentMessage/asyncQuestion' || !!view.value?.messagePermitted)
  )
}
function withdraw(errorDetail: InteractionUnavailable) {
  unavailable.value = true
  view.value = null
  verifiedKeys.value = null
  blocked.value = false
  notice.value = ''
  error.value = errorDetail.message
}
function schedule() {
  clearTimeout(timer)
  if (!current() || answering.value || unavailable.value) return
  timer = window.setTimeout(() => void load(), Math.max(1, lastReadAt + INTERACTION_REFRESH_MS - Date.now()))
}
async function load(urgent = false) {
  if (!current() || request || answering.value || document.visibilityState === 'hidden') return
  if (!urgent && unavailable.value) return
  if (!urgent && Date.now() - lastReadAt < INTERACTION_REFRESH_MS) {
    schedule()
    return
  }
  clearTimeout(timer)
  const ctl = (request = new AbortController())
  const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(15000)])
  const startedKeys = [...props.pendingKeys]
  lastReadAt = Date.now()
  loading.value = true
  const valid = () =>
    current() && request === ctl && !signal.aborted && sameRequestKeys(startedKeys, props.pendingKeys)
  try {
    const next = await props.read(props.scope, signal, valid)
    if (!valid()) return
    if (unavailable.value && !next.complete) return
    view.value = reuseInteractionSnapshot(
      view.value,
      next.complete ? next : { ...next, pending: view.value?.pending ?? next.pending },
    )
    verifiedKeys.value = startedKeys
    blocked.value = next.blocked
    if (!urgent || unavailable.value) error.value = ''
    unavailable.value = false
    if (props.complete && next.complete && !next.needsAttention && !next.pending.length) emit('close')
  } catch (e) {
    if (active && request === ctl && !ctl.signal.aborted) {
      if (e instanceof InteractionUnavailable) return withdraw(e)
      verifiedKeys.value = null
      blocked.value = true
      error.value = (e as Error).message
      if (e instanceof ApiError && [401, 403, 404].includes(e.status)) emit('denied', props.scope, e)
    }
  } finally {
    if (request === ctl) {
      request = undefined
      loading.value = false
      schedule()
    }
  }
}
async function answer(key: string, value: Answer) {
  const item = pending.value.find((entry) => entry.key === key)
  if (
    !item ||
    !allowed(item) ||
    item.submitted ||
    (value.dismiss ? !canDismissAsync(item) : item.responseDisabled || interactionIssue(item))
  )
    return
  answering.value = true
  error.value = ''
  notice.value = ''
  request?.abort()
  request = undefined
  loading.value = false
  let closed = false
  try {
    const startedKeys = [...props.pendingKeys]
    const result = await props.respond(
      props.scope,
      item,
      value,
      () => current() && sameRequestKeys(startedKeys, props.pendingKeys),
    )
    if (active && !value.dismiss && result.state === 'confirmed') {
      if (props.pendingKeys.every((item) => props.responseState(props.scope, item) === 'confirmed')) {
        closed = true
        emit('close')
      }
    }
  } catch (e) {
    if (active && e instanceof InteractionUnavailable) withdraw(e)
    else if (active && e instanceof InteractionChanged) notice.value = e.message
    else if (active) error.value = (e as Error).message
  } finally {
    if (active) {
      answering.value = false
      verifiedKeys.value = null
      if (!closed && !unavailable.value) void load(true)
    }
  }
}
// Membership/connection changes invalidate immediately; unrelated version
// changes do not abort an in-flight read or replace the active form.
watch([() => props.connected, () => props.complete, () => JSON.stringify(props.pendingKeys)], () => {
  request?.abort()
  request = undefined
  loading.value = false
  verifiedKeys.value = null
  clearTimeout(timer)
  if (current()) void load(true)
})
watch(
  () => props.revision,
  () => void load(),
)
watch(
  () => [...(view.value?.drafts?.values() ?? [])].find((draft) => draft.receiptNotice),
  (draft) => {
    if (!draft?.receiptNotice) return
    error.value = draft.receiptNotice
    delete draft.receiptNotice
    verifiedKeys.value = null
    void load(true)
  },
)
function visible() {
  if (document.visibilityState === 'visible') void load(true)
}
onMounted(() => {
  document.addEventListener('visibilitychange', visible)
  visible()
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', visible)
  active = false
  request?.abort()
  clearTimeout(timer)
})
</script>
<template>
  <InteractionPanel
    :dock="false"
    title="待处理交互"
    :subtitle="[environment, title].filter(Boolean).join(' · ')"
    @close="emit('close')"
    @keydown.esc.stop.prevent="emit('close')"
  >
    <p v-if="error || unknown" class="error" role="alert">{{ error || UNKNOWN_INTERACTION }}</p>
    <p v-else-if="notice" class="muted" role="status">{{ notice }}</p>
    <button v-if="unavailable" type="button" :disabled="loading || !current()" @click="load(true)">
      重新核验
    </button>
    <p v-if="loading && !view" class="muted">正在核对请求…</p>
    <p v-if="answering" class="muted small" role="status">正在提交…</p>
    <p v-if="!connected || !complete" class="muted">请求状态待核对。</p>
    <p v-if="blocked" class="muted">存在待核对操作，请先核对原操作结果。</p>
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
