<script setup lang="ts">
import { media } from '../../shared/browser/media'
import type { TerminalPort, TerminalHandshake } from '../../ports/terminal'
import FullscreenIcon from '../../shared/ui/FullscreenIcon.vue'
import TerminalKeyboard from './TerminalKeyboard.vue'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { terminalResumeCommand, type ResumeEndpoint } from '../../terminalResume'
import type { SessionRef } from '../../domain/scope'
import type { TerminalSlot } from '../../domain/session'
import { controlOnlyMessage, readTerminalSlots, terminalLabels, terminalTime } from './terminalStatus'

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
const host = ref<HTMLElement>()
const frame = ref<HTMLElement>()
const hidden = ref(false)
const maximized = ref(false)
const title = ref(props.scope.label)
const directory = ref('')
const ready = ref(false)
const inspectable = ref(false)
const inspecting = ref(false)
const inspectionError = ref('')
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
const skipPrompt = ref(false)
const preview = ref('')
const snapshot = ref<string>()
const output = ref<HTMLTextAreaElement>()
const needsReview = (text: string) => /[\r\n\u2028\u2029]|[\x00-\x08\x0b-\x1f\x7f]/.test(text)
// Paste and resume share the same input stream. Either operation, a later
// keystroke or a keyboard switch retires any earlier asynchronous input.
let inputVersion = 0
const pageId = props.page
const paneId = crypto.randomUUID()
const fit = new FitAddon()
const term = new Terminal({
  fontSize: 14,
  scrollback: 5000,
  cursorBlink: true,
  linkHandler: null,
  theme: { background: '#101721', foreground: '#e2e9ef', cursor: '#8de4c2' },
  screenReaderMode: false,
})
const previous = document.activeElement
const lifecycle = new AbortController()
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
let socket: WebSocket | null = null
let observer: ResizeObserver
let pending = 0
let animation = 0
const position = ref<{ left: string; top: string }>()
const mobile = matchMedia(media.terminal)
const compact = ref(mobile.matches)
const viewport = ref<Record<string, string>>({})
const placement = computed(() =>
  compact.value ? viewport.value : maximized.value ? undefined : position.value,
)
const modifier = ref('')
const keyboardMode = ref<'read' | 'command' | 'system'>('read')
const management = ref(false)
const keys: Record<string, string> = {
  'Ctrl+C': '\x03',
  Esc: '\x1b',
  Tab: '\t',
  Home: '\x1b[H',
  End: '\x1b[F',
  退格: '\x7f',
  '←': '\x1b[D',
  '↑': '\x1b[A',
  '↓': '\x1b[B',
  '→': '\x1b[C',
}
function input(data: string) {
  const key = modifier.value
  modifier.value = ''
  if (key === 'Ctrl' && (data === 'v' || data === 'V')) {
    void clipboard(false, false)
    return
  }
  if (key === 'Ctrl' && /^[A-Za-z@[\]\\^_]$/.test(data)) data = String.fromCharCode(data.charCodeAt(0) & 31)
  if (key === 'Alt') data = '\x1b' + data
  send(new TextEncoder().encode(data))
  if (data === '\r') keyboard.value?.blur()
}
function virtualEnter() {
  // Never submit a partial IME candidate or open the soft keyboard just to close it.
  if (composing || commitTimer !== undefined) return
  modifier.value = ''
  flushKeyboard()
  input('\r')
  if (!compact.value) focus()
}
function shortcut(key: string) {
  if (!canType() || composing || commitTimer !== undefined) return
  if (key === '回车') return virtualEnter()
  if (key === 'Ctrl' || key === 'Alt') {
    inputVersion++
    modifier.value = modifier.value === key ? '' : key
    return
  }
  if (key === 'Ctrl+C') modifier.value = ''
  input(keys[key] ?? key)
}
function historyEntry() {
  if (compact.value && !hidden.value && history.state?.terminalPage !== pageId)
    history.pushState({ ...history.state, terminalPage: pageId }, '')
}
function pop() {
  if (history.state?.terminalPage === pageId && !history.state?.directoryPicker) history.back()
}
function viewportChanged() {
  if (compact.value !== mobile.matches) {
    dismissControls()
    compact.value = mobile.matches
    if (compact.value) term.blur()
  }
  const v = window.visualViewport
  viewport.value = {
    left: (v?.offsetLeft ?? 0) + 'px',
    top: (v?.offsetTop ?? 0) + 'px',
    width: (v?.width ?? innerWidth) + 'px',
    height: (v?.height ?? innerHeight) + 'px',
  }
  historyEntry()
  layout()
}

