<script setup lang="ts">
import { createTerminalChannel, type TerminalUpdate } from '../../application/realtime/terminalChannel'
import { createTerminalRenderer } from './terminalRenderer'
import { useTerminalViewport } from './useTerminalViewport'
import type { TerminalPort, TerminalHandshake } from '../../ports/terminal'
import FullscreenIcon from '../../shared/ui/FullscreenIcon.vue'
import TerminalKeyboard from './TerminalKeyboard.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { ResumeEndpoint } from '../../domain/terminalResume'
import { useTerminalInput } from './useTerminalInput'
import type { SessionRef } from '../../domain/scope'
import type { TerminalSlot } from '../../domain/session'
import {
  controlOnlyMessage,
  readTerminalSlots,
  terminalLabels,
  terminalTime,
} from '../../domain/terminalStatus'
import { useTerminalInspection } from './useTerminalInspection'

const props = defineProps<{
  scope: SessionRef & { label: string; pending: TerminalHandshake; transport: TerminalPort }
  page: string
  slotNumber: number
  instance?: string
  slots: TerminalSlot[]
  resumeId?: string
  readEndpoint: (signal: AbortSignal) => Promise<ResumeEndpoint>
  verifySensitive: (signal: AbortSignal) => Promise<boolean>
  device: string
  blocked: boolean
  preferenceError?: string
  terminalPasteEnter: boolean
}>()
const emit = defineEmits<{
  close: [ended?: boolean, confirmedAt?: number]
  ready: [slot?: number, sessions?: Record<number, string>]
  status: [state: string]
  inventory: [rows: TerminalSlot[]]
  replace: [temporary?: boolean]
}>()
const ending = ref(false)
let confirmEnd = false
const hidden = ref(false)
const title = ref(props.scope.label)
const directory = ref('')
const ready = ref(false)
const inspectable = ref(false)
const selectedSlot = computed(() => props.slots.find((s) => s.slot === props.slotNumber))
const replacement = computed(() => {
  const slot = selectedSlot.value
  if (!error.value || !slot || !props.instance) return ''
  if (slot.state === 'ended') return '新建终端 ' + slot.slot
  return slot.instance !== props.instance ? '接入新实例 ' + slot.slot : ''
})
const error = ref('')
const note = ref('')
const confirmSystemPaste = defineModel<boolean>('confirmSystemPaste', { required: true })
const renderer = createTerminalRenderer()
const { term, fit } = renderer
const previous = document.activeElement
const lifecycle = new AbortController()
const viewport = useTerminalViewport(
  props.page,
  hidden,
  fit,
  () => dismissControls(),
  minimize,
  () => term.blur(),
  lifecycle.signal,
)
const { maximized, compact, placement, historyEntry, pop, layout, drag } = viewport
const errors: Record<string, string> = {
  credentials: '没有可用的 SSH 登录凭据，请在连接管理中核对。',
  capacity: '终端连接数或请求频率已达上限。',
  directory: '未收到有效的终端起始目录确认。',
  changed: '目标授权或连接已变化。',
  host: 'SSH 主机公钥不匹配。',
  restricted: controlOnlyMessage,
  platform: '此平台暂不支持终端。',
  unsupported: '未找到 tmux，暂时无法接回。新建临时终端后，断网会断开连接。',
  idle: '长时间无输入，终端已断开。',
  connection: '无法建立 SSH 交互连接，请核对网络和 Shell 权限。',
  frame: '终端数据格式不正确。',
  probe: '无法核对已有终端，请稍后重新打开。',
  slot: '终端列表已变化，请刷新状态后核对。',
  unknown: '终端结束结果待核对，请重新打开查看。',
}
const channel = createTerminalChannel(props, term, ready, ending, receive, fail)
const { inspecting, inspectionError, stopInspection, receiveInspection, refreshTerminals } =
  useTerminalInspection(props, {
    ready,
    inspectable,
    hidden,
    ending,
    inspect: () => channel.control('inspect'),
    fail,
    disconnect,
    emit,
  })
