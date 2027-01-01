import { computed, nextTick, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { INPUT_HISTORY_LIMIT, mergeInputHistory } from './composerHistory'

type HistorySource = {
  disabled: boolean
  inputHistory: string[]
  hasOlderInputs?: boolean
  loadInputHistory?: (initial: readonly string[], signal: AbortSignal) => Promise<string[]>
}
export function useInputHistory(
  props: HistorySource,
  draft: Ref<string>,
  area: Ref<HTMLTextAreaElement | null>,
  singleLine: (el: HTMLTextAreaElement) => boolean,
  keydown: (event: KeyboardEvent) => void,
) {
  const composing = ref(false)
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
    if (props.disabled || composing.value || historyLoading.value) return false
    if (historyPosition.value < 0) return props.inputHistory.length > 0 || canReadOlder.value
    return (
      historyPosition.value + 1 < historySnapshot.value.length ||
      (historySnapshot.value.length < INPUT_HISTORY_LIMIT && canReadOlder.value && !olderChecked.value)
    )
  })
  const canNext = computed(
    () => !props.disabled && !composing.value && (historyPosition.value >= 0 || historyLoading.value),
  )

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
      if (!props.disabled && draft.value === text) area.value?.setSelectionRange(start, end, direction)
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
      if (ctl.signal.aborted || props.disabled || draft.value !== prior) return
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
    if (!input || props.disabled || composing.value) return false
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
    keydown(event)
  }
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
  onBeforeUnmount(() => historyAbort?.abort())
  function beginComposition() {
    // The first composition input can arrive after a pending page of older inputs.
    // Retire that read before its result changes the model under the native IME.
    resetRecall()
    composing.value = true
  }

  return {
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
  }
}
