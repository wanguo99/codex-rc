import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { copyText } from '../../clipboard'
import type { ContentField, Item, ItemContentPage } from '../../domain/session'
import { observeVisibility } from '../../observeVisibility'

type MessageProps = {
  item: Item
  messageAnchor?: string
  turnId?: string
  threadId?: string
  delivery?: { images?: string[]; releaseImages?: () => void }
  loadContent?: (field: ContentField, offset: number, signal: AbortSignal) => Promise<ItemContentPage>
}
type CopyField = 'text' | 'output'

/** Local expansions belong to a displayed message, never to a component instance
 * or a thread ID alone. Streaming replaces the immutable item on every frame. */
export function useMessageBody(
  props: MessageProps,
  imageBox: Readonly<Ref<HTMLElement | null>>,
  publish: (key: string, text?: string) => void,
) {
  const extra = ref<{ text: string; nextOffset: number | null }>()
  const contentError = ref('')
  const loading = ref(false)
  const shownText = computed(() => extra.value?.text ?? props.item.text ?? '')
  const shownOutput = computed(() => props.item.output ?? '')
  const copyFeedback = ref<{ field: CopyField; copied: boolean } | null>(null)
  let copyTimer: number | undefined
  let copyGeneration = 0
  let contentRequest: AbortController | undefined

  function stopReading() {
    contentRequest?.abort()
    loading.value = false
    contentError.value = ''
  }
  watch(
    () => !!props.loadContent,
    (available) => {
      if (!available) stopReading()
    },
  )
  function clear(anchor?: string) {
    stopReading()
    if (extra.value && anchor) publish(anchor)
    extra.value = undefined
    copyGeneration++
    clearTimeout(copyTimer)
    copyFeedback.value = null
  }
  const identity = [
    () => props.messageAnchor,
    () => props.item.id,
    () => props.item.type,
    () => props.threadId,
    () => props.turnId,
  ] as const
  watch(identity, (_, [anchor]) => clear(anchor))
  onBeforeUnmount(() => clear(props.messageAnchor))

  const canLoadText = computed(
    () =>
      props.item.status !== 'inProgress' &&
      !!props.loadContent &&
      props.item.truncatedText &&
      extra.value?.nextOffset !== null,
  )
  async function moreText() {
    if (!props.loadContent || loading.value || !canLoadText.value) return
    loading.value = true
    const ctl = (contentRequest = new AbortController())
    contentError.value = ''
    try {
      const prior = extra.value
      const offset = prior?.nextOffset ?? 0
      const page = await props.loadContent('text', offset, ctl.signal)
      if (ctl.signal.aborted) return
      const nextOffset = page.nextOffset ?? null
      if (
        typeof page.text !== 'string' ||
        (nextOffset !== null && (!Number.isSafeInteger(nextOffset) || nextOffset <= offset))
      )
        throw new Error('正文分页未推进，请重试。')
      extra.value = { text: (prior?.text ?? '') + page.text, nextOffset }
      if (props.messageAnchor) publish(props.messageAnchor, extra.value.text)
    } catch (e) {
      if (!ctl.signal.aborted) contentError.value = (e as Error).message
    } finally {
      if (!ctl.signal.aborted) loading.value = false
    }
  }

  async function copy(field: CopyField) {
    const started = ++copyGeneration
    const current = () => started === copyGeneration
    const copied = await copyText(field === 'output' ? shownOutput.value : shownText.value, current)
    if (!current()) return
    copyFeedback.value = { field, copied }
    clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => (copyFeedback.value = null), 1500)
  }
  function copyLabel(field: CopyField, label: string) {
    if (copyFeedback.value?.field !== field) return label
    return copyFeedback.value.copied ? '已' + label : '复制失败'
  }

  const local = computed(() => props.delivery?.images)
  const userText = computed(() => {
    const text = shownText.value
    const lines = props.item.imageLines
    if (lines?.length)
      return text
        .split('\n')
        .filter((s, i) => s !== '[image]' || !lines.includes(i))
        .join('\n')
    return local.value?.length ? text.split('\n').slice(0, -local.value.length).join('\n') : text
  })
  const images = useMessageImages(props, imageBox, identity)
  return {
    shownText,
    shownOutput,
    canLoadText,
    contentError,
    loading,
    moreText,
    copy,
    copyLabel,
    local,
    userText,
    ...images,
  }
}

function useMessageImages(
  props: MessageProps,
  imageBox: Readonly<Ref<HTMLElement | null>>,
  identity: readonly (() => string | undefined)[],
) {
  const previews = ref<string[]>([])
  const failed = ref(false)
  let imageRead: AbortController | undefined
  async function readImages() {
    if (!props.loadContent) return
    failed.value = false
    imageRead?.abort()
    const request = (imageRead = new AbortController())
    try {
      const result = await props.loadContent('images', 0, request.signal)
      if (request.signal.aborted) return
      previews.value = (result.images ?? []).filter(
        (img): img is string => typeof img === 'string' && img.startsWith('data:image/jpeg;base64,'),
      )
      failed.value = previews.value.length !== props.item.imageLines?.length
      if (!failed.value) props.delivery?.releaseImages?.()
    } catch {
      if (!request.signal.aborted) failed.value = true
    }
  }
  watch(
    // Compare the actual element. Watching a shallow template ref directly
    // forces this entire watch to fire even when the image identity is unchanged.
    // The live frame can omit the same client ID that HTTP reports as null.
    [
      () => imageBox.value,
      () => props.item.clientId ?? null,
      () => props.item.imageLines?.join(','),
      ...identity,
    ],
    ([box], _, cleanup) => {
      failed.value = false
      previews.value = []
      if (!box || !props.item.imageLines?.length) return
      let observer: IntersectionObserver | undefined
      cleanup(() => {
        observer?.disconnect()
        observer = undefined
        imageRead?.abort()
      })
      if (typeof IntersectionObserver === 'undefined') {
        failed.value = true
        return
      }
      observer = observeVisibility(box, (visible) => {
        if (!visible || !observer) return
        observer.disconnect()
        observer = undefined
        void readImages()
      })
    },
  )
  return { previews, failed, readImages }
}