const {
  actions,
  skipPrompt,
  preview,
  snapshot,
  keyboardMode,
  modifier,
  management,
  resuming,
  focus,
  dismissControls,
  retireInput,
  screenEvents,
  fieldEvents,
  paneEvents,
} = useTerminalInput(props, renderer, channel, viewport, {
  ready,
  hidden,
  note,
  confirmSystemPaste,
  signal: lifecycle.signal,
})
// Toolbar presses must not blur a live input or commit an IME candidate.
function preserveFocus(event: Event) {
  event.preventDefault()
}
function restoreFocus() {
  if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true })
}
function hide() {
  stopInspection()
  retireInput()
  hidden.value = true
  term.blur()
}
function minimize() {
  hide()
  pop()
  restoreFocus()
}
function show() {
  hidden.value = false
  historyEntry()
  void nextTick(() => {
    layout()
    focus()
  })
}
defineExpose({ show, hide })
function close() {
  stopInspection()
  retireInput()
  channel.close()
}
function endCurrent() {
  if (ending.value) return
  if (!ready.value) return disconnect()
  if (
    confirmEnd &&
    !window.confirm('结束终端 ' + props.slotNumber + ' 及其窗格内任务？其他终端和原 Codex 会话不受影响。')
  )
    return
  if (!props.instance) return disconnect()
  if (!channel.control('end', props.instance)) return fail('unknown')
  ending.value = true
  ready.value = false
}
function disconnect(ended = false, confirmedAt?: number) {
  if (!hidden.value) {
    hidden.value = true
    pop()
    restoreFocus()
  }
  close()
  emit('close', ended, confirmedAt)
}
function fail(code: string) {
  if (code === 'changed') {
    disconnect()
    return
  }
  error.value = ending.value ? 'unknown' : code
  ending.value = false
  emit('status', '状态未知')
  note.value = ''
  close()
}
watch(
  () => props.blocked,
  (blocked) => {
    if (!blocked) return
    stopInspection()
    retireInput(false)
    term.blur()
  },
)
function connect(defaultDirectory = false) {
  if (channel.token()) return
  if (props.blocked) return disconnect()
  stopInspection()
  error.value = ''
  note.value = ''
  channel.open(defaultDirectory)
}
function receive(msg: TerminalUpdate) {
  if (msg?.type === 'ready') {
    management.value = false
    if (props.instance) term.reset()
    title.value = msg.user + '@' + msg.host + ':' + msg.port
    directory.value = msg.resumed ? '已接回持久终端' : (msg.cwd ?? '账号默认目录')
    confirmEnd = typeof msg.persistent === 'boolean'
    inspectable.value = msg.persistent === true && msg.inspect === true
    emit('ready', msg.slot, msg.instances)
    if (msg.persistent === false) term.writeln('[RC] 该设备不支持断线保持，断网后终端会断开。')
    if (msg.windows) note.value = 'Windows 终端使用 UTF-8，请核对远端 Shell 编码。'
    if (msg.directoryIssue) {
      term.writeln(`[RC] ${msg.directoryIssue}，已使用账号默认目录 ${directory.value}`)
    }
    ready.value = true
    layout()
    focus()
  } else if (msg?.type === 'ended') disconnect(true, msg.confirmedAt)
  else if (msg?.type === 'inventory') receiveInspection(msg.slots)
  else if (msg?.type === 'status') {
    const rows = readTerminalSlots(
      msg.slots ?? [
        {
          slot: props.slotNumber,
          instance: props.instance,
          state: msg.state,
          confirmedAt: msg.confirmedAt,
        },
      ],
    )
    if (rows) emit('inventory', rows)
    emit('status', msg.state === 'active' ? '运行中' : msg.state === 'idle' ? '前台空闲' : '状态未知')
  } else if (msg?.type === 'idle') note.value = '一分钟后将因无输入断开'
  else fail(msg?.code ?? 'connection')
}
onMounted(() => {
  const options = { signal: lifecycle.signal }
  window.addEventListener(
    'pagehide',
    () => {
      close()
      emit('close')
    },
    options,
  )
  fit.fit()
  connect()
})
onBeforeUnmount(() => {
  lifecycle.abort()
  close()
  term.dispose()
})
</script>
<template>
  <Teleport to="body">
    <section
      ref="frame"
      v-show="!hidden"
      aria-label="SSH 终端"
      :tabindex="compact ? -1 : undefined"
      class="ssh-terminal"
      :class="{ maximized: maximized && !compact, compact }"
      v-bind="paneEvents"
      :style="placement"
      :inert="blocked"
    >
      <div class="terminal-content" :inert="!!preview">
        <header @pointerdown="drag">
          <button
            v-if="compact && ready"
            type="button"
            class="manage"
            :aria-label="`终端 ${slotNumber} 管理`"
            :aria-expanded="management"
            @pointerdown="preserveFocus"
            @mousedown="preserveFocus"
            @click="actions.toggleManagement()"
          >
            终端 {{ slotNumber }} <span aria-hidden="true">{{ management ? '▴' : '▾' }}</span>
          </button>
          <strong :title="title">{{ title }}</strong>
          <button
            v-if="resumeId && ready && snapshot === undefined"
            type="button"
            aria-label="恢复会话"
            title="在空闲命令行直接执行当前会话的恢复命令"
            :disabled="resuming"
            @pointerdown="preserveFocus"
            @mousedown="preserveFocus"
            @click="actions.resumeSession()"
          >
            {{ compact ? '恢复' : '恢复会话' }}
          </button>
          <button
            v-if="snapshot === undefined"
            type="button"
            :disabled="!ready"
            @pointerdown="preserveFocus"
            @mousedown="preserveFocus"
            @click="actions.clipboard(false)"
          >
            粘贴
          </button>
          <span v-if="!ready">{{ error ? '已断开' : '连接中' }}</span>
          <button
            v-if="!compact"
            class="header-more"
            type="button"
            :aria-label="maximized ? '还原终端' : '最大化终端'"
            :title="maximized ? '还原终端' : '最大化终端'"
            :aria-pressed="maximized"
            @click="maximized = !maximized"
          >
            <FullscreenIcon :fullscreen="maximized" />
          </button>
          <button
            v-if="!compact || !ready"
            type="button"
            aria-label="断开终端"
            :disabled="ending"
            @click="endCurrent"
          >
            断开
          </button>
          <button type="button" aria-label="收起终端" title="收起终端，保持连接" @click="minimize">
            收起
          </button>
        </header>
        <div v-if="snapshot !== undefined" class="tools">
          <span>{{ note || (compact ? '长按选字' : '拖动选字') }}</span>
          <button type="button" @click="actions.selectAll()">全选</button>
          <button type="button" @mousedown="preserveFocus" @click="actions.clipboard(true)">复制选中</button>
          <button type="button" @click="actions.returnToShell()">返回终端</button>
        </div>
        <div v-else-if="!compact || management || error" class="terminal-options">
          <div v-if="compact && ready" class="manage-row">
            <span>{{ title }}</span>
            <button type="button" aria-label="断开终端" :disabled="ending" @click="endCurrent">断开</button>
          </div>
          <div class="tools">
            <slot v-if="ready || error" />
            <span :title="directory">{{
              directory
                ? directory === '已接回持久终端'
                  ? directory
                  : '起始目录 ' + directory
                : error
                  ? '连接未建立'
                  : '正在连接 SSH…'
            }}</span>
            <button
              v-if="!compact"
              type="button"
              :disabled="!ready"
              @pointerdown="preserveFocus"
              @mousedown="preserveFocus"
              @click="actions.virtualEnter()"
            >
              回车
            </button>
          </div>
          <div v-if="inspectable || (error && instance && slots.length)" class="inventory">
            <details>
              <summary>
                {{
                  inspectionError ||
                  (selectedSlot
                    ? '终端 ' +
                      selectedSlot.slot +
                      ' · ' +
                      terminalLabels[selectedSlot.state] +
                      ' · ' +
                      terminalTime(selectedSlot.confirmedAt)
                    : '正在核对持久终端…')
                }}
              </summary>
              <div class="inventory-rows">
                <div v-for="item of slots" :key="item.slot">
                  <span>终端 {{ item.slot }} · {{ terminalLabels[item.state] }}</span>
                  <span>上次确认 {{ terminalTime(item.confirmedAt) }}</span>
                </div>
                <small>仅显示前台活动。空闲不表示后台任务已完成。</small>
              </div>
            </details>
            <button
              type="button"
              :disabled="inspecting || ending"
              aria-label="刷新终端状态"
              @pointerdown="preserveFocus"
              @click="refreshTerminals"
            >
              {{ inspecting ? '核对中' : '刷新' }}
            </button>
          </div>
        </div>
        <textarea
          v-if="snapshot !== undefined"
          ref="output"
          aria-label="终端输出"
          class="copy-output"
          :value="snapshot"
          readonly
          spellcheck="false"
          @keydown.esc.prevent="actions.returnToShell()"
        ></textarea>
        <div v-show="snapshot === undefined" ref="host" class="screen" v-bind="screenEvents"></div>
        <textarea
          v-if="compact && snapshot === undefined"
          ref="keyboard"
          class="native-input"
          rows="1"
          aria-label="终端输入"
          inputmode="text"
          autocomplete="off"
          autocapitalize="off"
          autocorrect="off"
          :spellcheck="false"
          :disabled="!ready"
          tabindex="-1"
          v-bind="fieldEvents"
        ></textarea>
        <TerminalKeyboard
          v-if="compact && snapshot === undefined"
          :key="keyboardMode"
          :mode="keyboardMode"
          :disabled="!ready"
          :modifier="modifier"
          @change="actions.switchKeyboard"
          @press="actions.shortcut"
        />
        <div
          v-if="error || ((note || preferenceError) && snapshot === undefined)"
          role="status"
          class="notice"
        >
          {{ error ? (errors[error] ?? '终端连接已结束。') : note || preferenceError }}
          <button
            v-if="error === 'unsupported'"
            type="button"
            :disabled="inspecting"
            @click="emit('replace', true)"
          >
            新建临时终端
          </button>
          <button v-else-if="replacement" type="button" :disabled="inspecting" @click="emit('replace')">
            {{ replacement }}
          </button>
          <button v-else-if="error && instance && error !== 'slot'" type="button" @click="connect()">
            接回终端
          </button>
          <button v-if="error === 'directory'" type="button" @click="connect(true)">使用账号默认目录</button>
          <button v-else-if="error" type="button" @click="disconnect()">关闭</button>
        </div>
      </div>
      <div
        v-if="preview"
        class="paste-backdrop"
        @click.self="actions.confirmPaste('cancel')"
        @keydown.esc.prevent="actions.confirmPaste('cancel')"
      >
        <div role="dialog" aria-label="确认粘贴" class="paste">
          <strong>确认粘贴</strong>
          <span class="warning">换行或控制字符可能立即执行命令。「不再提示」会同步到其他设备。</span>
          <pre dir="auto">{{ preview }}</pre>
          <div class="paste-actions">
            <label><input v-model="skipPrompt" type="checkbox" />不再提示</label>
            <button type="button" @click="actions.confirmPaste('cancel')">取消</button>
            <button type="button" class="confirm" @click="actions.confirmPaste('send')">原样发送</button>
          </div>
        </div>
      </div>
    </section>
  </Teleport>
