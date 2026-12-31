import { computed, ref, shallowReactive, watch } from 'vue'
import { interactionKey } from '../../domain/scope'
import type { Pending, Answer } from '../../domain/session'
import {
  canDismissAsync,
  InteractionChanged,
  InteractionUnavailable,
  interactionIssue,
  sameAnswerRequest,
} from '../../domain/interactionWindows'
import { keyOf, type Group, type Entry, type DockProps } from './dock'

type PendingWindows = {
  groups: Map<string, Group>
  reads: Map<string, AbortController>
  hidden: Set<string>
  front: () => Entry | undefined
  activeRequests: (group: Group) => boolean
  restoreFocus: (id: string) => void
  hide: (id: string, group: Group, request: Pending) => void
  pump: () => void
  resolved: () => void
}

export function useDockDelivery(
  props: DockProps,
  { groups, reads, hidden, front, activeRequests, restoreFocus, hide, pump, resolved }: PendingWindows,
) {
  const submitting = ref<string | null>(null)
  const deferredAnswers = shallowReactive(
    new Map<string, { group: Group; request: Pending; value: Answer; clearPreview?: () => void }>(),
  )
  const visibleDeferred = computed(() =>
    [...deferredAnswers].filter(([, answer]) => props.canNotify(answer.group.source.scope)),
  )
  function isDelivering(id: string) {
    return deferredAnswers.has(id) || submitting.value === id
  }
  watch(
    () =>
      [...groups.values()].flatMap((group) =>
        (group.snapshot?.pending ?? []).flatMap((item) =>
          !item.dismissVersion && props.responseState(group.source.scope, item.key) === 'confirmed'
            ? [{ group, item }]
            : [],
        ),
      ),
    (confirmed) => {
      for (const { group, item } of confirmed) {
        const key = interactionKey(group.source.scope, item.key)
        if (hidden.has(key)) continue
        restoreFocus(key)
        hide(key, group, item)
      }
    },
  )
  watch(
    () =>
      [...groups.values()].flatMap((group) =>
        [...group.drafts].flatMap(([key, draft]) =>
          draft.receiptNotice ? [{ group, key, notice: draft.receiptNotice }] : [],
        ),
      ),
    (updates) => {
      for (const { group, key, notice } of updates) {
        group.windowErrors.set(key, notice)
        hidden.delete(interactionKey(group.source.scope, key))
        group.refresh = group.urgent = group.mustVerify = true
        delete group.drafts.get(key)?.receiptNotice
      }
      if (updates.length) pump()
    },
  )
  function canUseRequest(group: Group, request: Pending, status = group.lastStatus) {
    return (
      !submitting.value &&
      !props.busy &&
      !group.mustVerify &&
      status === 'ready' &&
      !!group.snapshot?.permitted &&
      !group.snapshot.blocked &&
      group.source.keys.includes(request.key) &&
      !request.submitted &&
      !props.responseState(group.source.scope, request.key) &&
      (request.method !== 'agentMessage/asyncQuestion' || group.snapshot.messagePermitted)
    )
  }
  function canDeferAnswer(group: Group, request: Pending) {
    return (
      request.method === 'agentMessage/asyncQuestion' &&
      !interactionIssue(request) &&
      !!request.responseDisabled &&
      !!group.snapshot?.pending.some((item) => item.blocking !== false)
    )
  }
  function removeDeferred(id: string) {
    deferredAnswers.get(id)?.clearPreview?.()
    return deferredAnswers.delete(id)
  }
  function cancelGroupAnswers(group: Group, reason?: string) {
    for (const [id, answer] of deferredAnswers) {
      if (answer.group !== group) continue
      removeDeferred(id)
      if (reason) group.windowErrors.set(answer.request.key, reason)
    }
  }
  function withdraw(group: Group, error: InteractionUnavailable) {
    group.unavailable = group.mustVerify = true
    group.snapshot = null
    group.error = error.message
    cancelGroupAnswers(group, '排队答案未发送，请重新核验后作答。')
  }
  function answer(group: Group, key: string, value: Answer) {
    const scope = group.source.scope
    const request = group.snapshot?.pending.find((item) => item.key === key)
    const id = interactionKey(scope, key)
    const entry = front()
    if (
      !request ||
      isDelivering(id) ||
      entry?.group !== group ||
      entry.request?.key !== key ||
      !canUseRequest(group, request, props.status(scope))
    )
      return
    if (value.dismiss) {
      // Another pending approval may prevent a reply, but closing this
      // individual question neither sends user input nor queues an answer.
      if (canDismissAsync(request)) void submitAnswer(group, request, value)
    } else if (interactionIssue(request)) return
    else if (request.responseDisabled) {
      if (canDeferAnswer(group, request)) {
        restoreFocus(id)
        group.notices.delete(key)
        group.windowErrors.delete(key)
        deferredAnswers.set(id, {
          group,
          request,
          value,
          clearPreview: props.previewQueued?.(scope, request, value),
        })
      }
    } else void submitAnswer(group, request, value)
  }
  function sendDeferredAnswer() {
    for (const [id, { group, request, value }] of deferredAnswers) {
      const current = group.snapshot?.pending.find(({ key }) => key === request.key)
      if (
        !current ||
        !canUseRequest(group, current, props.status(group.source.scope)) ||
        current.responseDisabled
      )
        continue
      removeDeferred(id)
      // The temporary block can clear while this exact signed question remains
      // unchanged. Everything else, including the signature, must still match.
      if (
        request.contextVersion !== current.contextVersion ||
        !sameAnswerRequest({ ...request, responseDisabled: current.responseDisabled }, current)
      ) {
        group.notices.set(request.key, '排队答案未发送，请按最新内容作答。')
        continue
      }
      // Submit once through the same fresh read and operation journal as a direct answer.
      void submitAnswer(group, current, value)
      break
    }
  }
  async function submitAnswer(group: Group, request: Pending, value: Answer) {
    const scope = group.source.scope
    const groupKey = keyOf(scope)
    const { key } = request
    const id = interactionKey(scope, key)
    const version = value.dismiss ? 'dismissVersion' : 'contextVersion'
    const ownsRevision = () =>
      groups.get(groupKey) === group &&
      group.source.keys.includes(key) &&
      group.snapshot?.pending.some((item) => item.key === key && item[version] === request[version]) === true
    const current = () => ownsRevision() && props.status(scope) === 'ready'
    // Hide the card immediately while keeping the verified scope and draft alive.
    // Only a successful receipt or upstream resolution keeps it dismissed.
    restoreFocus(id)
    submitting.value = id
    reads.get(groupKey)?.abort()
    group.mustVerify = true
    group.notices.delete(key)
    group.windowErrors.delete(key)
    let confirmed = false
    try {
      const result = await props.respond(scope, request, value, current)
      if (ownsRevision()) {
        if (result.state === 'confirmed') {
          confirmed = true
          // The signed receipt hides only this revision. An edit can reuse the ID.
          if (!value.dismiss) hide(id, group, request)
          resolved()
        } else if (result.state === 'awaiting_confirmation' || result.state === 'submitting') {
          // The pending index still shows the request until upstream resolves it.
          if (!value.dismiss) hide(id, group, request)
        }
      }
    } catch (error) {
      if (ownsRevision()) {
        if (error instanceof InteractionUnavailable) withdraw(group, error)
        else if (error instanceof InteractionChanged && props.responseState(scope, key) !== 'unknown')
          group.notices.set(key, error.message)
        else group.windowErrors.set(key, (error as Error).message)
      }
    } finally {
      submitting.value = null
      if (groups.get(groupKey) === group) {
        group.refresh =
          !confirmed ||
          activeRequests(group) ||
          group.source.keys.some((requestKey) => !hidden.has(interactionKey(scope, requestKey)))
        group.urgent = group.refresh && !group.unavailable
      }
      pump()
    }
  }

  function hasDelivery(group: Group) {
    if ([...deferredAnswers.values()].some((answer) => answer.group === group)) return true
    return (
      !!submitting.value &&
      group.snapshot?.pending.some(({ key }) => interactionKey(group.source.scope, key) === submitting.value)
    )
  }
  watch(
    () => props.busy,
    (busy) => {
      if (!busy) sendDeferredAnswer()
    },
    { flush: 'post' },
  )

  function clearDeferred() {
    for (const id of deferredAnswers.keys()) removeDeferred(id)
  }
  return {
    submitting,
    removeDeferred,
    sendDeferredAnswer,
    cancelGroupAnswers,
    withdraw,
    isDelivering,
    hasDelivery,
    clearDeferred,
    deferredCount: () => deferredAnswers.size,
    canDeferAnswer,
    canUseRequest,
    answer,
    visibleDeferred,
  }
}
