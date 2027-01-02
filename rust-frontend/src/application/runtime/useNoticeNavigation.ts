import { shallowRef, watch, type Ref } from 'vue'
import { notificationLink, type SessionLink } from '../../domain/scope'
import type { NotificationPort } from '../../ports/notifications'

// A verified notice can still be waiting for the workspace or a fresh directory.
// Keep its lifetime until the last navigation decision. Legacy links have no ticket.
export type NoticeLink = SessionLink & { signal?: AbortSignal }
type Pane = { openNotification(link: NoticeLink): void }

export function useNoticeNavigation(
  port: NotificationPort,
  app: AbortSignal,
  workspace: Ref<Pane | null>,
  currentIdentity: () => string,
) {
  const pending = shallowRef<NoticeLink | null>(null)
  let lookup: AbortController | undefined

  function clear() {
    lookup?.abort()
    pending.value = null
  }
  function restoreLink(hash: URLSearchParams) {
    pending.value = notificationLink(hash.get('target'), hash.get('thread'))
    return !!pending.value
  }
  async function resolveNotice(ticket: unknown) {
    const identity = currentIdentity()
    if (!identity || typeof ticket !== 'string' || !/^[\w-]{32}$/.test(ticket)) return
    lookup?.abort()
    lookup = new AbortController()
    const signal = AbortSignal.any([app, port.deviceLifetime(), lookup.signal])
    try {
      signal.throwIfAborted()
      const dest = await port.open(ticket, signal)
      if (!signal.aborted && identity === currentIdentity()) pending.value = { ...dest, signal }
    } catch {
      // Expired, revoked or superseded tickets must leave the current session intact.
    }
  }
  watch([workspace, pending], ([pane, link]) => {
    if (!pane?.openNotification || !link || app.aborted || !currentIdentity()) return
    pending.value = null
    if (!link.signal?.aborted) pane.openNotification(link)
  })
  return { clear, restoreLink, resolveNotice }
}
