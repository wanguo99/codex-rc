import { useTemplateRef, ref, watch, useId } from 'vue'
import { LIST_WIDTH } from '../../domain/appearance'
export function useListResize(props: { mobile: boolean }, save: (width: number) => void) {
  const sessions = useTemplateRef<HTMLElement>('sessions')
  const listId = useId()
  const dragWidth = ref<number | null>(null)
  let drag: { pointer: number; x: number; width: number } | undefined

  function boundedWidth(width: number) {
    return Math.min(LIST_WIDTH.max, Math.max(LIST_WIDTH.min, Math.round(width)))
  }
  function beginResize(event: PointerEvent) {
    if (!event.isPrimary || event.button !== 0 || !sessions.value) return
    const separator = event.currentTarget as HTMLElement
    const width = sessions.value.offsetWidth
    separator.focus({ preventScroll: true })
    separator.setPointerCapture(event.pointerId)
    drag = { pointer: event.pointerId, x: event.clientX, width }
  }
  function resizeList(event: PointerEvent) {
    if (drag?.pointer !== event.pointerId) return
    dragWidth.value = boundedWidth(drag.width + event.clientX - drag.x)
  }
  function cancelResize() {
    drag = undefined
    dragWidth.value = null
  }
  function finishResize(event: PointerEvent) {
    if (drag?.pointer !== event.pointerId) return
    const width = sessions.value?.offsetWidth
    if (dragWidth.value !== null && width !== undefined && width !== drag.width) save(width)
    cancelResize()
  }
  function resizeByKey(event: KeyboardEvent) {
    if (!sessions.value || drag) return
    const width = sessions.value.offsetWidth
    const widths: Record<string, number | undefined> = {
      ArrowLeft: width - 12,
      ArrowRight: width + 12,
      Home: LIST_WIDTH.min,
      End: LIST_WIDTH.max,
    }
    const nextWidth = widths[event.key]
    if (nextWidth === undefined) return
    event.preventDefault()
    save(boundedWidth(nextWidth))
  }
  watch(() => props.mobile, cancelResize)
  return { listId, dragWidth, beginResize, resizeList, cancelResize, finishResize, resizeByKey }
}
