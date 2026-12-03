// Public application shell and immutable static assets only. Never cache API requests or responses.
const CACHE = 'codex-rc-static-shell-v2'
self.addEventListener('install', (event) =>
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) =>
        cache.addAll(['/', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png']),
      )
      .then(() => self.skipWaiting()),
  ),
)
self.addEventListener('activate', (event) =>
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((k) => k.startsWith('codex-rc-static-') && k !== CACHE).map((k) => caches.delete(k)),
        ),
      )
      .then(() => self.clients.claim()),
  ),
)
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url)
  if (
    url.origin !== self.location.origin ||
    event.request.method !== 'GET' ||
    url.pathname.startsWith('/api/')
  )
    return
  if (event.request.mode === 'navigate') {
    event.respondWith(
      (async () => {
        try {
          const response = await fetch(event.request)
          if (
            url.pathname === '/' &&
            response.ok &&
            response.headers.get('content-type')?.includes('text/html')
          ) {
            const copy = response.clone()
            event.waitUntil(
              caches
                .open(CACHE)
                .then((cache) => cache.put('/', copy))
                .catch(() => {}),
            )
          }
          if (response.status < 500 || url.pathname !== '/') return response
          return (await caches.match('/')) ?? response
        } catch {
          return (await caches.match('/')) ?? new Response('Codex RC is offline', { status: 503 })
        }
      })(),
    )
    return
  }
  if (!url.pathname.startsWith('/assets/') && !url.pathname.startsWith('/icons/')) return
  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      const cached = await cache.match(event.request)
      if (cached) return cached
      const response = await fetch(event.request)
      if (response.ok) await cache.put(event.request, response.clone())
      return response
    }),
  )
})
const messages = {
  attention: '有会话等待人工处理',
  complete: '一个会话任务已结束',
  failure: '一个会话状态异常',
  connection: '后台连接已断开',
}
self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data?.json() || {}
  } catch {}
  const kind = Object.prototype.hasOwnProperty.call(messages, data.kind) ? data.kind : 'attention'
  const id = typeof data.threadId === 'string' && data.threadId.length <= 128 ? data.threadId : null
  event.waitUntil(
    self.registration.showNotification('Codex RC', {
      body: messages[kind],
      icon: '/icons/icon-192.png',
      tag: 'codex-rc-' + kind,
      data: { threadId: id },
    }),
  )
})
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const id = event.notification.data?.threadId
  event.waitUntil(
    (async () => {
      const clients = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      if (clients.length) {
        clients[0].postMessage({ type: 'open-thread', threadId: id })
        await clients[0].focus()
      } else await self.clients.openWindow('/' + (id ? '#thread=' + encodeURIComponent(id) : ''))
    })(),
  )
})
