<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { media } from '../../shared/browser/media'
import { copyText } from '../../clipboard'
import { composerText } from '../../domain/composer'
import type { PromptLibrary } from '../../application/queries/promptLibrary'
import { pastedFiles, readComposerClipboard } from '../../composerClipboard'
import { useInputHistory } from './useInputHistory'
import { useEditorGeometry } from './useEditorGeometry'
import PromptPicker from './PromptPicker.vue'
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
const emit = defineEmits<{ keydown: [KeyboardEvent]; sendTemplate: [text: string]; pasteFiles: [Blob[]] }>()
const area = ref<HTMLTextAreaElement | null>(null)

const message = computed(() => props.messageState ?? composerText(draft.value))
const pasteBusy = ref(false),
  cutBusy = ref(false),
  pasteNote = ref('')
let mounted = true

onBeforeUnmount(() => {
  mounted = false
})
const { singleLine, scheduleResize } = useEditorGeometry(area)
const {
  historyPosition,
  historySnapshot,
  historyNote,
  historyLoading,
  canPrevious,
  canNext,
  previousInput,
  nextInput,
  resetRecall,
  composerKey,
  composing,
  beginComposition,
} = useInputHistory(props, draft, area, singleLine, (event) => emit('keydown', event))
function dismissKeyboard() {
  const input = area.value
  if (
    input &&
    !composing.value &&
    document.activeElement === input &&
    window.matchMedia(media.composer).matches
  )
    input.blur()
}
function focusInput() {
  area.value?.focus({ preventScroll: true })
}
defineExpose({ dismissKeyboard, composing, focusInput })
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
        @compositionstart="beginComposition"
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

      <PromptPicker
        v-model="templates"
        :draft="draft"
        :disabled="disabled"
        :can-send-template="canSendTemplate && !composing"
        :template-library="templateLibrary"
        :library-only="libraryOnly"
        @send-template="emit('sendTemplate', $event)"
      />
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
