import { computed, nextTick, reactive, ref, shallowRef, watch, type Ref } from 'vue'
import {
  operationKey,
  sameOperationId,
  type CommandRecord,
  type OperationState,
  type SessionCommand,
} from '../../domain/operation'
import { sessionRefKey as rowKey, type SessionRef } from '../../domain/scope'
import type { Answer, Pending, HistoryPage } from '../../domain/session'
import { messageKey } from '../../messageSearch'
import type { SubmissionPreview } from '../../application/commands'

type Reader = {
  selected: Readonly<Ref<SessionRef | null>>
  transcript: Readonly<Ref<HistoryPage | null>>
  chat: Readonly<Ref<HTMLElement | null>>
  inputVerified: Readonly<Ref<boolean>>
  historyRead: Readonly<Ref<boolean>>
}

export type OutgoingMessage = {
  id: string
  type: 'userMessage'
  text: string
  startedAtMs: number
  state: OperationState | 'queued'
  images?: string[]
  message?: Extract<SessionCommand, { kind: 'message' }>
  reviewed?: boolean
  before?: string
  provisionalEcho?: string
  releaseImages?: () => void
}

type Preview = OutgoingMessage & {
  scope: SessionRef
  operationId?: string
  baseline: Set<string>
  after?: { turn: string; item: string } | null
  expectedTurnId?: string | null
  requestKey?: string
  textOnly: boolean
  planUpdate?: SubmissionPreview['planUpdate']
}

type PreviewOptions = Pick<Preview, 'textOnly' | 'expectedTurnId' | 'message' | 'requestKey' | 'planUpdate'>

// Async answers become native user messages. Mirror the displayed transcript
// (including its UTF-8 title limit), never the native reply envelope.
function answerText(request: Pending, answer: Answer) {
  if (request.method !== 'agentMessage/asyncQuestion' || !request.questions?.length) return
  const lines: string[] = []
  for (const q of request.questions) {
    const values = answer.answers?.[q.id]
    if (q.isSecret || values?.length !== 1 || !values[0]) return
    const bytes = new TextEncoder().encode(q.question).subarray(0, 512)
    const title = new TextDecoder('utf-8', { ignoreBOM: true }).decode(bytes, { stream: true })
    lines.push(`> ${title.replace(/[\r\n]/g, ' ')}\n\n${values[0]}`)
  }
  return lines.join('\n\n')
}

