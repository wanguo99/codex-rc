import { computed, nextTick, reactive, ref, watch, type Ref } from 'vue'
import { sameOperationId, type CommandRecord, type OperationState } from '../domain/operation'
import type { SessionRef } from '../domain/scope'
import type { Answer, Pending } from '../domain/session'
import { messageKey } from '../messageSearch'
import type { SessionCommand } from '../domain/operation'
import type { SubmissionPreview } from './commandStore'
import { rowKey } from './sessionCatalogStore'
import type { useTranscriptReader } from './transcriptStore'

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
}

type Preview = OutgoingMessage & {
  scope: SessionRef
  operationId?: string
  baseline: Set<string>
  expectedTurnId?: string | null
  requestKey?: string
  textOnly: boolean
}

type PreviewOptions = Pick<Preview, 'textOnly' | 'expectedTurnId' | 'message' | 'requestKey'>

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

export function useOutgoingMessages(reader: ReturnType<typeof useTranscriptReader>, archived: Ref<boolean>) {
  const { selected, transcript, chat } = reader
  const outgoing = ref<Preview[]>([])
  let sequence = 0
  const showing = (scope: SessionRef) =>
    !!selected.value && !archived.value && rowKey(selected.value) === rowKey(scope)
  const visibleOutgoing = computed(() => outgoing.value.filter((item) => showing(item.scope)))
  const messages = computed(() =>
    (transcript.value?.turns ?? []).flatMap((turn) =>
      turn.items
        .filter((item) => item.type === 'userMessage')
        .map((item) => ({ key: messageKey(turn.id, item.id), turnId: turn.id, item })),
    ),
  )

  function reconcile() {
    const candidates = visibleOutgoing.value
    if (!candidates.length) return
    const claimed = new Set<string>()
    const reflected = new Set<string>()
    const earlier: Preview[] = []
    for (const preview of candidates) {
      const id = preview.operationId
      if (!id || preview.state === 'rejected') {
        earlier.push(preview)
        continue
      }
      const exact = messages.value.find(({ item }) => item.clientId && sameOperationId(item.clientId, id))
      const possible =
        exact || (!preview.textOnly && !preview.requestKey)
          ? []
          : messages.value.filter(
              ({ key, turnId, item }) =>
                !item.clientId &&
                !claimed.has(key) &&
                !preview.baseline.has(key) &&
                (!preview.expectedTurnId || preview.expectedTurnId === turnId) &&
                item.text === preview.text,
            )
      // Without an ID, ambiguous equal inputs are not evidence of delivery.
      const match = exact ?? (possible.length === 1 ? possible[0] : undefined)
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
      reflected.add(preview.id)
    }
    if (!reflected.size) return
    outgoing.value = outgoing.value.filter((item) => !reflected.has(item.id))
    for (const preview of earlier)
      for (const key of claimed) if (key !== preview.provisionalEcho) preview.baseline.add(key)
  }
  watch(transcript, reconcile)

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
    return {
      submitted(id, turn) {
        if (turn !== undefined) item.expectedTurnId = turn
        // Only the adapter assigns a real operation ID, after all preflight
        // checks. Never journal the temporary UI ID or the message content.
        if (showing(scope)) item.baseline = new Set(messages.value.map(({ key }) => key))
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
  return { outgoing, visibleOutgoing, attempt, previewMessage, previewAnswer, previewQueued, updateMessage }
}