</template>
<style scoped>
.ssh-terminal {
  position: fixed;
  z-index: 45;
  background: #101721;
  color: #e2e9ef;
  border: 1px solid #455362;
  border-radius: 12px;
  box-shadow: 0 12px 40px #0004;
  font: 14px/1.4 system-ui;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  resize: both;
  left: 16vw;
  top: 14vh;
  width: min(68vw, 980px);
  height: 64vh;
  min-width: min(360px, 100vw);
  min-height: min(220px, 100dvh);
  max-width: 100vw;
  max-height: 100dvh;
}
.ssh-terminal[inert] {
  /* Keep the live terminal below the workspace panels, drawer and modal scrims. */
  z-index: 24;
}
.ssh-terminal.maximized {
  inset: 0;
  width: 100vw !important;
  height: 100dvh !important;
  resize: none;
  border-radius: 0;
}
header,
.tools,
.inventory {
  display: flex;
  gap: 6px;
}
header,
.tools {
  align-items: center;
  padding: 4px 10px;
}
header {
  background: #192330;
  cursor: move;
  touch-action: none;
  user-select: none;
}
header strong,
.tools span {
  flex: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tools,
.inventory {
  font-size: 12px;
  color: #c4d0de;
  background: #141e2b;
}
.tools :slotted(button) {
  color: inherit;
  border: 1px solid #547188;
  background: transparent;
  border-radius: 6px;
  min-width: 34px;
  min-height: 32px;
}
.tools :slotted(button[aria-pressed='true']) {
  background: #225372;
  color: #fff;
}
.inventory {
  align-items: flex-start;
  padding: 0 10px 4px;
}
.inventory details {
  min-width: 0;
  flex: 1;
}
.inventory summary {
  cursor: pointer;
  padding-block: 8px;
}
.inventory-rows {
  max-height: min(136px, 18dvh);
  overflow-y: auto;
}
.inventory-rows > div {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  padding-block: 4px;
}
.copy-output {
  flex: 1;
  min-height: 0;
  width: 100%;
  padding: 8px;
  box-sizing: border-box;
  resize: none;
  border: 0;
  font: 16px/1.4 monospace;
}
.copy-output,
.paste pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: #101721;
  color: #e2e9ef;
}
.screen {
  flex: 1;
  min-height: 0;
  padding: 5px 8px;
  /* The previous xterm grid can outlive a viewport resize until the next fit. */
  overflow: clip;
}
.ssh-terminal button:not(.header-more) {
  background: transparent;
  border: 1px solid #465667;
  color: inherit;
  padding: 5px 9px;
  min-height: 32px;
  border-radius: 6px;
  cursor: pointer;
}
.ssh-terminal button:not(.header-more):hover {
  background: #304154;
}
.ssh-terminal button:focus-visible {
  outline: 2px solid #8de4c2;
  outline-offset: -2px;
}
.terminal-content,
.terminal-options {
  display: contents;
}
.notice {
  padding: 12px;
  background: #192330;
}
.paste-backdrop {
  position: absolute;
  inset: 0;
  z-index: 10;
  display: grid;
  place-items: center;
  grid-template: minmax(0, 1fr) / minmax(0, 1fr);
  padding: 12px;
  background: #03080e80;
}
.paste {
  width: min(100%, 380px);
  max-height: 100%;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border: 1px solid #455362;
  border-radius: 14px;
  background: #192330;
  box-shadow: 0 10px 32px #0006;
  overflow: auto;
}
.paste strong {
  font-size: 16px;
}
.paste .warning {
  color: #f4cc89;
  font-size: 13px;
}
.paste pre {
  margin: 0;
  overflow: auto;
  max-height: min(28dvh, 150px);
  min-height: 24px;
  padding: 9px;
  border-radius: 7px;
  font: 13px/1.5 monospace;
}
.paste-actions {
  display: flex;
  gap: 6px;
  justify-content: flex-end;
  flex-wrap: wrap;
}
.paste-actions label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-right: auto;
  min-height: 36px;
  cursor: pointer;
  font-size: 13px;
}
.paste-actions input {
  margin: 0;
  width: 16px;
  height: 16px;
  accent-color: #8de4c2;
}
.paste-actions button {
  padding: 6px 8px;
  min-height: 36px;
  font-size: 13px;
}
.paste-actions .confirm {
  color: #101721;
  background: #8de4c2;
  border-color: #8de4c2;
}
.paste-actions .confirm:hover {
  background: #adeeda;
}
.ssh-terminal.compact {
  min-width: 0;
  min-height: 0;
  resize: none;
  border-radius: 0;
  box-sizing: border-box;
  padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom)
    env(safe-area-inset-left);
}
.compact header {
  cursor: default;
  padding-inline: 6px;
  gap: 4px;
}
.compact header button:not(.header-more) {
  min-height: 40px;
  padding-inline: 7px;
}
.compact header .manage:not(.header-more) {
  padding-inline: 4px;
  border: none;
  color: #69e6ed;
}
.compact .terminal-options {
  display: block;
  max-height: 45%;
  overflow: auto;
  background: #141e2b;
}
.manage-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  overflow-wrap: anywhere;
  padding: 5px 10px;
}
.manage-row button:not(.header-more) {
  flex-shrink: 0;
  color: #ffadbc;
}
.compact .tools {
  flex-wrap: wrap;
}
.compact .tools span {
  flex-basis: 100%;
  overflow-wrap: anywhere;
  white-space: normal;
}
.compact .notice {
  max-height: 25%;
  overflow: auto;
  padding: 6px;
}
header button,
header span {
  flex: none;
  white-space: nowrap;
}
.compact .screen :deep(.xterm-rows) {
  pointer-events: auto;
}
.copy-output,
.compact .screen :deep(.xterm-rows),
.compact .screen :deep(.xterm-rows *) {
  -webkit-user-select: text;
  user-select: text;
  -webkit-touch-callout: default;
}
.compact .screen :deep(textarea) {
  font-size: 16px !important;
}
.native-input {
  font-size: 16px;
  padding: 0;
  border: 0;
  resize: none;
  position: absolute;
  bottom: 44px;
  left: 8px;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
}
</style>
