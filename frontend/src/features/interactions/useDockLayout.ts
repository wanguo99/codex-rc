import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'
import { createFrameScheduler, observeViewport, viewportBounds } from '../../shared/browser/viewport'
import { revealInteractionOption } from './interactionFocus'

export function useDockLayout(
  windowCount: () => number,
  deferredCount: () => number,
  layoutKey: () => string | undefined,
) {
  const stack = useTemplateRef<HTMLElement>('stack')
  const panelMode = ref<'answer' | 'approval' | null>(null)
  const answerInputOpen = computed(() => panelMode.value === 'answer')
  const shortPanel = ref(false)
  const answerInWorkspace = ref(false)
  const overlayStyle = ref<Record<string, string>>()
  let observer: ResizeObserver | undefined
  let observedWorkspace: Element | null = null
  let observedEditor: HTMLElement | null = null
  let observedComposer: HTMLElement | null = null
  let observedLayout: HTMLElement | null = null
  let observedTranscript: Element | null = null
  let stopObservingViewport: (() => void) | undefined
  let boundsPointer: number | null = null
  function updateBounds() {
    if (!stack.value) return
    const workspace = stack.value.closest('.workspace')
    // The workspace can finish resizing on a later animation frame than the viewport event.
    if (observedWorkspace !== workspace) {
      if (observedWorkspace) observer?.unobserve(observedWorkspace)
      observedWorkspace = workspace
      if (workspace) observer?.observe(workspace)
    }
    const lifecycle = workspace?.querySelector<HTMLElement>('.chat .reader-lifecycle')
    const editor = lifecycle?.getClientRects().length
      ? lifecycle
      : observedEditor?.isConnected && observedEditor.getClientRects().length
        ? observedEditor
        : ([
            ...document.querySelectorAll<HTMLElement>(
              '.composer .composer-input, .catalog-chat .composer-input',
            ),
          ].find((element) => element.getClientRects().length) ?? null)
    if (observedEditor !== editor) {
      if (observedEditor) observer?.unobserve(observedEditor)
      if (observedComposer) observer?.unobserve(observedComposer)
      if (observedLayout) observer?.unobserve(observedLayout)
      observedEditor = editor
      observedComposer = editor?.closest<HTMLElement>('.composer, .catalog-chat') ?? null
      observedLayout = editor?.closest<HTMLElement>('.chat, .catalog-chat') ?? null
      if (editor) observer?.observe(editor)
      if (observedComposer && observedComposer !== editor) observer?.observe(observedComposer)
      if (observedLayout && observedLayout !== observedComposer) observer?.observe(observedLayout)
    }
    // The status bar below the composer can move it without resizing it or the
    // chat. Only observe the flexible viewport, never its streaming content.
    const transcript = observedLayout?.querySelector('.transcript-wrap') ?? null
    if (transcript !== observedTranscript) {
      if (observedTranscript) observer?.unobserve(observedTranscript)
      observedTranscript = transcript
      if (transcript) observer?.observe(transcript)
    }
    const answering = answerInputOpen.value
    const reviewing = panelMode.value === 'approval'
    const choosing =
      document.activeElement?.matches('button.option:focus-visible') &&
      stack.value?.contains(document.activeElement)
    const viewport = viewportBounds(panelMode.value || choosing ? 'visual' : 'layout-scale')
    const frame = answering ? workspace?.getBoundingClientRect() : undefined
    const fitted = frame && document.documentElement.classList.contains('rc-mobile-viewport')
    // Once the workspace is fitted to the keyboard, use its actual box. This keeps
    // the answer and composer on the same anchor while Safari shifts the viewport.
    const top = fitted ? frame.top : viewport.top
    const left = fitted ? frame.left : viewport.left
    const right = fitted ? frame.right : left + viewport.width
    const viewportBottom = fitted ? frame.bottom : top + viewport.height
    const rect = editor?.getBoundingClientRect()
    const attachment = answering
      ? null
      : observedComposer?.querySelector('.attachment-preview, .attached-files, .attachment-error')
    const anchor =
      (answering
        ? Math.min(viewportBottom, frame?.bottom ?? viewportBottom)
        : Math.min(
            viewportBottom,
            rect?.top ?? innerHeight,
            attachment?.getBoundingClientRect().top ?? innerHeight,
          )) - 8
    const narrow = right - left <= 760 || workspace?.classList.contains('mobile-layout')
    const column = (answering || choosing) && narrow ? undefined : rect
    const end = Math.min(right - 8, column?.right ?? right - 8)
    let start = Math.max(left + 8, column?.left ?? left + 8)
    // A short desktop with a visible rail may fit one row of decisions across
    // the viewport but not two above the editor. Keep the column's right edge.
    const oneRow = 520
    const twoRowsHeight = 188
    if (reviewing && !narrow && anchor < top + 8 + twoRowsHeight && end - start < oneRow) {
      start = Math.max(left + 8, end - oneRow)
    }
    const width = Math.max(0, Math.min(560, end - start))
    // Reserve a readable line above one or two rows of actions only when the
    // composer leaves too little space for an explicitly expanded approval.
    const minimum = width >= oneRow ? 144 : twoRowsHeight
    const bottom = reviewing ? Math.min(viewportBottom - 8, Math.max(anchor, top + 8 + minimum)) : anchor
    const height = Math.max(0, Math.min(500, Math.floor(bottom - Math.max(top, frame?.top ?? top) - 8)))
    const next = {
      '--interaction-max-height': height + 'px',
      '--interaction-bottom': Math.ceil((frame?.bottom ?? innerHeight) - bottom) + 'px',
      '--interaction-left': Math.round(start + (end - start - width) / 2 - (frame?.left ?? 0)) + 'px',
      '--interaction-width': Math.floor(width) + 'px',
    }
    if (
      !overlayStyle.value ||
      Object.entries(next).some(([key, value]) => overlayStyle.value?.[key] !== value)
    )
      overlayStyle.value = next
    answerInWorkspace.value = !!frame
    shortPanel.value = answering ? viewportBottom - top < 320 : height < 300
    if (answering || choosing) void nextTick(keepAnswerVisible)
  }
  function keepAnswerVisible() {
    const input = document.activeElement
    if (!(input instanceof HTMLElement) || !stack.value?.contains(input)) return
    if (input.matches('button.option:focus-visible')) {
      revealInteractionOption(input)
      return
    }
    if (!answerInputOpen.value || !(input instanceof HTMLInputElement)) return
    const body = input.closest<HTMLElement>('.dialog-body')
    if (!body) return
    const visible = body.getBoundingClientRect()
    const field = input.getBoundingClientRect()
    const submit = body.querySelector('.question-list > button')?.getBoundingClientRect()
    const bottom = submit && submit.bottom - field.top <= visible.height - 12 ? submit.bottom : field.bottom
    // Only move the reply panel's scroll position. Scrolling the page itself
    // would compete with the browser's keyboard and visual viewport adjustments.
    if (bottom > visible.bottom - 6) body.scrollTop += bottom - visible.bottom + 6
    else if (field.top < visible.top + 6) body.scrollTop -= visible.top + 6 - field.top
  }
  let confirmAnchor = false
  const boundsFrame = createFrameScheduler(() => {
    if (boundsPointer !== null) return
    const previous = overlayStyle.value?.['--interaction-bottom']
    updateBounds()
    // A status row can wrap and fold between two ResizeObserver deliveries.
    // Verify a changed anchor once after layout, even if the final size matches.
    if (confirmAnchor && previous !== overlayStyle.value?.['--interaction-bottom']) boundsFrame.schedule()
    confirmAnchor = false
  })
  function scheduleBounds() {
    if (boundsPointer !== null || !(windowCount() || deferredCount())) return
    confirmAnchor = true
    boundsFrame.schedule()
  }
  function holdBounds(event: PointerEvent) {
    if (answerInputOpen.value && event.target instanceof HTMLInputElement) return
    if (event.isPrimary && event.button === 0) boundsPointer = event.pointerId
  }
  function releaseBounds(event: PointerEvent | FocusEvent) {
    if (boundsPointer === null || (event instanceof PointerEvent && event.pointerId !== boundsPointer)) return
    boundsPointer = null
    // Reposition on the next frame, after the click that follows pointer-up.
    scheduleBounds()
  }
  // Geometry is a layout concern, not a request-content concern. Do not measure
  // the composer on every card render or every unrelated native revision.
  watch([windowCount, deferredCount, layoutKey, panelMode], scheduleBounds, {
    flush: 'post',
  })
  // Keep the last session reachable below a variable-height notification stack.
  // Only the mobile list uses this space, never the conversation or its composer.
  watch(stack, (node, _, onCleanup) => {
    const list = node?.closest('.workspace')?.querySelector<HTMLElement>('.thread-list')
    if (!node || !list) return
    const size = new ResizeObserver(([entry]) => {
      list.style.setProperty('--list-dock-height', Math.ceil(entry.contentRect.height) + 'px')
    })
    size.observe(node)
    onCleanup(() => {
      size.disconnect()
      list.style.removeProperty('--list-dock-height')
    })
  })
  onMounted(() => {
    observer = new ResizeObserver(scheduleBounds)
    observer.observe(document.documentElement)
    document.addEventListener('focusin', scheduleBounds)
    document.addEventListener('pointerup', releaseBounds, true)
    document.addEventListener('pointercancel', releaseBounds, true)
    window.addEventListener('blur', releaseBounds)
    // Transcript and dialog scrolling cannot move the fixed composer. Only
    // observe viewport scrolling and actual layout/size changes.
    stopObservingViewport = observeViewport(scheduleBounds, 'window')
    scheduleBounds()
  })
  onBeforeUnmount(() => {
    observer?.disconnect()
    boundsFrame.cancel()
    document.removeEventListener('focusin', scheduleBounds)
    document.removeEventListener('pointerup', releaseBounds, true)
    document.removeEventListener('pointercancel', releaseBounds, true)
    window.removeEventListener('blur', releaseBounds)
    stopObservingViewport?.()
  })

  return { stack, panelMode, answerInputOpen, answerInWorkspace, shortPanel, overlayStyle, holdBounds }
}
