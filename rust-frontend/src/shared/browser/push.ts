import type { PushBinding } from '../../ports/notifications'

export function supportsPush() {
  return (
    window.isSecureContext &&
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    'Notification' in window
  )
}

export async function removePush(signal: AbortSignal) {
  const registration = await navigator.serviceWorker?.getRegistration()
  signal.throwIfAborted()
  const subscription = await registration?.pushManager.getSubscription()
  signal.throwIfAborted()
  await subscription?.unsubscribe()
}

// Browser permission, registration and subscription are not abortable. Guard
// each continuation before initiating another side effect or exposing keys.
export async function enablePush(
  publicKey: string,
  signal: AbortSignal,
): Promise<PushBinding | 'permission' | 'worker'> {
  const result = await Notification.requestPermission()
  signal.throwIfAborted()
  if (result !== 'granted') return 'permission'
  const registration = await navigator.serviceWorker.getRegistration()
  signal.throwIfAborted()
  if (!registration?.active) return 'worker'
  const key = Uint8Array.from(atob(publicKey.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0))
  const existing = await registration.pushManager.getSubscription()
  signal.throwIfAborted()
  if (
    existing &&
    String(new Uint8Array(existing.options.applicationServerKey ?? new ArrayBuffer(0))) !== String(key)
  ) {
    await existing.unsubscribe()
    signal.throwIfAborted()
  }
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: key,
  })
  signal.throwIfAborted()
  const keys = subscription.toJSON().keys
  if (!keys) throw new Error()
  return { endpoint: subscription.endpoint, keys: { auth: keys.auth, p256dh: keys.p256dh } }
}
