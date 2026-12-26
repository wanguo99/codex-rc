<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowReactive, watch } from 'vue'
import { currentScope, sessionKey, type EnvironmentVersions, type SessionRef } from '../domain/scope'
import type { ResumeEndpoint } from '../terminalResume'
import TerminalPane from './TerminalPane.vue'
import { prepareTerminal } from './terminalSocket'

type Scope = SessionRef & { label: string; pending: ReturnType<typeof prepareTerminal> }
type Pane = {
  id: string
  scope: Scope
  slot: number
  instance?: string
  state: string
}
const props = defineProps<{
  scope: Scope
  versions: EnvironmentVersions | null
  resumeId?: string
  readEndpoint: (signal: AbortSignal) => Promise<ResumeEndpoint>
  verifySensitive: (signal: AbortSignal) => Promise<boolean>
  device: string
  blocked: boolean
  preferenceError?: string
  terminalPasteEnter: boolean
}>()
const emit = defineEmits<{ close: []; status: [scope: SessionRef, state: string] }>()
const confirmSystemPaste = defineModel<boolean>('confirmSystemPaste', { required: true })
const page = crypto.randomUUID()
const key = (s: SessionRef) => sessionKey(s.target, s.epoch, s.threadId)
const panes = ref<Pane[]>([])
const panels = new Map<string, InstanceType<typeof TerminalPane>>()
const available = shallowReactive(new Map<string, Record<number, string>>())
const group = computed(() => panes.value.filter((p) => key(p.scope) === key(props.scope)))
const slots = computed(() => {
  const existing = Object.keys(available.get(key(props.scope)) ?? {}).map(Number)
  return [...new Set([...existing, ...group.value.map((p) => p.slot)])].sort()
})
const free = computed(() => [1, 2, 3, 4].find((n) => !slots.value.includes(n)))

function show(slot?: number) {
  const existing = slot ? group.value.find((p) => p.slot === slot) : group.value.at(-1)
  if (!existing && panes.value.length >= 4) {
    props.scope.pending.cancel()
    window.alert('本页最多打开 4 个终端，请先断开不再使用的终端。')
    return
  }
  for (const panel of panels.values()) panel.hide()
  if (existing) {
    panes.value = [...panes.value.filter((p) => p !== existing), existing]
    panels.get(existing.id)?.show()
    return
  }
  const instance = slot && available.get(key(props.scope))?.[slot]
  panes.value.push({
    id: crypto.randomUUID(),
    scope: { ...props.scope, pending: slot ? prepareTerminal(props.device) : props.scope.pending },
    slot: slot ?? 0,
    instance: instance || undefined,
    state: '',
  })
}
function closeScope(scope: SessionRef) {
  for (const pane of panes.value) if (key(pane.scope) === key(scope)) remove(pane)
}
defineExpose({ show, closeScope })
watch(
  () => props.scope,
  (scope) => {
    if (group.value.length) scope.pending.cancel()
    show()
  },
  { immediate: true },
)
function update(pane: Pane, state: string) {
  pane.state = state
  const statuses = panes.value.filter((p) => key(p.scope) === key(pane.scope)).map((p) => p.state)
  emit('status', pane.scope, statuses.includes('运行中') ? '运行中' : statuses.find(Boolean) || state)
}
function remove(pane: Pane, ended = false) {
  panes.value = panes.value.filter((p) => p !== pane)
  const id = key(pane.scope)
  const sessions = { ...available.get(id) }
  if (ended && sessions[pane.slot] === pane.instance) delete sessions[pane.slot]
  if (!panes.value.some((p) => key(p.scope) === id)) available.delete(id)
  else available.set(id, sessions)
  update(pane, ended ? '已结束' : '')
  if (!panes.value.length) emit('close')
}
watch(
  () => props.versions,
  (versions) => {
    if (versions) for (const pane of panes.value) if (!currentScope(pane.scope, versions)) remove(pane)
  },
)
onBeforeUnmount(() => {
  for (const pane of panes.value) emit('status', pane.scope, '')
})
</script>

<template>
  <TerminalPane
    v-for="pane in panes"
    :key="pane.id"
    :ref="
      (el) => {
        if (el) panels.set(pane.id, el as InstanceType<typeof TerminalPane>)
        else panels.delete(pane.id)
      }
    "
    :scope="pane.scope"
    :slot-number="pane.slot"
    :instance="pane.instance"
    :page="page"
    :resume-id="key(scope) === key(pane.scope) && resumeId === pane.scope.threadId ? resumeId : undefined"
    :read-endpoint="readEndpoint"
    :verify-sensitive="verifySensitive"
    :device="device"
    :blocked="blocked"
    :preference-error="preferenceError"
    :terminal-paste-enter="terminalPasteEnter"
    v-model:confirm-system-paste="confirmSystemPaste"
    @ready="
      (slot, sessions) => {
        pane.slot = slot || pane.slot || 1
        pane.instance = sessions?.[pane.slot]
        if (sessions) available.set(key(pane.scope), sessions)
        update(pane, sessions ? '状态未知' : '已连接')
      }
    "
    @status="update(pane, $event)"
    @close="remove(pane, $event)"
  >
    <button
      v-for="n in slots"
      :key="n"
      type="button"
      :aria-label="'终端 ' + n"
      :aria-pressed="pane.slot === n"
      @click="show(n)"
    >
      {{ n }}
    </button>
    <button v-if="free && panes.length < 4" type="button" aria-label="添加终端" @click="show(free)">
      ＋
    </button>
  </TerminalPane>
</template>
