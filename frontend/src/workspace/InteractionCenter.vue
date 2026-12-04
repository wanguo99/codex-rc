<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import InteractionPanel from '../InteractionPanel.vue'
import PendingCard from '../PendingCard.vue'
import { focusPendingAction } from '../interactionFocus'
import type { Answer, Pending } from '../domain/session'
import type { SessionRef } from '../domain/scope'
import type { InteractionSnapshot, WorkspaceReader } from '../adapters/ports'

const props = defineProps<{
  scope: SessionRef
  title: string
  environment: string
  automatic: boolean
  inline?: boolean
  revision: number
  complete: boolean
  connected: boolean
  busy: boolean
  adapter: WorkspaceReader
  inspect: (
    scope: SessionRef,
    records: InteractionSnapshot['operations'],
    signal: AbortSignal,
    current: () => boolean,
  ) => Promise<boolean>
  respond: (scope: SessionRef, request: Pending, answer: Answer, current: () => boolean) => Promise<void>
}>()
const emit = defineEmits<{ close: [] }>()
const view = ref<InteractionSnapshot | null>(null)
const error = ref('')
const loading = ref(false)
const blocked = ref(false)
const answering = ref(false)
const panel = ref<InstanceType<typeof InteractionPanel> | null>(null)
let active = true
let request: AbortController | undefined
let timer: number | undefined
const pending = computed(() => view.value?.pending ?? [])
function current() {
  return active && props.connected && props.complete
}
const canAnswer = computed(
  () =>
    current() &&
    !!view.value?.attached &&
    !!view.value.permitted &&
    !view.value.pendingUncertain &&
    !blocked.value &&
    !props.busy &&
    !answering.value,
)
function allowed(item: Pending) {
  return canAnswer.value && (item.method !== 'agentMessage/asyncQuestion' || !!view.value?.messagePermitted)
}
const quick = computed(() => (pending.value.length === 1 ? pending.value[0] : undefined))
async function load() {
  if (!active || !props.connected || request || answering.value) return
  const ctl = (request = new AbortController())
  const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(15000)])
  loading.value = true
  try {
    const next = await props.adapter.readInteractions(props.scope, signal)
    const unsettled = await props.inspect(
      props.scope,
      next.operations,
      signal,
      () => active && props.connected && !signal.aborted,
    )
    if (!active || signal.aborted || !props.connected) return
    view.value = next
    blocked.value = unsettled
    error.value = ''
    if (props.complete && !next.needsAttention && !next.pending.length) {
      emit('close')
      return
    }
    if (!props.automatic && !props.inline && document.activeElement === panel.value?.element) {
      await nextTick()
      if (active) focusPendingAction(panel.value?.element ?? null)
    }
  } catch (e) {
    if (active && !ctl.signal.aborted) {
      view.value = null
      error.value = (e as Error).message
    }
  } finally {
    if (request === ctl) {
      request = undefined
      loading.value = false
    }
  }
}
async function answer(key: string, value: Answer) {
  const item = pending.value.find((entry) => entry.key === key)
  if (!item || !allowed(item) || item.submitted || item.responseDisabled) return
  answering.value = true
  error.value = ''
  request?.abort()
  request = undefined
  loading.value = false
  try {
    await props.respond(props.scope, item, value, current)
  } catch (e) {
    if (active) error.value = (e as Error).message
  } finally {
    if (active) {
      answering.value = false
      view.value = null
      void load()
    }
  }
}
watch(
  () => [props.revision, props.complete, props.connected],
  () => {
    request?.abort()
    request = undefined
    loading.value = false
    if (!props.connected || !props.complete) view.value = null
    void load()
  },
)
onMounted(async () => {
  if (!props.automatic && !props.inline) {
    await nextTick()
    panel.value?.element?.focus({ preventScroll: true })
  }
  void load()
  timer = window.setInterval(() => void load(), 3000)
})
onBeforeUnmount(() => {
  active = false
  request?.abort()
  clearInterval(timer)
})
</script>
<template>
  <InteractionPanel
    ref="panel"
    :automatic="automatic"
    :dock="!inline"
    title="待处理交互"
    :subtitle="[environment, title].filter(Boolean).join(' · ')"
    close-label="关闭待处理交互"
    :notification-title="pending[0]?.title || '待处理交互'"
    :notification-source="[title, environment].filter(Boolean).join(' · ')"
    :notification-count="pending.length"
    :quick-request="quick"
    :requests="pending"
    :quick-answer-disabled="!quick || !allowed(quick)"
    :disabled="answering"
    @close="emit('close')"
    @keydown.esc.stop.prevent="emit('close')"
    @quick-answer="answer"
  >
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="loading && !view" class="muted">正在核对请求…</p>
    <p v-if="!connected || !complete" class="muted">请求状态待核对。</p>
    <p v-if="blocked" class="muted">存在待核对操作，请先核对原操作结果。</p>
    <template v-if="view">
      <PendingCard
        v-for="(item, index) in pending"
        :key="item.key"
        :request="item"
        :index="index"
        :total="pending.length"
        :source-session="title"
        :source-environment="environment"
        :source-thread-id="scope.threadId"
        :disabled="!allowed(item)"
        @answer="answer(item.key, $event)"
      />
    </template>
  </InteractionPanel>
</template>
