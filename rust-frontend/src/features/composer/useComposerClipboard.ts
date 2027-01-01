import { nextTick, onBeforeUnmount, ref, type Ref } from 'vue'
import { copyText } from '../../clipboard'
import { composerText } from '../../domain/composer'
import { pastedFiles, readComposerClipboard } from './composerClipboard'

export function useComposerClipboard(
  props: { disabled: boolean; pasteFiles?: (files: Blob[]) => void },
  draft: Ref<string>,
  area: Ref<HTMLTextAreaElement | null>,
) {
  const pasteBusy = ref(false),
    cutBusy = ref(false),
    pasteNote = ref('')
  let mounted = true
  const unavailable = '当前暂不能添加附件，请稍后重试。'
  const busy = () => props.disabled || pasteBusy.value || cutBusy.value

  onBeforeUnmount(() => {
    mounted = false
  })
  function pasteInEditor(event: ClipboardEvent) {
    const files = pastedFiles(event.clipboardData)
    if (!files.length) return // preserve the browser's ordinary text paste
    event.preventDefault()
    if (busy() || !props.pasteFiles) {
      pasteNote.value = unavailable
      return
    }
    pasteNote.value = ''
    props.pasteFiles(files)
  }
  async function pasteText() {
    // The clipboard is read only in direct response to this button. It is never sent automatically.
    const input = area.value
    if (!input || busy()) return
    const before = draft.value
    const start = input.selectionStart ?? before.length
    const end = input.selectionEnd ?? start
    pasteNote.value = ''
    pasteBusy.value = true
    try {
      // Keep the handler bound to the selection at the time of the click.
      const attach = props.pasteFiles
      const result = await readComposerClipboard(!!attach)
      const content = result.text.replace(/\r\n?/g, '\n')
      if (!mounted || props.disabled || area.value !== input) return
      if (draft.value !== before) {
        pasteNote.value = '草稿已变化，请再次点击粘贴。'
        return
      }
      if (result.files.length) {
        if (!attach || !props.pasteFiles) {
          pasteNote.value = unavailable
          return
        }
        attach(result.files)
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
    if (!input || !before || busy()) return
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

  return { pasteInEditor, pasteText, cutAll, pasteBusy, cutBusy, pasteNote }
}
