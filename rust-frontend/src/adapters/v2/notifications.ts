import { notificationLink } from '../../domain/scope'
import { request, deviceLifetime } from '../http/client'
import type { ApiSchema } from './schema'
import type { NotificationPort, NotificationChange } from '../../ports/notifications'

const path = '/api/v2/notifications'

function status(view: ApiSchema<'NotificationStatus'>, change?: NotificationChange) {
  const { enabled, bark, publicKey } = view
  if (
    typeof enabled !== 'boolean' ||
    typeof bark !== 'boolean' ||
    typeof publicKey !== 'string' ||
    !publicKey ||
    (change && ('subscription' in change ? enabled !== !!change.subscription : bark !== !!change.barkKey))
  )
    throw new Error()
  return { enabled, bark, publicKey }
}

export const notificationPort: NotificationPort = {
  deviceLifetime,
  async open(ticket, signal) {
    if (!/^[\w-]{32}$/.test(ticket)) throw new Error()
    const { target, thread } = await request<ApiSchema<'NotificationLink'>>(
      path + '/open/' + ticket,
      undefined,
      'GET',
      signal,
    )
    const link = notificationLink(target, thread)
    if (!link) throw new Error()
    return link
  },
  async read(signal) {
    // Retain the original bounded retry window while allowing early dismissal.
    const read = AbortSignal.any([signal, AbortSignal.timeout(45_000)])
    return status(await request(path, undefined, 'GET', read))
  },
  async change(body) {
    return status(await request(path, body satisfies ApiSchema<'NotificationChange'>, 'PUT'), body)
  },
  async test() {
    const { channel } = await request<ApiSchema<'DeliveryResult'>>(path + '/test', {})
    if (channel !== 'web' && channel !== 'bark' && channel !== 'failed') throw new Error()
    return channel
  },
}
