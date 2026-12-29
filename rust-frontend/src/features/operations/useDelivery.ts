import { computed, ref, watch, type Ref } from 'vue'
import type { useCommands } from '../../application/commands'
import { composerText } from '../../domain/composer'
import { formatFileAttachment } from '../../domain/fileAttachments'
import type { PlanRequest } from '../../domain/planRequest'
import type { SessionRef } from '../../domain/scope'
import type { ComposerInput, useSessionDrafts, useDraftRecovery, useAttachments } from '../composer'
import type { useOutgoingMessages } from './outgoingMessages'

// Keep the original input and its preview together until the command
// service reports whether the attempt reached the transport.
export function useDelivery(
  { draft, images, inputScope }: Pick<ReturnType<typeof useDraftRecovery>, 'draft' | 'images' | 'inputScope'>,
  drafts: Pick<ReturnType<typeof useSessionDrafts>, 'freeze'>,
  {
    fileError,
    attachmentReading,
  }: Pick<ReturnType<typeof useAttachments>, 'fileError' | 'attachmentReading'>,
  commands: Pick<
    ReturnType<typeof useCommands>,
    'canSend' | 'control' | 'error' | 'sendingMessage' | 'submit' | 'checkMessage'
  >,
  planMode: { starting: Readonly<Ref<boolean>>; requestKind(scope: SessionRef): PlanRequest | undefined },
  {
    visibleOutgoing,
    previewMessage,
    attempt,
  }: Pick<ReturnType<typeof useOutgoingMessages>, 'visibleOutgoing' | 'previewMessage' | 'attempt'>,
  followReply: () => void,
  mayRetry: (scope: SessionRef) => boolean,
) {
  const { canSend, error: commandError } = commands
  const composerInput = ref<InstanceType<typeof ComposerInput> | null>(null)
  const messageInput = computed(() => composerText(draft.value, images.value.length ? 'image' : 'message'))
  const inputReady = computed(
    () =>
      !!inputScope.value &&
      canSend.value &&
      !planMode.starting.value &&
      !attachmentReading.value &&
      !composerInput.value?.composing,
  )
  async function requestPlan(scope: SessionRef, text: string, signal: AbortSignal, kind: PlanRequest) {
    if (kind !== planMode.requestKind(scope) || !inputReady.value || signal.aborted)
      return '会话已变化，请重新核对。'
    return (await send(text, signal, kind)) ? '' : commandError.value || '请核对发送结果。'
  }
  function send(template?: string, planSignal?: AbortSignal, planUpdate?: PlanRequest) {
    const scope = inputScope.value
    const thread = commands.control.value?.thread
    const { text, valid } = template === undefined ? messageInput.value : composerText(template, 'prompt')
    if (!scope || !thread || !inputReady.value || !valid) return
    const expectedTurnId = thread.activeTurnId
    const original = template === undefined ? drafts.freeze(scope) : undefined
    const attachments = original?.images ?? []
    const documents = original?.files ?? []
    if (original) fileError.value = ''
    const message = {
      kind: 'message' as const,
      // A plan request must stay on the turn the user inspected.
      followCurrent: (!planSignal && commands.control.value?.serialMessages) || undefined,
      inputVersion: commands.control.value?.inputVersion ?? undefined,
      text,
      expectedTurnId,
      ...(attachments.length ? { images: attachments } : {}),
      ...(documents.length ? { files: documents } : {}),
    }
    const preview = previewMessage(
      scope,
      [text, ...documents.map(formatFileAttachment), ...attachments.map(() => '[image]')]
        .filter(Boolean)
        .join('\n'),
      { expectedTurnId, textOnly: !attachments.length && !documents.length, message, planUpdate },
      original?.restore,
    )
    const result = commands.submit(message, preview, planSignal)
    if (commands.sendingMessage.value) {
      followReply()
      if (template === undefined) composerInput.value?.dismissKeyboard()
    }
    return result
  }
  const retryPrompt = ref<{
    id: string
    origin: HTMLElement
    expectedTurnId: string | null
    inputVersion?: string
  } | null>(null)
  function deliveryAction(id: string, origin: HTMLElement) {
    const item = visibleOutgoing.value.find((entry) => entry.id === id)
    if (!item?.message) return
    if (item.state === 'unknown' && item.operationId) void commands.checkMessage(item.scope, item.operationId)
    else if (item.state === 'rejected') {
      const control = commands.control.value
      retryPrompt.value = {
        id,
        origin,
        expectedTurnId: control ? control.thread.activeTurnId : item.message.expectedTurnId,
        inputVersion: control ? (control.inputVersion ?? undefined) : item.message.inputVersion,
      }
    }
  }
  const retryItem = computed(() =>
    visibleOutgoing.value.find((item) => item.id === retryPrompt.value?.id && item.state === 'rejected'),
  )
  watch(retryItem, (item) => {
    if (!item) retryPrompt.value = null
  })
  function retryMessage() {
    const item = retryItem.value
    const prompt = retryPrompt.value
    retryPrompt.value = null
    if (!item?.message || !prompt) return
    if (!inputReady.value || !mayRetry(item.scope)) {
      commandError.value = '当前会话暂时无法发送，请稍后重试。'
      return
    }
    if (!item.textOnly && Date.now() - item.startedAtMs > 15 * 60_000) {
      commandError.value = '附件已过期，请重新选择。'
      return
    }
    const { expectedTurnId, inputVersion } = prompt
    if (
      item.planUpdate &&
      (item.planUpdate !== planMode.requestKind(item.scope) ||
        expectedTurnId !== item.message.expectedTurnId ||
        inputVersion !== item.message.inputVersion)
    ) {
      commandError.value = '会话已变化，请从工作计划重新发起。'
      return
    }
    void commands.submit(
      { ...item.message, expectedTurnId, inputVersion, followCurrent: undefined },
      attempt(item),
    )
    if (commands.sendingMessage.value) followReply()
  }
  function composerKey(event: KeyboardEvent) {
    if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat) return
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      inputReady.value &&
      (draft.value || images.value.length)
    ) {
      event.preventDefault()
      send()
    }
  }

  return {
    composerInput,
    messageInput,
    inputReady,
    requestPlan,
    send,
    retryPrompt,
    deliveryAction,
    retryMessage,
    composerKey,
  }
}
