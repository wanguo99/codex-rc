<script setup lang="ts">
import { rowDrag, type DragSlot } from './rowDrag'
import { backdropDismiss } from './backdropDismiss'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { copyText } from './clipboard'
import { INPUT_HISTORY_LIMIT, mergeInputHistory } from './composerHistory'
import { composerText } from './domain/composer'
import type { PromptLibrary } from './promptLibrary'
import { pastedFiles, readComposerClipboard } from './composerClipboard'
const draft = defineModel<string>({ required: true })
const templates = defineModel<string[]>('templates', { required: true })
const props = defineProps<{
  disabled: boolean
  placeholder: string
  canSendTemplate: boolean
  inputHistory: string[]
  loadInputHistory?: (initial: readonly string[], signal: AbortSignal) => Promise<string[]>
  hasOlderInputs?: boolean
  templateLibrary?: PromptLibrary
  libraryOnly?: boolean
  canPasteFiles?: boolean
  messageState?: ReturnType<typeof composerText>
}>()
const templateUnavailable = computed(
  () => !!props.templateLibrary && (!props.templateLibrary.ready.value || props.templateLibrary.busy.value),
)
const emit = defineEmits<{ keydown: [KeyboardEvent]; sendTemplate: [text: string]; pasteFiles: [Blob[]] }>()
const area = ref<HTMLTextAreaElement | null>(null)
const composing = ref(false)
const message = computed(() => props.messageState ?? composerText(draft.value))
const showTemplates = ref(false)
const addingTemplate = ref(false),
  templateDraft = ref(''),
  note = ref('')
const prompt = computed(() => composerText(templateDraft.value, 'prompt'))
const promptComposing = ref(false)
// Text equality cannot detect edits that were undone or an IME still composing.
let promptEdit = 0
function markPromptEdit() {
  promptEdit++
}
function startPromptComposition() {
  promptComposing.value = true
  markPromptEdit()
}
const templateTrigger = ref<HTMLButtonElement | null>(null)
const templateDialog = ref<HTMLElement | null>(null)
const templateEditor = ref<HTMLTextAreaElement | null>(null)
const pasteBusy = ref(false),
  cutBusy = ref(false),
  pasteNote = ref('')
let mounted = true
const historyPosition = ref(-1)
const historySnapshot = ref<string[]>([])
const historyNote = ref('')
const historyLoading = ref(false)
let historyAbort: AbortController | undefined
type Direction = HTMLTextAreaElement['selectionDirection']
let originalDraft: { text: string; start: number; end: number; direction: Direction } | null = null
let recalledText = ''
const olderChecked = ref(false)
const canReadOlder = computed(() => !!props.hasOlderInputs && !!props.loadInputHistory)
const canPrevious = computed(() => {
  if (props.disabled || historyLoading.value) return false
  if (historyPosition.value < 0) return props.inputHistory.length > 0 || canReadOlder.value
  return (
    historyPosition.value + 1 < historySnapshot.value.length ||
    (historySnapshot.value.length < INPUT_HISTORY_LIMIT && canReadOlder.value && !olderChecked.value)
  )
})
const canNext = computed(() => !props.disabled && (historyPosition.value >= 0 || historyLoading.value))

