<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { copyText } from './markdown'
const draft = defineModel<string>({ required: true })
const templates = defineModel<string[]>('templates', { required: true })
const props = defineProps<{ disabled: boolean; placeholder: string }>()
const emit = defineEmits<{ keydown: [KeyboardEvent] }>()
const area = ref<HTMLTextAreaElement | null>(null)
const showTemplates = ref(false)
const note = ref('')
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
function save() {
  const text = draft.value.trim()
  if (!text || text.length > 2000 || templates.value.length >= 20) {
    note.value = '常用提示词最多 20 条，每条 1–2000 字。'
    return
  }
  if (!templates.value.includes(text)) templates.value = [...templates.value, text]
  note.value = '已添加，仅保留在本次页面登录期间。'
}
function apply(text: string) {
  if (props.disabled) return
  if (draft.value.trim() && draft.value !== text && !window.confirm('用这条提示词替换当前未发送草稿？'))
    return
  draft.value = text
  showTemplates.value = false
  void nextTick(() => area.value?.focus())
}
</script>
<template>
  <div class="composer-input">
    <div v-if="showTemplates" class="template-panel" aria-label="常用提示词">
      <small class="muted">手动维护，仅当前页面保留，点击填入草稿，不自动发送。</small>
      <div class="template-actions">
        <button class="outline" :disabled="disabled || !draft.trim()" @click="save">收藏当前草稿</button>
        <button v-if="templates.length" class="outline" @click="templates = []">清空常用提示词</button>
      </div>
      <div v-for="(text, i) in templates" :key="text" class="template-row">
        <button class="template-text outline" :disabled="disabled" :title="text" @click="apply(text)">
          {{ text }}
        </button>
        <button
          class="outline"
          aria-label="移除常用提示词"
          @click="templates = templates.filter((_, n) => n !== i)"
        >
          ×
        </button>
      </div>
      <small v-if="note" class="muted" role="status">{{ note }}</small>
    </div>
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
        @click="pasteText"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <path d="M8 5H6a2 2 0 0 0-2 2v13a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V7a2 2 0 0 0-2-2h-2" />
          <rect x="8" y="3" width="8" height="4" rx="1.5" />
          <path d="M8 12h8M8 16h6" stroke-linecap="round" />
        </svg>
        {{ pasteBusy ? '读取中…' : '粘贴' }}
      </button>
      <button
        type="button"
        class="outline cut-button"
        :disabled="disabled || pasteBusy || cutBusy || !draft.length"
        title="将全部草稿文字剪切到剪贴板，不影响附件"
        aria-label="剪切全部"
        @click="cutAll"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <circle cx="6" cy="6" r="3" />
          <circle cx="6" cy="18" r="3" />
          <path d="m8.4 8.4 11 11M8.4 15.6 19.4 4.6" stroke-linecap="round" />
        </svg>
        {{ cutBusy ? '剪切中…' : '剪切全部' }}
      </button>
      <slot name="attachment" />
      <button
        class="outline template-toggle"
        :aria-expanded="showTemplates"
        :disabled="disabled"
        @click="showTemplates = !showTemplates"
      >
        {{ showTemplates ? '收起常用提示词' : '常用提示词' }}
      </button>
      <slot name="tools" />
      <div class="composer-send-actions">
        <span v-if="draft.length" class="muted small draft-count">{{ draft.length }} 字</span>
        <slot name="send" />
      </div>
    </div>
  </div>
</template>
