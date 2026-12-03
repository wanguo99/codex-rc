<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { copyText } from './markdown'
const draft = defineModel<string>({ required: true })
const templates = defineModel<string[]>('templates', { required: true })
const props = defineProps<{ disabled: boolean; placeholder: string }>()
const emit = defineEmits<{ keydown: [KeyboardEvent] }>()
const area = ref<HTMLTextAreaElement | null>(null)
const showTemplates = ref(false)
const addingTemplate = ref(false),
  templateDraft = ref(''),
  note = ref('')
const templateTrigger = ref<HTMLButtonElement | null>(null)
const templateDialog = ref<HTMLElement | null>(null)
const templateEditor = ref<HTMLTextAreaElement | null>(null)
let insertion: { draft: string; start: number; end: number } | null = null
const pasteBusy = ref(false),
  cutBusy = ref(false),
  pasteNote = ref('')
let mounted = true
function resize() {
  const el = area.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(160, Math.max(34, el.scrollHeight)) + 'px'
}
watch(
  draft,
  () => {
    pasteNote.value = ''
    void nextTick(resize)
  },
  { flush: 'post' },
)
onMounted(() => {
  resize()
  window.addEventListener('resize', resize)
})
onBeforeUnmount(() => {
  mounted = false
  window.removeEventListener('resize', resize)
})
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
    if (!navigator.clipboard?.readText) throw new Error('Clipboard unavailable')
    const content = (await navigator.clipboard.readText()).replace(/\r\n?/g, '\n')
    if (!mounted || props.disabled || area.value !== input) return
    if (draft.value !== before) {
      pasteNote.value = '草稿已变化，请再次点击粘贴。'
      return
    }
    if (!content) {
      pasteNote.value = '剪贴板中没有文字。'
      return
    }
    const next = before.slice(0, start) + content + before.slice(end)
    if (next.length > 16000) {
      pasteNote.value = '粘贴后超过单条消息 16000 字限制，请分段粘贴。'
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
function openTemplates() {
  if (props.disabled) return
  const input = area.value
  insertion = {
    draft: draft.value,
    start: input?.selectionStart ?? draft.value.length,
    end: input?.selectionEnd ?? draft.value.length,
  }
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
  insertion = null
  if (restoreFocus && mounted && !props.disabled)
    void nextTick(() => templateTrigger.value?.focus({ preventScroll: true }))
}
function beginAdd() {
  if (props.disabled || templates.value.length >= 20) return
  const text = draft.value.trim()
  templateDraft.value = text.length <= 2000 ? text : ''
  note.value = text.length > 2000 ? '当前草稿超过 2000 字，请编辑常用提示词。' : ''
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
function save() {
  const text = templateDraft.value.trim()
  if (props.disabled || !text || text.length > 2000 || templates.value.length >= 20) {
    note.value = '常用提示词最多 20 条，每条 1–2000 字。'
    return
  }
  if (templates.value.includes(text)) note.value = '该提示词已存在。'
  else {
    templates.value = [...templates.value, text]
    note.value = '已添加。'
  }
  addingTemplate.value = false
  templateDraft.value = ''
  void nextTick(focusAdd)
}
function removeTemplate(index: number) {
  templates.value = templates.value.filter((_, i) => i !== index)
  void nextTick(focusAdd)
}
function clearTemplates() {
  templates.value = []
  void nextTick(focusAdd)
}
function apply(text: string) {
  const input = area.value
  if (props.disabled || !input) return
  const before = draft.value
  // Insert at the selection captured when the chooser opened; preserve all
  // unrelated draft text. If the draft changed meanwhile, append safely.
  const start = insertion?.draft === before ? insertion.start : before.length
  const end = insertion?.draft === before ? insertion.end : before.length
  const next = before.slice(0, start) + text + before.slice(end)
  if (next.length > 16000) {
    note.value = '插入后超过单条消息 16000 字限制，请分段输入。'
    return
  }
  draft.value = next
  closeTemplates(false)
  // Focus in the original click gesture (important on mobile keyboards).
  input.focus({ preventScroll: true })
  void nextTick(() => {
    if (mounted && area.value === input) input.setSelectionRange(start + text.length, start + text.length)
  })
}
</script>
<template>
  <div class="composer-input">
    <textarea
      ref="area"
      v-model="draft"
      aria-label="会话消息输入"
      rows="1"
      :disabled="disabled"
      :placeholder="placeholder"
      @keydown="emit('keydown', $event)"
    />
    <p v-if="pasteNote" class="muted small paste-note" role="status">{{ pasteNote }}</p>
    <div class="composer-bottom" role="group" aria-label="消息输入工具">
      <button
        type="button"
        class="outline paste-button"
        :disabled="disabled || pasteBusy || cutBusy"
        title="将剪贴板文字插入草稿，不会发送"
        aria-label="粘贴文字"
        :aria-busy="pasteBusy"
        @click="pasteText"
      >
        粘贴
      </button>
      <button
        type="button"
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
      <slot name="tools" />
      <button
        ref="templateTrigger"
        type="button"
        class="outline template-toggle"
        aria-haspopup="dialog"
        :aria-expanded="showTemplates"
        aria-label="常用提示词"
        title="选择常用提示词"
        :disabled="disabled"
        @click="openTemplates"
      >
        提示词 <span class="composer-mark" aria-hidden="true">↑</span>
      </button>
      <div class="composer-send-actions">
        <span v-if="draft.length" class="muted small draft-count">{{ draft.length }} 字</span>
        <slot name="send" />
      </div>
    </div>
  </div>
  <Teleport to="body">
    <div v-if="showTemplates" class="modal-scrim template-scrim" @click.self="closeTemplates()">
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
            <small class="muted">点击直接填入草稿 · 仅本次登录保留</small>
          </div>
          <div class="template-header-actions">
            <button
              v-if="templates.length"
              type="button"
              class="outline"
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
          <p v-if="!templates.length" class="muted template-empty">暂无常用提示词，点击下方添加。</p>
          <div v-for="(text, i) in templates" :key="text" class="template-option">
            <button
              type="button"
              class="template-choice"
              :title="text"
              :disabled="disabled"
              @click="apply(text)"
            >
              {{ text }}
            </button>
            <button
              type="button"
              class="outline template-remove"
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
              maxlength="2000"
              placeholder="输入常用提示词"
              required
            />
            <div class="template-add-actions">
              <small class="muted">{{ templateDraft.length }} / 2000</small>
              <button type="button" class="outline" @click="cancelAdd">取消</button>
              <button
                type="submit"
                class="primary"
                :disabled="
                  disabled || !templateDraft.trim() || templateDraft.length > 2000 || templates.length >= 20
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
            :disabled="disabled || templates.length >= 20"
            @click="beginAdd"
          >
            ＋ 添加常用提示词
          </button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>