const keyboard = ref<HTMLTextAreaElement>()
let composing = false
let commitTimer: number | undefined

// Keep native touch selection on the rendered rows. A visual wrap isn't a shell newline.
function copyRows(event: ClipboardEvent) {
  const rows = host.value?.querySelector('.xterm-rows')
  const selection = window.getSelection()
  if (!compact.value || !rows || !event.clipboardData || !selection?.rangeCount || selection.isCollapsed)
    return
  const range = selection.getRangeAt(0)
  if (!rows.contains(range.startContainer) || !rows.contains(range.endContainer)) return
  const buffer = term.buffer.active
  const parts: string[] = []
  for (const [index, row] of Array.from(rows.children).entries()) {
    if (!range.intersectsNode(row)) continue
    const piece = range.cloneRange()
    if (!row.contains(range.startContainer)) piece.setStart(row, 0)
    if (!row.contains(range.endContainer)) piece.setEnd(row, row.childNodes.length)
    if (parts.length && !buffer.getLine(buffer.viewportY + index)?.isWrapped) parts.push('\n')
    parts.push(piece.toString())
  }
  if (!parts.length) return
  event.clipboardData.setData('text/plain', parts.join(''))
  event.preventDefault()
  event.stopPropagation()
}
// Give the OS first chance to show its selection handles and Copy menu.
let holdTimer: number | undefined
let held = false
function cancelHold() {
  clearTimeout(holdTimer)
}
function startHold(event: TouchEvent) {
  held = false
  cancelHold()
  if (!compact.value || event.touches.length !== 1) return
  const { clientX: x, clientY: y } = event.touches[0]
  const row = (event.target as Element).closest('.xterm-rows > div')
  if (!row) return
  holdTimer = window.setTimeout(() => {
    held = true
    const selection = window.getSelection()
    if (!selection?.isCollapsed || props.blocked || hidden.value || !compact.value || !row.isConnected) return
    const range = document.caretRangeFromPoint?.(x, y)
    if (!range || !row.contains(range.startContainer)) return
    selection.removeAllRanges()
    selection.addRange(range)
    selection.modify('move', 'backward', 'word')
    selection.modify('extend', 'forward', 'word')
  }, 650)
}
function preserveSelection(event: MouseEvent) {
  if (!compact.value) {
    // Expose the selection before the browser hit-tests the context menu.
    const field = term.textarea
    if (event.button === 2 && field?.offsetParent && term.hasSelection()) {
      const rect = field.offsetParent.getBoundingClientRect()
      Object.assign(field.style, {
        left: event.clientX - rect.left - 10 + 'px',
        top: event.clientY - rect.top - 10 + 'px',
        width: '20px',
        height: '20px',
        zIndex: '1000',
      })
      field.value = term.getSelection()
      field.focus({ preventScroll: true })
      field.select()
    }
    return
  }
  // A compatibility mouse event after touchend would collapse the new selection.
  if (held || document.activeElement === keyboard.value) event.preventDefault()
  event.stopPropagation()
}
function canType() {
  return ready.value && !hidden.value && !props.blocked && !preview.value && snapshot.value === undefined
}
function switchKeyboard(mode: typeof keyboardMode.value) {
  if (!compact.value || !canType() || composing || commitTimer !== undefined) return
  inputVersion++
  management.value = false
  modifier.value = ''
  keyboardMode.value = mode
  if (mode === 'system') {
    // Focus synchronously inside this gesture. No focus changes on a terminal tap or shortcut.
    resetKeyboard()
    keyboard.value?.focus({ preventScroll: true })
  } else keyboard.value?.blur()
}
function dismissControls() {
  inputVersion++
  management.value = false
  keyboardMode.value = 'read'
  modifier.value = ''
  keyboard.value?.blur()
  resetKeyboard()
}
function toggleManagement() {
  if (composing || commitTimer !== undefined) return
  const open = !management.value
  dismissControls()
  management.value = open
}
function nativeBlur() {
  if (keyboardMode.value === 'system') keyboardMode.value = 'read'
  resetKeyboard()
}
function resetKeyboard() {
  clearTimeout(commitTimer)
  commitTimer = undefined
  composing = false
  if (keyboard.value) keyboard.value.value = ''
}
function nativeActive() {
  return keyboardMode.value === 'system' && document.activeElement === keyboard.value && canType()
}
function flushKeyboard() {
  const field = keyboard.value
  if (!field || composing || !nativeActive()) return
  const text = field.value
  field.value = ''
  if (!text) return
  if (/[\r\n\x00-\x1f\x7f\u2028\u2029]/.test(text)) paste(text)
  else input(text)
}
function beginComposition() {
  if (compact.value && !nativeActive()) return
  // Composition begins before the first committed character reaches send().
  inputVersion++
  composing = true
}
function commitComposition() {
  if (!composing) return
  composing = false
  if (!compact.value) return // xterm commits desktop input itself.
  // WebKit and Chromium deliver the final input on different sides of compositionend.
  commitTimer = window.setTimeout(() => {
    commitTimer = undefined
    flushKeyboard()
  }, 0)
}
function nativeInput(e: Event) {
  if (!(e as InputEvent).isComposing && commitTimer === undefined) flushKeyboard()
}
function beforeInput(e: InputEvent) {
  if (!nativeActive() || composing || e.isComposing) return
  if (e.inputType === 'insertFromPaste' || e.inputType === 'insertFromDrop') {
    // A non-cancelable edit will arrive through input. Consume it there only.
    if (!e.cancelable) return
    const text = e.dataTransfer?.getData('text/plain') || e.data
    if (!text) return
    e.preventDefault()
    paste(text)
    return
  }
  const code = (
    {
      deleteContentBackward: '\x7f',
      deleteContentForward: '\x1b[3~',
      insertLineBreak: '\r',
      insertParagraph: '\r',
    } as Record<string, string>
  )[e.inputType]
  if (code && e.cancelable) {
    e.preventDefault()
    if (commitTimer !== undefined) return
    flushKeyboard()
    input(code)
  }
}
function nativeKey(e: KeyboardEvent) {
  if (!nativeActive() || composing || e.isComposing || e.keyCode === 229) return
  const code = (
    {
      Enter: '\r',
      Backspace: '\x7f',
      Escape: keys.Esc,
      Tab: keys.Tab,
      ArrowUp: keys['↑'],
      ArrowDown: keys['↓'],
      ArrowLeft: keys['←'],
      ArrowRight: keys['→'],
    } as Record<string, string>
  )[e.key]
  if (code) {
    e.preventDefault()
    if (commitTimer !== undefined) return
    flushKeyboard()
    input(code)
  } else if (e.ctrlKey && !e.metaKey && /^[a-z]$/i.test(e.key)) {
    e.preventDefault()
    input(String.fromCharCode(e.key.charCodeAt(0) & 31))
  }
}
function focus() {
  if (snapshot.value !== undefined || hidden.value || props.blocked || preview.value) return
  if (compact.value) {
    if (document.activeElement !== keyboard.value) frame.value?.focus({ preventScroll: true })
  } else term.focus()
}
function layout() {
  cancelAnimationFrame(animation)
  animation = requestAnimationFrame(() => {
    if (!host.value?.clientWidth || !host.value.clientHeight) return
    fit.fit()
    if (!compact.value && position.value && !maximized.value && frame.value) {
      const box = frame.value.getBoundingClientRect()
      move(box.left, box.top)
    }
  })
}
function move(left: number, top: number) {
  if (!frame.value) return
  position.value = {
    left: Math.max(0, Math.min(left, window.innerWidth - frame.value.offsetWidth)) + 'px',
    top: Math.max(0, Math.min(top, window.innerHeight - frame.value.offsetHeight)) + 'px',
  }
}
function drag(e: PointerEvent) {
  if (
    compact.value ||
    maximized.value ||
    !frame.value ||
    e.button !== 0 ||
    (e.target as Element).closest('button')
  )
    return
  const bar = e.currentTarget as HTMLElement
  const box = frame.value.getBoundingClientRect()
  bar.setPointerCapture(e.pointerId)
  bar.onpointermove = (event) =>
    move(box.left + event.clientX - e.clientX, box.top + event.clientY - e.clientY)
  bar.onlostpointercapture = () => {
    bar.onpointermove = null
  }
}
function restoreFocus() {
  if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true })
}
function hide() {
  stopInspection()
  cancelHold()
  snapshot.value = undefined
  dismissControls()
  hidden.value = true
  preview.value = ''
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
  cancelHold()
  snapshot.value = undefined
  dismissControls()
  const ws = socket
  socket = null
  ready.value = false
  preview.value = ''
  if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'close' }))
  ws?.close()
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
  if (socket?.readyState !== WebSocket.OPEN) return fail('unknown')
  ending.value = true
  ready.value = false
  socket.send(JSON.stringify({ type: 'end', instance: props.instance }))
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
const resuming = ref(false)
watch(
  () => props.blocked,
  (blocked) => {
    if (!blocked) return
    stopInspection()
    cancelHold()
    dismissControls()
    term.blur()
  },
)
async function resumeSession() {
  const id = props.resumeId
  if (!id || !canType() || resuming.value || composing || commitTimer !== undefined) return
  modifier.value = ''
  const ws = socket
  const version = ++inputVersion
  const valid = () => socket === ws && canType() && props.resumeId === id && version === inputVersion
  const signal = AbortSignal.timeout(12000)
  resuming.value = true
  try {
    const command = terminalResumeCommand(id, await props.readEndpoint(signal))
    if (!valid() || !(await props.verifySensitive(signal)) || !valid()) return
    send(new TextEncoder().encode(command + '\r'))
    keyboard.value?.blur()
    if (!compact.value) focus()
  } catch {
    if (valid()) note.value = '无法获取恢复命令，请检查连接后重试。'
  } finally {
    resuming.value = false
  }
}
function send(bytes: Uint8Array) {
  inputVersion++
  const ws = socket
  if (
    snapshot.value !== undefined ||
    !ready.value ||
    ws?.readyState !== WebSocket.OPEN ||
    props.blocked ||
    hidden.value ||
    preview.value
  )
    return
  if (ws.bufferedAmount + bytes.length > 1048576) {
    fail('capacity')
    return
  }
  note.value = ''
  for (let i = 0; i < bytes.length; i += 32768) ws.send(bytes.slice(i, i + 32768))
}
let inspector: AbortController | undefined
let inspectTimer: number | undefined
function stopInspection() {
  clearTimeout(inspectTimer)
  inspector?.abort()
  inspector = undefined
  inspecting.value = false
}
function receiveInspection(value: unknown) {
  stopInspection()
  const rows = readTerminalSlots(value)
  if (!rows) {
    inspectionError.value = '状态未知，已保留上次记录。'
    return
  }
  inspectionError.value = ''
  emit('inventory', rows)
  const current = rows.find((s) => s.slot === props.slotNumber)
  if (current && props.instance) {
    if (ready.value && (current.instance !== props.instance || current.state === 'ended')) fail('slot')
    emit('status', terminalLabels[current.state])
  }
}
async function refreshTerminals() {
  if (hidden.value || props.blocked || inspecting.value || ending.value) return
  inspecting.value = true
  inspectionError.value = ''
  if (ready.value && inspectable.value && socket?.readyState === WebSocket.OPEN) {
    inspectTimer = window.setTimeout(() => receiveInspection(null), 16000)
    socket.send(JSON.stringify({ type: 'inspect' }))
    return
  }
  // A displaced or disconnected pane may inspect its slot without opening a PTY.
  const controller = (inspector = new AbortController())
  try {
    const rows = await props.scope.transport.inspect(props.scope, props.device, controller.signal)
    if (!controller.signal.aborted) receiveInspection(rows)
  } catch (err) {
    if (controller.signal.aborted) return
    if (err instanceof Error && err.message === 'changed') return disconnect()
    receiveInspection(null)
  }
}
function connect(defaultDirectory = false) {
  if (socket) return
  if (props.blocked) return disconnect()
  stopInspection()
  error.value = ''
  note.value = ''
  const ws = defaultDirectory ? props.scope.transport.connect(props.device) : props.scope.pending.take()
  socket = ws
  ws.binaryType = 'arraybuffer'
  const sendOpen = () => {
    if (ws !== socket) return
    const { target, threadId, epoch } = props.scope
    ws.send(
      JSON.stringify({
        type: 'open',
        pageId: paneId,
        slot: props.slotNumber,
        instance: props.instance,
        targetId: target,
        threadId,
        epoch,
        cols: term.cols,
        rows: term.rows,
        defaultDirectory,
      }),
    )
  }
  ws.onmessage = (e) => {
    if (socket !== ws) return
    if (e.data instanceof ArrayBuffer) {
      if (ending.value) return
      if (!ready.value || pending + e.data.byteLength > 1048576) {
        fail('capacity')
        return
      }
      const bytes = new Uint8Array(e.data)
      pending += bytes.length
      term.write(bytes, () => {
        pending -= bytes.length
      })
      return
    }
    let msg
    try {
      msg = JSON.parse(e.data)
    } catch {
      fail('frame')
      return
    }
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
  ws.onclose = () => {
    if (socket === ws) fail('closed')
  }
  if (ws.readyState === WebSocket.OPEN) sendOpen()
  else if (ws.readyState === WebSocket.CONNECTING) ws.onopen = sendOpen
  else fail('connection')
}
function paste(text: string, fromButton = false) {
  if (!canType() || !text || composing || commitTimer !== undefined) return
  inputVersion++
  modifier.value = ''
  if (text.length > 262144) {
    note.value = '粘贴内容过长，请分段粘贴。'
    return
  }
  const enter = fromButton && props.terminalPasteEnter && !/[\r\n]$/.test(text)
  if (!fromButton && confirmSystemPaste.value && needsReview(text)) {
    skipPrompt.value = false
    preview.value = text
    term.blur()
    void nextTick(() => frame.value?.querySelector<HTMLButtonElement>('.paste button')?.focus())
  } else writePaste(text, enter)
}
function writePaste(text: string, enter: boolean) {
  if (!text || !ready.value || props.blocked || hidden.value) return
  term.paste(text)
  // The Enter key must be outside xterm's bracketed paste sequence.
  if (enter) input('\r')
}
function preserveSystemPaste(e: KeyboardEvent) {
  // Let the browser deliver a single paste event. Sending ^V to the PTY first
  // would quote the leading ESC of the shell's bracketed paste sequence.
  if (
    !e.altKey &&
    (((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === 'v' || e.code === 'KeyV')) ||
      (e.shiftKey && e.key === 'Insert'))
  )
    e.stopPropagation()
}
function onPaste(e: ClipboardEvent) {
  e.preventDefault()
  e.stopImmediatePropagation()
  if (e.target === keyboard.value && !nativeActive()) return
  paste(e.clipboardData?.getData('text/plain') ?? '')
}
function confirmPaste(mode: 'cancel' | 'send') {
  const text = preview.value
  preview.value = ''
  if (mode === 'send' && text && ready.value && !props.blocked && !hidden.value) {
    writePaste(text, false)
    if (skipPrompt.value) confirmSystemPaste.value = false
  }
  void nextTick(focus)
}
// Freeze the rendered buffer only. Preserve hard line breaks, not xterm's soft wraps.
function selectOutput() {
  dismissControls()
  term.blur()
  note.value = ''
  const buffer = term.buffer.active
  const lines: string[] = []
  for (let i = 0; i < buffer.length; i++) {
    const line = buffer.getLine(i)
    if (!line) continue
    if (i && !line.isWrapped) lines.push('\n')
    lines.push(line.translateToString(!buffer.getLine(i + 1)?.isWrapped))
  }
  snapshot.value = lines.join('').replace(/\n+$/, '')
  void nextTick(() => {
    const el = output.value
    if (el) el.scrollTop = el.scrollHeight
  })
}
function returnToShell() {
  snapshot.value = undefined
  note.value = ''
  void nextTick(() => {
    layout()
    focus()
  })
}
async function clipboard(copy: boolean, fromButton = true) {
  const ws = socket
  try {
    if (copy) {
      const el = output.value
      const text = el ? el.value.slice(el.selectionStart, el.selectionEnd) : term.getSelection()
      if (!el && !text) return selectOutput()
      if (!text) {
        note.value = '请先选中要复制的内容'
        return
      }
      await navigator.clipboard.writeText(text)
      note.value = '已复制'
    } else {
      if (!canType() || composing || commitTimer !== undefined) return
      // Safari does not always focus a tapped button. Keep the terminal as the input target.
      modifier.value = ''
      focus()
      const version = ++inputVersion
      const text = await navigator.clipboard.readText()
      if (
        version !== inputVersion ||
        !ws ||
        socket !== ws ||
        !canType() ||
        !frame.value?.contains(document.activeElement)
      )
        return
      if (text) paste(text, fromButton)
      else note.value = '剪贴板中没有文本。'
    }
  } catch {
    note.value = '剪贴板不可用，请使用系统复制或粘贴。'
  }
}
onMounted(() => {
  term.loadAddon(fit)
  term.open(host.value!)
  term.parser.registerOscHandler(52, () => true)
  term.parser.registerOscHandler(8, () => true)
  term.attachCustomKeyEventHandler((event) => {
    if (
      compact.value ||
      !event.ctrlKey ||
      !event.shiftKey ||
      event.altKey ||
      event.metaKey ||
      event.key.toLowerCase() !== 'c'
    )
      return true
    event.preventDefault()
    if (event.type === 'keydown' && !event.repeat) void clipboard(true)
    return false
  })
  term.onData(input)
  const options = { signal: lifecycle.signal }
  window.addEventListener(
    'popstate',
    () => {
      if (!hidden.value && compact.value && history.state?.terminalPage !== pageId) minimize()
    },
    options,
  )
  window.visualViewport?.addEventListener('resize', viewportChanged, options)
  window.visualViewport?.addEventListener('scroll', viewportChanged, options)
  window.addEventListener(
    'blur',
    () => {
      modifier.value = ''
    },
    options,
  )
  mobile.addEventListener('change', viewportChanged, options)
  viewportChanged()
  term.onBinary((data) => send(Uint8Array.from(data, (c) => c.charCodeAt(0))))
  term.onResize(({ cols, rows }) => {
    if (ready.value && socket?.readyState === WebSocket.OPEN)
      socket.send(JSON.stringify({ type: 'resize', cols, rows }))
  })
  observer = new ResizeObserver(layout)
  observer.observe(host.value!)
  window.addEventListener('resize', viewportChanged, { signal: lifecycle.signal })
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
  observer?.disconnect()
  cancelAnimationFrame(animation)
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
      @focusout="modifier = ''"
      :style="placement"
      :inert="blocked"
      @compositionstart.capture="beginComposition"
      @compositionend.capture="commitComposition"
      @keydown.capture="preserveSystemPaste"
      @keydown.stop
      @keyup.stop
      @paste.capture="onPaste"
    >
      <div class="terminal-content" :inert="!!preview">
        <header @pointerdown="drag">
          <button
            v-if="compact && ready"
            type="button"
            class="manage"
            :aria-label="`终端 ${slotNumber} 管理`"
            :aria-expanded="management"
            @pointerdown.prevent
            @mousedown.prevent
            @click="toggleManagement"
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
            @pointerdown.prevent
            @mousedown.prevent
            @click="resumeSession"
          >
            {{ compact ? '恢复' : '恢复会话' }}
          </button>
          <button
            v-if="snapshot === undefined"
            type="button"
            :disabled="!ready"
            @pointerdown.prevent
            @mousedown.prevent
            @click="clipboard(false)"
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
          <button type="button" @click="output?.select()">全选</button>
          <button type="button" @mousedown.prevent @click="clipboard(true)">复制选中</button>
          <button type="button" @click="returnToShell">返回终端</button>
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
              @pointerdown.prevent
              @mousedown.prevent
              @click="virtualEnter"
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
              @pointerdown.prevent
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
          @keydown.esc.prevent="returnToShell"
        ></textarea>
        <div
          v-show="snapshot === undefined"
          ref="host"
          class="screen"
          @focusout="resetKeyboard"
          @touchstart.passive="startHold"
          @touchmove.passive="cancelHold"
          @touchend="cancelHold"
          @touchcancel="cancelHold"
          @mousedown.capture="preserveSelection"
          @copy.capture="copyRows"
          @click="management = false"
        ></div>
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
          @input="nativeInput"
          @beforeinput="beforeInput"
          @keydown="nativeKey"
          @blur="nativeBlur"
        ></textarea>
        <TerminalKeyboard
          v-if="compact && snapshot === undefined"
          :key="keyboardMode"
          :mode="keyboardMode"
          :disabled="!ready"
          :modifier="modifier"
          @change="switchKeyboard"
          @press="shortcut"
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
        @click.self="confirmPaste('cancel')"
        @keydown.esc.prevent="confirmPaste('cancel')"
      >
        <div role="dialog" aria-label="确认粘贴" class="paste">
          <strong>确认粘贴</strong>
          <span class="warning">换行或控制字符可能立即执行命令。「不再提示」会同步到其他设备。</span>
          <pre dir="auto">{{ preview }}</pre>
          <div class="paste-actions">
            <label><input v-model="skipPrompt" type="checkbox" />不再提示</label>
            <button type="button" @click="confirmPaste('cancel')">取消</button>
            <button type="button" class="confirm" @click="confirmPaste('send')">原样发送</button>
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
.tools {
  display: flex;
  align-items: center;
  padding: 4px 10px;
  gap: 6px;
  background: #192330;
}
header {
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
.tools {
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
  display: flex;
  align-items: flex-start;
  gap: 6px;
  background: #141e2b;
  color: #c4d0de;
  padding: 0 10px 4px;
  font-size: 12px;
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
  background: #101721;
  color: #e2e9ef;
  font: 16px/1.4 monospace;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  -webkit-user-select: text;
  user-select: text;
  -webkit-touch-callout: default;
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
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  margin: 0;
  overflow: auto;
  max-height: min(28dvh, 150px);
  min-height: 24px;
  padding: 9px;
  border-radius: 7px;
  background: #101721;
  color: #e2e9ef;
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
