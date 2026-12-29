<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { media } from '../../shared/browser/media'
import { composerText } from '../../domain/composer'
import type { PromptLibrary } from '../../application/queries/promptLibrary'
import { useComposerClipboard } from './useComposerClipboard'
import { useInputHistory } from './useInputHistory'
import { useEditorGeometry } from './useEditorGeometry'
import { backdropDismiss } from '../../shared/browser/backdropDismiss'
import { useDialogLoader } from '../../shared/ui/dialogLoader'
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

const templateTrigger = ref<HTMLButtonElement | null>(null)
const loadingCancel = ref<HTMLButtonElement | null>(null)
const showTemplates = ref(false)
const templateIssue = ref('')
const PromptPicker = useDialogLoader(
  () => showTemplates.value,
  () => import('./PromptPicker.vue'),
  closeTemplates,
  () => {
    templateIssue.value = '提示词加载失败，请刷新页面后重试。'
  },
)
const backdropEvents = backdropDismiss(closeTemplates)
function openTemplates() {
  if (props.disabled || showTemplates.value) return
  void props.templateLibrary?.refresh()
  templateIssue.value = ''
  showTemplates.value = true
  void nextTick(() => loadingCancel.value?.focus({ preventScroll: true }))
}
function closeTemplates() {
  showTemplates.value = false
  if (!props.disabled) void nextTick(() => templateTrigger.value?.focus({ preventScroll: true }))
}

const message = computed(() => props.messageState ?? composerText(draft.value))
const { pasteInEditor, pasteText, cutAll, pasteBusy, cutBusy, pasteNote } = useComposerClipboard(
  props,
  draft,
  area,
  (files) => emit('pasteFiles', files),
)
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
function blockFileDrop(event: DragEvent) {
  // During dragover the browser can expose only the type, not the files.
  const data = event.dataTransfer
  if (data?.types?.includes('Files') || data?.files.length) event.preventDefault()
}
watch(
  draft,
  () => {
    pasteNote.value = ''
    scheduleResize()
  },
  { flush: 'post' },
)
</script>
<template>
  <div class="composer-input">
    <div v-if="!libraryOnly" class="composer-editor" @dragover="blockFileDrop" @drop="blockFileDrop">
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
    <p v-if="templateIssue" role="status" class="error small">{{ templateIssue }}</p>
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
      <Teleport v-if="showTemplates" to="body">
        <div class="modal-scrim template-scrim" v-on="backdropEvents">
          <PromptPicker
            v-if="PromptPicker"
            @close="closeTemplates"
            v-model="templates"
            :draft="draft"
            :disabled="disabled"
            :can-send-template="canSendTemplate && !composing"
            :template-library="templateLibrary"
            :library-only="libraryOnly"
            @send-template="emit('sendTemplate', $event)"
          />

          <section
            v-else
            class="dialog template-dialog"
            role="dialog"
            aria-modal="true"
            aria-label="正在打开常用提示词"
            @keydown.esc.stop.prevent="closeTemplates"
          >
            <header class="dialog-header">
              <h2>正在打开常用提示词…</h2>
              <button
                type="button"
                ref="loadingCancel"
                class="dialog-close"
                aria-label="关闭常用提示词"
                @click="closeTemplates"
              >
                ×
              </button>
            </header>
          </section>
        </div>
      </Teleport>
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