export function useOutgoingMessages(reader: Reader, archived: Ref<boolean>) {
  const { selected, transcript, chat } = reader
  const outgoing = ref<Preview[]>([])
  let sequence = 0
  const showing = (scope: SessionRef) =>
    !!selected.value && !archived.value && rowKey(selected.value) === rowKey(scope)
  const visibleOutgoing = computed(() =>
    reader.inputVerified.value ? outgoing.value.filter((item) => showing(item.scope)) : [],
  )
  function unknownMessage(scope: SessionRef, id: string) {
    return visibleOutgoing.value.find(
      (item) =>
        item.state === 'unknown' &&
        item.message &&
        item.operationId &&
        rowKey(item.scope) === rowKey(scope) &&
        sameOperationId(item.operationId, id),
    )
  }
  // Hand the sender's images to the matching native bubble until the lazy
  // thumbnail read succeeds. Keep at most one upload budget in this view.
  // A matched row owns its preview key as long as its native record is visible.
  // Keep identifiers only after releasing the transient attachment previews.
  type Echo = OutgoingMessage & { operationId: string; provisionalEcho: string }
  const sent = shallowRef<Echo[]>([])
  watch(
    [() => selected.value && rowKey(selected.value), archived],
    () => {
      sent.value = []
    },
    { flush: 'sync' },
  )
  // Exact echoes have left the pending array, but still own transient
  // uploads. Apply the same revocation to both collections.
  function retainOutgoing(keep?: (scope: SessionRef) => boolean) {
    outgoing.value = outgoing.value.filter((item) => keep?.(item.scope))
    if (!selected.value || !keep?.(selected.value)) sent.value = []
  }
  const visibleBubbles = computed(() =>
    reader.inputVerified.value && sent.value.length
      ? [...visibleOutgoing.value, ...sent.value]
      : visibleOutgoing.value,
  )
  const messages = computed(() =>
    (transcript.value?.turns ?? []).flatMap((turn, turnIndex) =>
      turn.items.flatMap((item, itemIndex) =>
        item.type === 'userMessage'
          ? [{ key: messageKey(turn.id, item.id), turnId: turn.id, item, turnIndex, itemIndex }]
          : [],
      ),
    ),
  )

  // The set of seen user IDs cannot exclude a newly prepended page. Locate
  // the original tail again by native IDs, including an agent reply within
  // the active turn. A missing anchor cannot establish a later position.
  function hasTextAnchor(preview: Preview): preview is Preview & Required<Pick<Preview, 'after'>> {
    return preview.after !== undefined && (preview.textOnly || !!preview.requestKey)
  }
  function textMatch(preview: Preview, claimed: Set<string>) {
    if (!hasTextAnchor(preview) || preview.state === 'unknown') return
    const anchor = preview.after
    const turns = transcript.value?.turns ?? []
    const turn = anchor ? turns.findIndex((row) => row.id === anchor.turn) : -1
    const index = anchor ? (turns[turn]?.items.findIndex((item) => item.id === anchor.item) ?? -1) : -1
    if (anchor && index < 0) return
    let match
    for (const row of messages.value) {
      if (
        row.turnIndex < turn ||
        (row.turnIndex === turn && row.itemIndex <= index) ||
        (preview.expectedTurnId && preview.expectedTurnId !== row.turnId) ||
        row.item.clientId ||
        row.item.imageLines?.length ||
        row.item.text !== preview.text ||
        claimed.has(row.key) ||
        preview.baseline.has(row.key)
      )
        continue
      if (match) return // Equal inputs with no unique association.
      match = row
    }
    return match
  }

  const withoutImages = (row: Echo): Echo => ({ ...row, images: undefined, releaseImages: undefined })
  function reconcile() {
    const candidates = visibleOutgoing.value
    if (!candidates.length && !sent.value.length) return
    const byKey = new Map<string, (typeof messages.value)[number]>()
    const byOperation = new Map<string, (typeof messages.value)[number]>()
    for (const message of messages.value) {
      byKey.set(message.key, message)
      if (message.item.clientId) byOperation.set(operationKey(message.item.clientId), message)
    }
    // A text-only association can be corrected when the actual echo arrives
    // later. Leave the earlier native message in its own place.
    const retained: Echo[] = []
    const claimed = new Set<string>()
    for (const row of sent.value) {
      const original = byKey.get(row.provisionalEcho)
      const exact =
        original?.item.clientId && sameOperationId(original.item.clientId, row.operationId)
          ? original
          : byOperation.get(operationKey(row.operationId))
      const match = exact ?? (!original?.item.clientId ? original : undefined)
      if (!match) continue
      let binding = row
      if (
        row.images &&
        (!exact || exact.item.imageLines?.length !== row.images.length || exact.key !== row.provisionalEcho)
      )
        binding = withoutImages(row)
      if (match.key !== row.provisionalEcho) binding = { ...binding, provisionalEcho: match.key }
      retained.push(binding)
      claimed.add(match.key)
    }
    if (retained.length !== sent.value.length || retained.some((row, i) => row !== sent.value[i]))
      sent.value = retained
    if (!candidates.length) return
    const reflected = new Set<string>()
    const earlier: Preview[] = []
    for (const preview of candidates) {
      const id = preview.operationId
      if (!id || preview.state === 'rejected') {
        earlier.push(preview)
        continue
      }
      const exact = byOperation.get(operationKey(id))
      const match = exact ?? textMatch(preview, claimed)
      // A matching native item without a client ID may arrive before HTTP.
      // Show its pending marker in place, but never settle a write by text.
      preview.provisionalEcho = !exact && preview.state !== 'confirmed' ? match?.key : undefined
      if (match) claimed.add(match.key)
      if (!match || preview.provisionalEcho) {
        earlier.push(preview)
        continue
      }
      // An earlier failed message must not jump past a later successful send.
      for (const prior of earlier) prior.before ??= match.key
      const images =
        exact && exact.item.imageLines?.length === preview.images?.length ? preview.images : undefined
      const row: Echo = {
        id: preview.id,
        operationId: id,
        type: 'userMessage',
        state: 'confirmed',
        text: '',
        startedAtMs: preview.startedAtMs,
        provisionalEcho: match.key,
        images,
      }
      if (images?.length)
        row.releaseImages = () => {
          sent.value = sent.value.map((entry) => (entry.id === row.id ? withoutImages(entry) : entry))
        }
      let remaining = 10
      sent.value = [row, ...sent.value].map((entry) => {
        if (!entry.images || (remaining -= entry.images.length) >= 0) return entry
        return withoutImages(entry)
      })
      reflected.add(preview.id)
    }
    if (!reflected.size) return
    outgoing.value = outgoing.value.filter((item) => !reflected.has(item.id))
    for (const preview of earlier) {
      // A rejected bubble participates in ordering, but only its adjacent
      // echo is claimed. Release that binding when it leaves the window.
      if (preview.state === 'rejected') {
        if (preview.before && claimed.has(preview.before)) preview.baseline.add(preview.before)
        else preview.baseline.clear()
        continue
      }
      if (!hasTextAnchor(preview)) continue
      for (const key of claimed) if (key !== preview.provisionalEcho) preview.baseline.add(key)
    }
  }
  watch([transcript, reader.inputVerified], reconcile)

  function reject(item: Preview) {
    if (item.state === 'rejected' || !outgoing.value.includes(item)) return
    item.state = 'rejected'
    item.provisionalEcho = undefined
    item.baseline.clear()
  }

  function updateMessage(
    record: CommandRecord,
    scope: Pick<SessionRef, 'target' | 'threadId'> & { epoch?: string },
  ) {
    const item = outgoing.value.find(
      (entry) =>
        entry.scope.target === scope.target &&
        entry.scope.epoch === scope.epoch &&
        entry.scope.threadId === scope.threadId &&
        !!entry.operationId &&
        sameOperationId(entry.operationId, record.id),
    )
    if (!item) return
    if (record.state === 'rejected') return reject(item)
    item.state = record.state
    item.reviewed = record.reviewed
    if (record.state === 'unknown') item.provisionalEcho = undefined
    if (record.state === 'confirmed') {
      item.message = undefined
      reconcile()
    }
  }

  function addPreview(
    scope: SessionRef,
    text: string,
    options: PreviewOptions,
    state: 'submitting' | 'queued',
  ) {
    const item = reactive<Preview>({
      ...options,
      images: options.message?.images,
      id: 'preview-' + ++sequence,
      type: 'userMessage',
      startedAtMs: Date.now(),
      scope: { target: scope.target, epoch: scope.epoch, threadId: scope.threadId },
      text,
      baseline: new Set(),
      state,
    })
    // Only answers share a request key. Equal message text does not identify an attempt.
    outgoing.value = outgoing.value
      .filter(
        (previous) =>
          !(
            previous.state === 'rejected' &&
            rowKey(previous.scope) === rowKey(scope) &&
            item.requestKey &&
            previous.requestKey === item.requestKey
          ),
      )
      .slice(-99)
    outgoing.value.push(item)
    if (showing(scope))
      void nextTick(() => {
        if (showing(scope) && chat.value) chat.value.scrollTop = chat.value.scrollHeight
      })
    return item
  }

  function previewMessage(
    scope: SessionRef,
    text: string,
    options: PreviewOptions,
    restoreDraft?: () => boolean,
  ): SubmissionPreview {
    return attempt(addPreview(scope, text, options, 'submitting'), restoreDraft)
  }
  function attempt(item: Preview, restoreDraft?: () => boolean): SubmissionPreview {
    const scope = item.scope
    item.state = 'submitting'
    item.operationId = undefined
    item.reviewed = false
    item.after = undefined
    return {
      planUpdate: item.planUpdate,
      retired: () => !outgoing.value.includes(item),
      submitted(id, turn) {
        if (turn !== undefined) item.expectedTurnId = turn
        // Only the adapter assigns a real operation ID, after all preflight
        // checks. Never journal the temporary UI ID or the message content.
        if (showing(scope)) {
          const page = transcript.value
          const tail = page?.turns.at(-1)
          const last = tail?.items.at(-1)
          if (tail && last) item.after = { turn: tail.id, item: last.id }
          else if (reader.historyRead.value && page && !tail && !page.nextCursor) item.after = null
          if (hasTextAnchor(item)) item.baseline = new Set(messages.value.map(({ key }) => key))
        }
        item.operationId = id
      },
      refused(inputChanged) {
        if (inputChanged && restoreDraft?.())
          outgoing.value = outgoing.value.filter((entry) => entry !== item)
        else reject(item)
      },
    }
  }

  function previewAnswer(scope: SessionRef, request: Pending, answer: Answer) {
    const text = answerText(request, answer)
    if (text) return previewMessage(scope, text, { textOnly: false, requestKey: request.key })
  }
  // Queue ownership stays with the dock. Every way out (cancel, disconnect,
  // changed question or dispatch) retires this visual-only placeholder.
  function previewQueued(scope: SessionRef, request: Pending, answer: Answer) {
    const text = answerText(request, answer)
    if (!text) return
    const preview = addPreview(scope, text, { textOnly: false, requestKey: request.key }, 'queued')
    return () => {
      outgoing.value = outgoing.value.filter((item) => item !== preview)
    }
  }
  return {
    outgoing: outgoing as Readonly<Ref<readonly Preview[]>>,
    retainOutgoing,
    visibleOutgoing,
    unknownMessage,
    visibleBubbles,
    attempt,
    previewMessage,
    previewAnswer,
    previewQueued,
    updateMessage,
  }
}
