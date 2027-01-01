import { nextTick, onMounted, ref, type Ref, useTemplateRef } from 'vue'
import type { createTerminalChannel } from '../../application/realtime/terminalChannel'
import type { createTerminalRenderer } from './terminalRenderer'
import type { useTerminalViewport } from './useTerminalViewport'
import { terminalSelection } from './terminalSelection'
import { terminalResumeCommand, type ResumeEndpoint } from '../../domain/terminalResume'
import { keys, editKeys, nativeKeys, needsReview } from '../../domain/terminalKeys'
type Actions = {
  resumeId?: string
  readEndpoint: (signal: AbortSignal) => Promise<ResumeEndpoint>
  verifySensitive: (signal: AbortSignal) => Promise<boolean>
  blocked: boolean
  terminalPasteEnter: boolean
}
type InputPane = {
  ready: Ref<boolean>
  hidden: Ref<boolean>
  note: Ref<string>
  confirmSystemPaste: Ref<boolean>
  signal: AbortSignal
}

/** One input stream per pane, shared by xterm, the native IME, the command
 * keyboard, explicit resume and the system clipboard. Never queue input. */
export function useTerminalInput(
  props: Actions,
  { term, attach }: ReturnType<typeof createTerminalRenderer>,
  channel: Pick<ReturnType<typeof createTerminalChannel>, 'write' | 'token' | 'resize'>,
  {
    compact,
    frame,
    host,
    layout,
  }: Pick<ReturnType<typeof useTerminalViewport>, 'compact' | 'frame' | 'host' | 'layout'>,
  { ready, hidden, note, confirmSystemPaste, signal }: InputPane,
) {
  const skipPrompt = ref(false)
  const preview = ref('')
  const snapshot = ref<string>()
  const output = useTemplateRef<HTMLTextAreaElement>('output')
  // Paste and resume share the same input stream. Either operation, a later
  // keystroke or a keyboard switch retires any earlier asynchronous input.
  let inputVersion = 0
  const modifier = ref('')
  const keyboardMode = ref<'read' | 'command' | 'system'>('read')
  const management = ref(false)
  function input(data: string) {
    const key = modifier.value
    modifier.value = ''
    if (key === 'Ctrl' && (data === 'v' || data === 'V')) {
      void clipboard(false, false)
      return
    }
    if (key === 'Ctrl' && /^[A-Za-z@[\]\\^_]$/.test(data)) data = String.fromCharCode(data.charCodeAt(0) & 31)
    if (key === 'Alt') data = '\x1b' + data
    sendText(data)
    if (data === '\r') keyboard.value?.blur()
  }
  function virtualEnter() {
    // Never submit a partial IME candidate or open the soft keyboard just to close it.
    if (imePending()) return
    modifier.value = ''
    flushKeyboard()
    input('\r')
    if (!compact.value) focus()
  }
  function shortcut(key: string) {
    if (!canType() || imePending()) return
    if (key === '回车') return virtualEnter()
    if (key === 'Ctrl' || key === 'Alt') {
      inputVersion++
      modifier.value = modifier.value === key ? '' : key
      return
    }
    if (key === 'Ctrl+C') modifier.value = ''
    input(keys[key] ?? key)
  }
  const keyboard = useTemplateRef<HTMLTextAreaElement>('keyboard')
  let composing = false
  let commitTimer: number | undefined
  const imePending = () => composing || commitTimer !== undefined

  const { cancelHold, listeners } = terminalSelection(
    term,
    host,
    keyboard,
    compact,
    () => props.blocked || hidden.value,
  )
  function canType() {
    return ready.value && !hidden.value && !props.blocked && !preview.value && snapshot.value === undefined
  }
  function switchKeyboard(mode: typeof keyboardMode.value) {
    if (!compact.value || !canType() || imePending()) return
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
    if (imePending()) return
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
    const code = editKeys[e.inputType]
    if (code && e.cancelable) specialKey(e, code)
  }
  function specialKey(e: Event, code: string) {
    e.preventDefault()
    if (commitTimer !== undefined) return
    flushKeyboard()
    input(code)
  }
  function nativeKey(e: KeyboardEvent) {
    if (!nativeActive() || composing || e.isComposing || e.keyCode === 229) return
    const code = nativeKeys[e.key]
    if (code) specialKey(e, code)
    else if (e.ctrlKey && !e.metaKey && /^[a-z]$/i.test(e.key)) {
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
  const resuming = ref(false)
  async function resumeSession() {
    const id = props.resumeId
    if (!id || !canType() || resuming.value || imePending()) return
    modifier.value = ''
    const ws = channel.token()
    const version = ++inputVersion
    const valid = () =>
      channel.token() === ws && canType() && props.resumeId === id && version === inputVersion
    const signal = AbortSignal.timeout(12000)
    resuming.value = true
    try {
      const command = terminalResumeCommand(id, await props.readEndpoint(signal))
      if (!valid() || !(await props.verifySensitive(signal)) || !valid()) return
      sendText(command + '\r')
      keyboard.value?.blur()
      if (!compact.value) focus()
    } catch {
      if (valid()) note.value = '无法获取恢复命令，请检查连接后重试。'
    } finally {
      resuming.value = false
    }
  }
  function sendText(text: string) {
    send(new TextEncoder().encode(text))
  }
  function send(bytes: Uint8Array) {
    inputVersion++
    if (canType() && channel.write(bytes)) note.value = ''
  }
  function paste(text: string, fromButton = false) {
    if (!canType() || !text || imePending()) return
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
    const ws = channel.token()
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
        if (!canType() || imePending()) return
        // Safari does not always focus a tapped button. Keep the terminal as the input target.
        modifier.value = ''
        focus()
        const version = ++inputVersion
        const text = await navigator.clipboard.readText()
        if (
          version !== inputVersion ||
          !ws ||
          channel.token() !== ws ||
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

  function retireInput(clear = true) {
    cancelHold()
    dismissControls()
    if (clear) {
      snapshot.value = undefined
      preview.value = ''
    }
  }
  function resetModifier() {
    modifier.value = ''
  }
  onMounted(() => {
    attach(host.value!, compact, input, send, channel.resize, () => void clipboard(true))

    window.addEventListener('blur', resetModifier, { signal })
  })
  const screenEvents = {
    onFocusout: resetKeyboard,
    ...listeners,
    onClick: () => {
      management.value = false
    },
  }
  const fieldEvents = {
    onInput: nativeInput,
    onBeforeinput: beforeInput,
    onKeydown: nativeKey,
    onBlur: nativeBlur,
  }
  const stopKey = (event: KeyboardEvent) => event.stopPropagation()
  const paneEvents = {
    onKeydown: stopKey,
    onKeyup: stopKey,
    onFocusout: resetModifier,
    onCompositionstartCapture: beginComposition,
    onCompositionendCapture: commitComposition,
    onKeydownCapture: preserveSystemPaste,
    onPasteCapture: onPaste,
  }
  return {
    actions: {
      selectAll: () => output.value?.select(),
      clipboard,
      shortcut,
      switchKeyboard,
      virtualEnter,
      toggleManagement,
      returnToShell,
      confirmPaste,
      resumeSession,
    },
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
  }
}