function resetRecall() {
  historyAbort?.abort()
  historyAbort = undefined
  historyLoading.value = false
  historyPosition.value = -1
  historySnapshot.value = []
  historyNote.value = ''
  originalDraft = null
  recalledText = ''
  olderChecked.value = false
}
function placeCaret(text: string, start = text.length, end = start, direction?: Direction) {
  void nextTick(() => {
    if (mounted && !props.disabled && draft.value === text)
      area.value?.setSelectionRange(start, end, direction)
  })
}
function showHistory(index: number) {
  const text = historySnapshot.value[index]
  if (text === undefined) return
  historyPosition.value = index
  recalledText = text
  draft.value = text
  historyNote.value = ''
  placeCaret(text)
}
function restoreDraft() {
  const saved = originalDraft
  resetRecall()
  if (!saved) return
  draft.value = saved.text
  placeCaret(saved.text, saved.start, saved.end, saved.direction)
}
async function olderInputs() {
  if (!props.loadInputHistory || !props.hasOlderInputs || olderChecked.value || historyLoading.value) return
  olderChecked.value = true
  const ctl = (historyAbort = new AbortController())
  historyLoading.value = true
  const prior = draft.value
  try {
    const entries = await props.loadInputHistory(historySnapshot.value, ctl.signal)
    if (ctl.signal.aborted || !mounted || props.disabled || draft.value !== prior) return
    historySnapshot.value = mergeInputHistory(historySnapshot.value, entries)
    if (historyPosition.value + 1 < historySnapshot.value.length) showHistory(historyPosition.value + 1)
    else historyNote.value = '没有更早的可用输入'
  } catch {
    if (!ctl.signal.aborted && draft.value === prior) {
      historyNote.value = '历史输入读取失败，可再次尝试'
      olderChecked.value = false
    }
  } finally {
    if (historyAbort === ctl) {
      historyAbort = undefined
      historyLoading.value = false
      if (historyPosition.value < 0 && !historySnapshot.value.length) originalDraft = null
    }
  }
}
// Physical keys and the touch buttons share one cursor, paging budget,
// saved draft and cancellation lifecycle.
function previousInput() {
  const input = area.value
  if (!input || props.disabled) return false
  if (historyLoading.value) return true
  if (historyPosition.value < 0) {
    historySnapshot.value = props.inputHistory.slice(0, INPUT_HISTORY_LIMIT)
    olderChecked.value = false
    if (!historySnapshot.value.length && !canReadOlder.value) return false
    originalDraft = {
      text: draft.value,
      start: input.selectionStart,
      end: input.selectionEnd,
      direction: input.selectionDirection,
    }
  }
  if (historyPosition.value + 1 < historySnapshot.value.length) showHistory(historyPosition.value + 1)
  else if (historySnapshot.value.length < INPUT_HISTORY_LIMIT) void olderInputs()
  return true
}
function nextInput() {
  if (!canNext.value) return false
  if (historyLoading.value) {
    historyAbort?.abort()
    historyAbort = undefined
    historyLoading.value = false
    olderChecked.value = false
  }
  if (historyPosition.value <= 0) restoreDraft()
  else showHistory(historyPosition.value - 1)
  return true
}
function composerKey(event: KeyboardEvent) {
  const input = area.value
  // Some mobile IMEs report 229 or only composition events when confirming a
  // candidate. Never treat that confirmation as a send or a history shortcut.
  if (composing.value || event.isComposing || event.keyCode === 229) {
    if (event.key === 'Escape') event.stopPropagation()
    return
  }
  const browsing = historyPosition.value >= 0
  if (
    input &&
    !props.disabled &&
    !event.isComposing &&
    event.keyCode !== 229 &&
    !event.shiftKey &&
    !event.ctrlKey &&
    !event.altKey &&
    !event.metaKey &&
    input.selectionStart === input.selectionEnd
  ) {
    let handled = false
    if (event.key === 'Escape' && (browsing || historyLoading.value)) {
      restoreDraft()
      handled = true
    } else if ((event.key === 'ArrowUp' || event.key === 'ArrowDown') && singleLine(input)) {
      handled = event.key === 'ArrowUp' ? previousInput() : nextInput()
    }
    if (handled) {
      event.preventDefault()
      event.stopPropagation()
      return
    }
  }
  emit('keydown', event)
}
function dismissKeyboard() {
  const input = area.value
  if (
    input &&
    !composing.value &&
    document.activeElement === input &&
    window.matchMedia('(max-width: 760px), (pointer: coarse)').matches
  )
    input.blur()
}
function focusInput() {
  area.value?.focus({ preventScroll: true })
}
defineExpose({ dismissKeyboard, composing, focusInput })
watch(draft, (value) => {
  if (originalDraft && value !== (historyPosition.value >= 0 ? recalledText : originalDraft.text))
    resetRecall()
})
watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) resetRecall()
  },
)
// Measure outside the chat flex layout. Resetting the visible textarea to
// height:auto before reading scrollHeight temporarily expands the transcript,
// clamps its scroll position and wakes the scroll/virtualization observers.
let ruler: HTMLTextAreaElement | undefined
let resizeObserver: ResizeObserver | undefined
let resizeFrame = 0
let measuredWidth = 0
let fitsOneLine = false
function singleLine(input: HTMLTextAreaElement) {
  if (!input.value) return true
  if (input.value.includes('\n')) return false
  // An arrow may arrive before the next resize frame, including after recall.
  if (resizeFrame || input.getBoundingClientRect().width !== measuredWidth) resize()
  return fitsOneLine
}
const textMetrics = [
  'font-family',
  'font-size',
  'font-weight',
  'font-style',
  'font-stretch',
  'font-variant',
  'font-kerning',
  'font-feature-settings',
  'font-variation-settings',
  'line-height',
  'letter-spacing',
  'word-spacing',
  'white-space',
  'overflow-wrap',
  'word-break',
  'tab-size',
  'text-indent',
  'text-transform',
  'direction',
  'writing-mode',
  'padding',
  'border-width',
  'border-style',
  '-webkit-text-size-adjust',
  'text-size-adjust',
]
function measurementArea() {
  if (!ruler) {
    ruler = document.createElement('textarea')
    ruler.rows = 1
    ruler.tabIndex = -1
    ruler.readOnly = true
    ruler.setAttribute('aria-hidden', 'true')
    Object.assign(ruler.style, {
      position: 'fixed',
      top: '0',
      left: '0',
      visibility: 'hidden',
      pointerEvents: 'none',
      display: 'block',
      boxSizing: 'border-box',
      margin: '0',
      height: '0px',
      minHeight: '0',
      maxHeight: 'none',
      minWidth: '0',
      maxWidth: 'none',
      overflow: 'hidden',
      resize: 'none',
    })
    document.body.append(ruler)
  }
  return ruler
}
function resize() {
  const el = area.value
  if (!el || !el.isConnected) return
  const width = el.getBoundingClientRect().width
  if (width <= 0) return
  const style = getComputedStyle(el)
  const probe = measurementArea()
  measuredWidth = width
  probe.style.width = width + 'px'
  for (const property of textMetrics) probe.style.setProperty(property, style.getPropertyValue(property))
  probe.wrap = el.wrap
  probe.value = el.value
  // Use the unclamped content height so soft wraps count even in a short viewport.
  const contentHeight = probe.scrollHeight
  const padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom)
  fitsOneLine = contentHeight <= Math.ceil(parseFloat(style.lineHeight) + padding)
  const height = contentHeight + parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth)
  probe.value = ''
  const next = Math.min(160, Math.max(34, Math.ceil(height))) + 'px'
  // CSS continues to apply narrower mode-specific / visual viewport caps.
  // Once saturated, typing changes only the input's internal scroll position.
  if (el.style.height !== next) el.style.height = next
}
function scheduleResize() {
  if (!mounted || resizeFrame) return
  resizeFrame = window.requestAnimationFrame(() => {
    resizeFrame = 0
    resize()
  })
}
// Some iOS keyboards can deliver a line break as a replacement, or as
// backspace followed immediately by a newline. Never repair a selected range.
const iosKeyboard = /iPhone|iPod|iPad/.test(navigator.userAgent)
const editWindowMs = 40
let pendingEdit: { value: string; caret: number; time: number } | undefined
function clearEdit() {
  pendingEdit = undefined
}
function beforeEdit(event: InputEvent) {
  if (!iosKeyboard) return
  const el = area.value!
  const caret = el.selectionStart
  if (event.isComposing || composing.value || caret !== el.selectionEnd) {
    pendingEdit = undefined
    return
  }
  const deleting = event.inputType === 'deleteContentBackward'
  if (!deleting && !lineBreak(event)) {
    pendingEdit = undefined
    return
  }
  if (!deleting && pendingEdit && event.timeStamp - pendingEdit.time < editWindowMs) return
  const snapshot = { value: el.value, caret, time: event.timeStamp }
  pendingEdit = snapshot
  window.setTimeout(() => {
    if (pendingEdit === snapshot) clearEdit()
  }, editWindowMs)
}
function lineBreak(event: InputEvent) {
  return (
    event.inputType === 'insertLineBreak' ||
    event.inputType === 'insertParagraph' ||
    (event.inputType === 'insertText' && event.data === '\n')
  )
}
function repairBreak(event: Event) {
  if (!pendingEdit) return
  const edit = event as InputEvent
  const { value, caret, time } = pendingEdit
  const el = area.value!
  if (edit.inputType === 'deleteContentBackward' && el.selectionStart < caret) return
  pendingEdit = undefined
  if (!lineBreak(edit) || edit.isComposing || composing.value || edit.timeStamp - time >= editWindowMs) return
  const start = el.selectionStart - 1
  if (
    start < 0 ||
    start >= caret ||
    caret - start > 2 ||
    el.value !== value.slice(0, start) + '\n' + value.slice(caret)
  )
    return
  if (caret - start === 2 && value.codePointAt(start)! <= 0xffff) return
  el.setRangeText(value.slice(start, caret), start, start, 'preserve')
}
function inputChanged() {
  resetRecall()
  // During IME composition the native value changes before v-model commits.
  scheduleResize()
}
watch(
  draft,
  () => {
    pasteNote.value = ''
    scheduleResize()
  },
  { flush: 'post' },
)
watch(
  area,
  (el) => {
    resizeObserver?.disconnect()
    measuredWidth = 0
    if (!el) return
    if (typeof ResizeObserver !== 'undefined') {
      let lastHeight = 0
      resizeObserver = new ResizeObserver(([entry]) => {
        // Keep an end caret visible when the soft keyboard shrinks a multiline editor.
        const height = entry.contentRect.height
        if (height < lastHeight && document.activeElement === el && el.selectionStart === el.value.length)
          el.scrollTop = el.scrollHeight
        lastHeight = height
        if (Math.abs(el.getBoundingClientRect().width - measuredWidth) > 0.5) scheduleResize()
      })
      resizeObserver.observe(el)
    }
    scheduleResize()
  },
  { flush: 'post' },
)
onMounted(() => {
  resize()
  window.addEventListener('resize', scheduleResize)
  document.fonts?.addEventListener('loadingdone', scheduleResize)
})
onBeforeUnmount(() => {
  mounted = false
  historyAbort?.abort()
  window.removeEventListener('resize', scheduleResize)
  document.fonts?.removeEventListener('loadingdone', scheduleResize)
  resizeObserver?.disconnect()
  window.cancelAnimationFrame(resizeFrame)
  ruler?.remove()
})
function pasteInEditor(event: ClipboardEvent) {
  const files = pastedFiles(event.clipboardData)
  if (!files.length) return // preserve the browser's ordinary text paste
  event.preventDefault()
  if (props.disabled || !props.canPasteFiles || pasteBusy.value || cutBusy.value) {
    pasteNote.value = '当前暂不能添加附件，请稍后重试。'
    return
  }
  pasteNote.value = ''
  emit('pasteFiles', files)
}
async function pasteText() {
  // The clipboard is read only in direct response to this button. It is never sent automatically.
  const input = area.value
  if (!input || props.disabled || pasteBusy.value || cutBusy.value) return
  const before = draft.value
  const start = input.selectionStart ?? before.length
  const end = input.selectionEnd ?? start
  pasteNote.value = ''
  pasteBusy.value = true
  try {
    const result = await readComposerClipboard(!!props.canPasteFiles)
    const content = result.text.replace(/\r\n?/g, '\n')
    if (!mounted || props.disabled || area.value !== input) return
    if (draft.value !== before) {
      pasteNote.value = '草稿已变化，请再次点击粘贴。'
      return
    }
    if (result.files.length) {
      if (!props.canPasteFiles) {
        pasteNote.value = '当前暂不能添加附件，请稍后重试。'
        return
      }
      emit('pasteFiles', result.files)
      input.focus({ preventScroll: true })
      return
    }
    if (!content) {
      pasteNote.value = '剪贴板中没有可粘贴的内容。'
      return
    }
    const next = before.slice(0, start) + content + before.slice(end)
    const pasted = composerText(next)
    if (pasted.excess) {
      pasteNote.value =
        '粘贴后超过单条消息 ' + pasted.limit + ' 字限制，超出 ' + pasted.excess + ' 字，请分段粘贴。'
      return
    }
    draft.value = next
    await nextTick()
    if (mounted && area.value === input && !props.disabled) {
      input.focus({ preventScroll: true })
      const caret = start + content.length
      input.setSelectionRange(caret, caret)
    }
  } catch {
    if (mounted && !props.disabled && area.value === input) {
      pasteNote.value = '浏览器限制剪贴板读取，请在输入框长按粘贴，或使用 Ctrl+V / ⌘V。'
      input.focus({ preventScroll: true })
    }
  } finally {
    if (mounted) pasteBusy.value = false
  }
}
async function cutAll() {
  const input = area.value
  const before = draft.value
  if (!input || !before || props.disabled || pasteBusy.value || cutBusy.value) return
  cutBusy.value = true
  pasteNote.value = ''
  try {
    const copied = await copyText(before)
    if (!mounted || area.value !== input || props.disabled) return
    if (!copied) {
      pasteNote.value = '浏览器限制剪贴板写入，原草稿已保留。'
      return
    }
    // An async clipboard operation must never erase edits or another session's draft.
    if (draft.value !== before) {
      pasteNote.value = '已复制原草稿，当前草稿已变化，未清空。'
      return
    }
    draft.value = ''
    await nextTick()
    if (mounted && area.value === input && !props.disabled) {
      pasteNote.value = '已剪切全部文字。'
      input.focus({ preventScroll: true })
    }
  } catch {
    if (mounted && area.value === input && !props.disabled) pasteNote.value = '剪切失败，原草稿已保留。'
  } finally {
    if (mounted) cutBusy.value = false
  }
}
// Measure actual wrapping and the space left by the header and editor.
watch(
  [templateDialog, templates],
  ([dialog], _, cleanup) => {
    if (!dialog) return
    const list = dialog.querySelector<HTMLElement>('.template-list')!
    function fit() {
      if (!dialog?.isConnected) return
      const top = list.scrollTop
      const limit = Math.min(3, templates.value.length, Math.floor(dialog.parentElement!.clientWidth / 260))
      let best = 1
      let overflow = Infinity
      for (let n = 1; n <= limit; n++) {
        dialog.style.setProperty('--cols', String(n))
        const extra = list.scrollHeight - list.clientHeight
        if (extra < overflow) {
          overflow = extra
          best = n
        }
        if (!extra) break
      }
      dialog.style.setProperty('--cols', String(best))
      list.scrollTop = top
    }
    fit()
    const observer = new ResizeObserver(fit)
    observer.observe(dialog.parentElement!)
    observer.observe(list)
    observer.observe(dialog.querySelector('footer')!)
    cleanup(() => observer.disconnect())
  },
  { flush: 'post' },
)
function openTemplates() {
  void props.templateLibrary?.refresh()
  if (props.disabled) return
  note.value = ''
  addingTemplate.value = false
  showTemplates.value = true
  void nextTick(() => {
    const choice = templateDialog.value?.querySelector<HTMLElement>('.template-choice:not(:disabled)')
    if (choice) choice.focus({ preventScroll: true })
    else focusAdd()
  })
}
function closeTemplates(restoreFocus = true) {
  showTemplates.value = false
  addingTemplate.value = false
  templateDraft.value = ''
  note.value = ''
  if (restoreFocus && mounted && !props.disabled)
    void nextTick(() => templateTrigger.value?.focus({ preventScroll: true }))
}
function beginAdd() {
  if (props.disabled || templateUnavailable.value || templates.value.length >= 20) return
  const input = composerText(draft.value, 'prompt')
  templateDraft.value = input.valid ? input.text : ''
  note.value = input.excess ? '当前草稿超过 ' + input.limit + ' 字，请编辑常用提示词。' : ''
  promptComposing.value = false
  addingTemplate.value = true
  void nextTick(() => templateEditor.value?.focus({ preventScroll: true }))
}
function focusAdd() {
  const dialog = templateDialog.value
  const target =
    templateEditor.value ??
    dialog?.querySelector<HTMLElement>('.template-add:not(:disabled)') ??
    dialog?.querySelector<HTMLElement>('.dialog-close')
  target?.focus({ preventScroll: true })
}
function cancelAdd() {
  addingTemplate.value = false
  templateDraft.value = ''
  note.value = ''
  void nextTick(focusAdd)
}
async function commitTemplates(next: string[]) {
  if (props.templateLibrary) return props.templateLibrary.save(next)
  templates.value = next
  return true
}
async function save() {
  const { text, valid, limit } = prompt.value
  if (
    templateUnavailable.value ||
    props.disabled ||
    !valid ||
    promptComposing.value ||
    templates.value.length >= 20
  ) {
    note.value = '常用提示词最多 20 条，每条 1–' + limit + ' 字。'
    return
  }
  if (templates.value.includes(text)) note.value = '该提示词已存在。'
  else {
    const editor = templateEditor.value
    const submittedEdit = promptEdit
    if (!(await commitTemplates([...templates.value, text]))) return
    // Both PUT success and an identical list read after a conflict confirm
    // only the submitted edit. Leave newer input and its focus untouched.
    if (
      !mounted ||
      !addingTemplate.value ||
      templateEditor.value !== editor ||
      promptEdit !== submittedEdit ||
      promptComposing.value
    )
      return
    note.value = '已添加。'
  }
  addingTemplate.value = false
  templateDraft.value = ''
  void nextTick(focusAdd)
}
function movePrompt(from: number, to: number) {
  if (templateUnavailable.value || from === to || to < 0 || to >= templates.value.length) return
  const next = [...templates.value]
  next.splice(to, 0, ...next.splice(from, 1))
  void commitTemplates(next)
}
function dragPrompt(e: PointerEvent, from: number) {
  if (templateUnavailable.value || templates.value.length < 2) return
  const handle = e.currentTarget as HTMLElement
  const list = handle.closest('.template-list')!
  const items = templates.value
  const rows = [...list.querySelectorAll('.template-option')]
  let to = from
  function update(event: PointerEvent, slot: DragSlot) {
    const { clientX: x, clientY: y } = event
    to = rows.indexOf(slot.target)
    slot.place(slot.target)
    const box = list.getBoundingClientRect()
    if (event.type === 'pointermove' && x >= box.left && x <= box.right) {
      if (y < box.top + 24) list.scrollTop -= 14
      if (y > box.bottom - 24) list.scrollTop += 14
    }
  }
  rowDrag(
    e,
    () => {},
    update,
    (_, cancel) => {
      if (!cancel && items === templates.value && handle.isConnected) {
        movePrompt(from, to)
      }
    },
  )
}
async function removeTemplate(index: number) {
  if (templateUnavailable.value || !(await commitTemplates(templates.value.filter((_, i) => i !== index))))
    return
  void nextTick(focusAdd)
}
async function clearTemplates() {
  if (templateUnavailable.value || !(await commitTemplates([]))) return
  void nextTick(focusAdd)
}
function apply(text: string) {
  if (props.disabled || !props.canSendTemplate || composing.value) return
  const input = composerText(text, 'prompt')
  if (!input.valid) {
    note.value = input.error
    return
  }
  closeTemplates()
  emit('sendTemplate', input.text)
}

