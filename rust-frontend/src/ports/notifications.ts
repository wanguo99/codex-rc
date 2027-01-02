import type { SessionLink } from '../domain/scope'

export interface NotificationStatus {
  enabled: boolean
  bark: boolean
  publicKey: string
}
export interface PushBinding {
  endpoint: string
  keys: { auth: string; p256dh: string }
}

export type NotificationChange = { subscription: PushBinding | null } | { barkKey: string | null }
export type NotificationChannel = 'web' | 'bark' | 'failed'

export interface NotificationPort {
  deviceLifetime(): AbortSignal
  open(ticket: string, signal: AbortSignal): Promise<SessionLink>
  read(signal: AbortSignal): Promise<NotificationStatus>
  change(body: NotificationChange): Promise<NotificationStatus>
  test(): Promise<NotificationChannel>
}
