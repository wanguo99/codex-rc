import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import {
  INTERACTION_REFRESH_MS,
  canDismissAsync,
  dismissQuestion,
  interactionCards,
  InteractionChanged,
  InteractionUnavailable,
  interactionIssue,
  reuseInteractionSnapshot,
  sameRequestKeys,
  type RequestWindowSnapshot,
  type InteractionCard,
} from '../../domain/interactionWindows'
import { ApiError } from '../../shared/requestFailure'
import type { Answer, Pending } from '../../domain/session'
import { sessionRefKey, type SessionRef } from '../../domain/scope'
import type { InlineProps } from './panel'

export function useInlineInteractions(
  props: InlineProps,
  close: (key?: string) => void,
  denied: (scope: SessionRef, error: ApiError) => void,
) {
  const view = shallowRef<RequestWindowSnapshot | null>(null)
  const verifiedKeys = shallowRef<readonly string[] | null>(null)
  const error = ref('')
  const notice = ref('')
  const loading = ref(false)
  const unavailable = ref(false)
  const blocked = ref(false)
  const answering = ref(false)
  let active = true
  let request: AbortController | undefined
  let timer: number | undefined
  let lastReadAt = 0
  const pending = computed(() =>
    (view.value?.pending ?? []).filter(
      (item) =>
        !props.hiddenKeys.includes(item.key) && props.responseState(props.scope, item.key) !== 'confirmed',
    ),
  )
  const cards = computed(() =>
    pending.value.flatMap((item) => interactionCards(item, view.value?.drafts?.get(item.key))),
  )
  // Until the pending index catches up, hide only confirmed versions.
  // Keep the reader mounted so it can verify a new version of the same key.
  const settled = computed(
    () =>
      !props.scope.hints?.length &&
      props.pendingKeys.length > 0 &&
      props.pendingKeys.every((key) => props.responseState(props.scope, key) === 'confirmed'),
  )
  const unknown = computed(() =>
    pending.value.some((item) => props.responseState(props.scope, item.key) === 'unknown'),
  )
  function closeCard(card: InteractionCard) {
    const key = card.request.key
    if (!dismissQuestion(card, view.value?.drafts?.get(key))) close(key)
  }
  function current() {
    return active && props.connected && (props.complete || !!props.preview)
  }
  const canAnswer = computed(
    () =>
      current() &&
      !props.preview &&
      !!verifiedKeys.value &&
      sameRequestKeys(verifiedKeys.value, props.pendingKeys) &&
      !!view.value?.permitted &&
      view.value.complete &&
      !blocked.value &&
      !props.busy &&
      !answering.value,
  )
  function allowed(item: Pending) {
    return (
      canAnswer.value &&
      props.pendingKeys.includes(item.key) &&
      !props.responseState(props.scope, item.key) &&
      (item.method !== 'agentMessage/asyncQuestion' || !!view.value?.messagePermitted)
    )
  }
  function withdraw(failure: InteractionUnavailable) {
    unavailable.value = true
    view.value = verifiedKeys.value = null
    blocked.value = false
    error.value = failure.message
  }
  function schedule() {
    clearTimeout(timer)
    if (!current() || answering.value) return
    timer = window.setTimeout(
      () => void load(),
      Math.max(1, lastReadAt + INTERACTION_REFRESH_MS - Date.now()),
    )
  }
  async function load(urgent = false) {
    if (!current() || request || answering.value || document.visibilityState === 'hidden') return
    if (!urgent && Date.now() - lastReadAt < INTERACTION_REFRESH_MS) {
      schedule()
      return
    }
    clearTimeout(timer)
    const ctl = (request = new AbortController())
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(15000)])
    const startedKeys = [...props.pendingKeys]
    const revision = props.revision
    let rechecked = false
    lastReadAt = Date.now()
    loading.value = true
    const valid = () =>
      current() && request === ctl && !signal.aborted && sameRequestKeys(startedKeys, props.pendingKeys)
    try {
      const next = await props.read(props.scope, signal, valid)
      if (!valid()) return
      if (unavailable.value) {
        if (!next.complete) return
        unavailable.value = false
        error.value = ''
      }
      // One complete recheck is enough while the confirmed index is
      // unchanged. A new revision or reconnect will trigger another read.
      if (next.complete && settled.value) {
        view.value = null
        rechecked = true
        return
      }
      view.value = reuseInteractionSnapshot(
        view.value,
        next.complete
          ? next
          : {
              ...next,
              pending: view.value?.pending ?? next.pending,
              drafts: view.value?.drafts ?? next.drafts,
            },
      )
      verifiedKeys.value = startedKeys
      blocked.value = next.blocked
      if (!urgent) error.value = ''
      if (props.complete && next.complete && !next.needsAttention && !next.pending.length) close()
    } catch (e) {
      if (active && request === ctl && !ctl.signal.aborted) {
        if (e instanceof InteractionUnavailable) return withdraw(e)
        if (e instanceof ApiError && [401, 403, 404].includes(e.status)) return denied(props.scope, e)
        if (unavailable.value) return
        // Other read errors keep the last card visible, but not actionable.
        verifiedKeys.value = null
        blocked.value = true
        error.value = (e as Error).message
      }
    } finally {
      if (request === ctl) {
        request = undefined
        loading.value = false
        if (!rechecked || props.revision !== revision) schedule()
      }
    }
  }
  async function answer(key: string, value: Answer) {
    const item = pending.value.find((entry) => entry.key === key)
    if (
      !item ||
      !allowed(item) ||
      item.submitted ||
      (value.dismiss ? !canDismissAsync(item) : item.responseDisabled || interactionIssue(item))
    )
      return
    answering.value = true
    error.value = ''
    notice.value = ''
    request?.abort()
    request = undefined
    loading.value = false
    const startedKeys = [...props.pendingKeys]
    const source = sessionRefKey(props.scope)
    const valid = () =>
      current() && sessionRefKey(props.scope) === source && sameRequestKeys(startedKeys, props.pendingKeys)
    try {
      await props.respond(props.scope, item, value, valid)
    } catch (e) {
      if (valid()) {
        if (e instanceof InteractionUnavailable) withdraw(e)
        else if (e instanceof InteractionChanged) notice.value = e.message
        else error.value = (e as Error).message
      }
    } finally {
      if (active) {
        answering.value = false
        verifiedKeys.value = null
        if (unavailable.value || settled.value) {
          // Removing a confirmed key can drop its receipt before the
          // next detail arrives. Do not flash the old disabled buttons.
          view.value = null
          schedule()
        } else void load(true)
      }
    }
  }
  // Membership/connection changes invalidate immediately; unrelated version
  // changes do not abort an in-flight read or replace the active form.
  watch(
    [
      () => sessionRefKey(props.scope),
      () => props.connected,
      () => props.complete,
      () => JSON.stringify([props.pendingKeys, props.scope.hints]),
    ],
    ([scope], [previous]) => {
      if (scope !== previous || props.preview) {
        view.value = null
        error.value = notice.value = ''
        blocked.value = unavailable.value = false
      }
      request?.abort()
      request = undefined
      loading.value = false
      verifiedKeys.value = null
      clearTimeout(timer)
      if (current()) void load(true)
    },
  )
  watch(
    () => props.revision,
    () => void load(),
  )
  watch(
    () => [...(view.value?.drafts?.values() ?? [])].find((draft) => draft.receiptNotice),
    (draft) => {
      if (!draft?.receiptNotice) return
      error.value = draft.receiptNotice
      delete draft.receiptNotice
      verifiedKeys.value = null
      void load(true)
    },
  )
  function visible() {
    if (document.visibilityState === 'visible') void load(true)
  }
  onMounted(() => {
    document.addEventListener('visibilitychange', visible)
    visible()
  })
  onBeforeUnmount(() => {
    document.removeEventListener('visibilitychange', visible)
    active = false
    request?.abort()
    clearTimeout(timer)
  })
  return {
    view,
    error,
    notice,
    loading,
    unavailable,
    retry: () => load(true),
    answering,
    blocked,
    cards,
    unknown,
    settled,
    allowed,
    answer,
    closeCard,
  }
}