const backdropEvents = backdropDismiss(() => closeTemplates())
</script>
<template>
  <div class="composer-input">
    <div v-if="!libraryOnly" class="composer-editor">
      <textarea
        ref="area"
        v-model="draft"
        aria-label="会话消息输入"
        enterkeyhint="send"
        :data-composing="composing || undefined"
        :aria-invalid="!!draft && !message.valid && !composing"
        rows="1"
        :disabled="disabled"
        :placeholder="placeholder"
        title="多行时用 ↑/↓ 移动光标，单行时翻阅最近 10 条历史输入，Esc 恢复草稿"
        @beforeinput="beforeEdit"
        @input.capture="repairBreak"
        @blur="clearEdit"
        @input="inputChanged"
        @paste="pasteInEditor"
        @compositionstart="composing = true"
        @compositionend="composing = false"
        @keydown="composerKey"
      />
      <div class="input-history-buttons" role="group" aria-label="输入历史">
        <button
          type="button"
          class="outline input-history-button"
          aria-label="上一条历史输入"
          title="上一条历史输入"
          :disabled="!canPrevious"
          @pointerdown.prevent
          @click="previousInput"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path d="M12 19V5m-6 6 6-6 6 6" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </button>
        <button
          type="button"
          class="outline input-history-button"
          aria-label="下一条历史输入"
          title="下一条历史输入，返回最新位置恢复草稿"
          :disabled="!canNext"
          @pointerdown.prevent
          @click="nextInput"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path d="M12 5v14m-6-6 6 6 6-6" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </button>
      </div>
    </div>
    <p v-if="!libraryOnly && !composing && draft && !message.valid" class="error small" role="status">
      {{ message.error }}
    </p>
    <p v-if="!libraryOnly && pasteNote" class="muted small paste-note" role="status">{{ pasteNote }}</p>
    <p v-if="!libraryOnly && (historyLoading || historyNote)" class="muted small paste-note" role="status">
      {{ historyLoading ? '正在读取历史输入…' : historyNote }}
    </p>
    <div class="composer-bottom" role="group" aria-label="消息输入工具">
      <button
        type="button"
        v-if="!libraryOnly"
        class="outline paste-button"
        :disabled="disabled || pasteBusy || cutBusy"
        title="将剪贴板文字、图片或文件插入草稿，不会发送"
        aria-label="粘贴文字、图片或文件"
        :aria-busy="pasteBusy"
        @click="pasteText"
      >
        粘贴
      </button>
      <button
        type="button"
        v-if="!libraryOnly"
        class="outline cut-button"
        :disabled="disabled || pasteBusy || cutBusy || !draft.length"
        title="将全部草稿文字剪切到剪贴板，不影响附件"
        aria-label="剪切全部"
        :aria-busy="cutBusy"
        @click="cutAll"
      >
        剪切
      </button>
      <slot name="attachment" />
      <button
        ref="templateTrigger"
        type="button"
        class="outline template-toggle"
        aria-haspopup="dialog"
        :aria-expanded="showTemplates"
        aria-label="常用提示词"
        title="选择并直接发送常用提示词"
        :disabled="disabled"
        @click="openTemplates"
      >
        提示词 <span class="composer-mark" aria-hidden="true">↑</span>
      </button>
      <div v-if="!libraryOnly" class="composer-send-actions">
        <span v-if="historyPosition >= 0" class="muted small draft-count" aria-live="polite"
          >历史 {{ historyPosition + 1 }}/{{ historySnapshot.length }}</span
        >
        <span v-else-if="draft.length" class="muted small draft-count">{{ message.length }} 字</span>
        <div class="composer-send-group">
          <slot name="stop" />
          <slot name="send" />
        </div>
      </div>
    </div>
  </div>
  <Teleport to="body">
    <div v-if="showTemplates" class="modal-scrim template-scrim" v-on="backdropEvents">
      <section
        ref="templateDialog"
        class="dialog template-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="常用提示词"
        @keydown.esc.stop.prevent="closeTemplates()"
      >
        <header class="dialog-header">
          <div>
            <h2>常用提示词</h2>
            <small class="muted"
              >{{ libraryOnly ? '管理常用提示词' : '点击直接发送' }} ·
              {{ templateLibrary ? '账号同步' : '仅本次登录保留' }}</small
            >
          </div>
          <div class="template-header-actions">
            <button
              v-if="templates.length"
              type="button"
              class="outline"
              :disabled="templateUnavailable"
              aria-label="清空常用提示词"
              @click="clearTemplates"
            >
              清空
            </button>
            <button
              type="button"
              class="dialog-close icon-btn"
              aria-label="关闭常用提示词"
              @click="closeTemplates()"
            >
              ×
            </button>
          </div>
        </header>
        <div class="dialog-body template-list">
          <p v-if="templateLibrary?.error.value" class="error" role="alert">
            {{ templateLibrary.error.value }}
            <button type="button" class="outline" @click="templateLibrary.refresh()">重新读取</button>
          </p>
          <p v-else-if="templateLibrary && !templateLibrary.ready.value" class="muted small" role="status">
            正在读取提示词…
          </p>
          <p v-if="templates.length && !canSendTemplate && !libraryOnly" class="muted small" role="status">
            当前会话暂不可发送。
          </p>
          <p
            v-if="!templates.length && (!templateLibrary || templateLibrary.ready.value)"
            class="muted template-empty"
          >
            暂无常用提示词，点击下方添加。
          </p>
          <div v-for="(text, i) in templates" :key="text" class="template-option">
            <button
              type="button"
              class="template-choice"
              @pointerdown="dragPrompt($event, i)"
              @keydown.up.stop.prevent="movePrompt(i, i - 1)"
              @keydown.down.stop.prevent="movePrompt(i, i + 1)"
              :title="canSendTemplate ? '直接发送：' + text : '当前会话暂不可发送'"
              :aria-disabled="disabled || !canSendTemplate"
              @click="apply(text)"
            >
              {{ text }}
            </button>
            <button
              type="button"
              class="outline template-remove"
              :disabled="templateUnavailable"
              aria-label="移除常用提示词"
              :title="'移除：' + text"
              @click="removeTemplate(i)"
            >
              ×
            </button>
          </div>
        </div>
        <footer class="dialog-footer template-footer">
          <p v-if="note" class="muted small" role="status">{{ note }}</p>
          <form v-if="addingTemplate" class="template-add-form" @submit.prevent="save">
            <label for="template-editor">新的常用提示词</label>
            <textarea
              id="template-editor"
              ref="templateEditor"
              v-model="templateDraft"
              rows="3"
              @input="markPromptEdit"
              @compositionstart="startPromptComposition"
              @compositionend="promptComposing = false"
              placeholder="输入常用提示词"
              required
            />
            <div class="template-add-actions">
              <small class="muted" role="status"
                >{{ prompt.length }} / {{ prompt.limit }} {{ prompt.excess ? prompt.error : '' }}</small
              >
              <button type="button" class="outline" @click="cancelAdd">取消</button>
              <button
                type="submit"
                class="primary"
                :disabled="
                  disabled ||
                  templateUnavailable ||
                  !prompt.valid ||
                  promptComposing ||
                  templates.length >= 20
                "
              >
                添加
              </button>
            </div>
          </form>
          <button
            v-else
            type="button"
            class="outline template-add"
            :disabled="disabled || templateUnavailable || templates.length >= 20"
            @click="beginAdd"
          >
            ＋ 添加常用提示词
          </button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.input-history-buttons {
  display: none;
}
@media (max-width: 760px), (pointer: coarse) and (hover: none) {
  .composer-editor {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }
  .composer-editor textarea {
    flex: 1 1 0;
    min-width: 0;
    width: auto;
  }
  .input-history-buttons {
    display: flex;
    flex: none;
    flex-direction: column;
    gap: 2px;
  }
  .input-history-button {
    display: grid;
    place-items: center;
    width: 28px;
    height: 28px;
    min-width: 28px;
    min-height: 28px;
    padding: 0;
    border-radius: 6px;
    color: var(--muted);
    touch-action: manipulation;
  }
  .input-history-button:not(:disabled) {
    color: var(--chat-link);
  }
  .input-history-button svg {
    width: 16px;
    height: 16px;
  }
}
</style>
