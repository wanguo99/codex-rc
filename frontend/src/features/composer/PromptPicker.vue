<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { rowDrag, type DragSlot } from '../../shared/browser/rowDrag'
import { backdropDismiss } from '../../shared/browser/backdropDismiss'
import { composerText } from '../../domain/composer'
import type { PromptLibrary } from '../../application/queries/promptLibrary'
const props = defineProps<{
  draft: string
  disabled: boolean
  canSendTemplate: boolean
  templateLibrary?: PromptLibrary
  libraryOnly?: boolean
}>()
const templates = defineModel<string[]>({ required: true })
const emit = defineEmits<{ sendTemplate: [text: string] }>()
const templateUnavailable = computed(
  () => !!props.templateLibrary && (!props.templateLibrary.ready.value || props.templateLibrary.busy.value),
)
const showTemplates = ref(false)
const addingTemplate = ref(false),
  templateDraft = ref(''),
  note = ref('')
const prompt = computed(() => composerText(templateDraft.value, 'prompt'))
const promptComposing = ref(false)
const templateTrigger = ref<HTMLButtonElement | null>(null)
const templateDialog = ref<HTMLElement | null>(null)
const templateEditor = ref<HTMLTextAreaElement | null>(null)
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
  if (restoreFocus && !props.disabled)
    void nextTick(() => templateTrigger.value?.focus({ preventScroll: true }))
}
function beginAdd() {
  if (props.disabled || templateUnavailable.value || templates.value.length >= 20) return
  const input = composerText(props.draft, 'prompt')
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
    if (!(await commitTemplates([...templates.value, text]))) return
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
  if (props.disabled || !props.canSendTemplate) return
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
              @compositionstart="promptComposing = true"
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
