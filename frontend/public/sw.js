// Public application shell and immutable static assets only. Never cache API requests or responses.
const CACHE = 'codex-rc-static-shell-v4'
const shellPath = new URL(self.registration.scope).pathname
const centralScope = shellPath === '/central/'
async function isShell(response) {
  if (!response?.ok || !response.headers.get('content-type')?.includes('text/html')) return false
  // Only the small public login shell is suitable for offline navigation.
  const text = await response.clone().text()
  return text.includes('data-codex-startup') && text.includes('id="app"')
}
function validAsset(url, response) {
  if (!response?.ok) return false
  const type = response.headers.get('content-type')?.split(';')[0].trim().toLowerCase()
  if (url.pathname.endsWith('.js'))
    return [
      'application/javascript',
      'text/javascript',
      'application/x-javascript',
      'text/ecmascript',
      'application/ecmascript',
    ].includes(type)
  if (url.pathname.endsWith('.css')) return type === 'text/css'
  return !!type && type !== 'text/html'
}
self.addEventListener('install', (event) =>
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE)
      const shell = await fetch(shellPath, { cache: 'no-store' })
      if (!(await isShell(shell))) throw new Error('Public application shell unavailable')
      await cache.put(shellPath, shell)
      await cache.addAll([shellPath + 'manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png'])
      await self.skipWaiting()
    })(),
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
  if (event.request.mode === 'navigate' && url.pathname === shellPath) {
    event.respondWith(
      (async () => {
        try {
          const response = await fetch(event.request)
          if (await isShell(response)) {
            const copy = response.clone()
            event.waitUntil(
              caches
                .open(CACHE)
                .then((cache) => cache.put(shellPath, copy))
                .catch(() => {}),
            )
            return response
          }
          if (!response.ok && response.status < 500) return response
          return (
            (await (await caches.open(CACHE)).match(shellPath)) ??
            new Response('工作台入口暂时不可用，请刷新重试。', {
              status: 503,
              headers: { 'Content-Type': 'text/plain; charset=utf-8' },
            })
          )
        } catch {
          return (
            (await (await caches.open(CACHE)).match(shellPath)) ??
            new Response('Codex RC is offline', { status: 503 })
          )
        }
      })(),
    )
    return
  }
  if (!url.pathname.startsWith('/assets/') && !url.pathname.startsWith('/icons/')) return
  if (url.pathname === '/assets/boot.js') return
  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      const cached = await cache.match(event.request)
      if (validAsset(url, cached)) return cached
      if (cached) await cache.delete(event.request)
      const response = await fetch(event.request)
      if (validAsset(url, response)) {
        event.waitUntil(cache.put(event.request, response.clone()).catch(() => {}))
      } else if (response.ok) {
        return new Response('Static resource unavailable', {
          status: 502,
          headers: { 'Cache-Control': 'no-store' },
        })
      }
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
  const target = typeof data.targetId === 'string' && data.targetId.length <= 128 ? data.targetId : null
  event.waitUntil(
    self.registration.showNotification('Codex RC', {
      body: messages[kind],
      icon: '/icons/icon-192.png',
      tag: (centralScope ? 'codex-rc-central-' : 'codex-rc-') + kind + (target ? '-' + target : ''),
      data: { threadId: id, targetId: target },
    }),
  )
})
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const id = event.notification.data?.threadId
  const target = event.notification.data?.targetId
  event.waitUntil(
    (async () => {
      const clients = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      const client = clients.find((item) => {
        const url = new URL(item.url)
        return url.pathname === shellPath && !url.searchParams.has('account-slot')
      })
      if (client) {
        client.postMessage({ type: 'open-thread', threadId: id, targetId: target })
        await client.focus()
      } else
        await self.clients.openWindow(
          (centralScope || target ? shellPath : '/?mode=local') +
            (target
              ? '#target=' + encodeURIComponent(target) + (id ? '&thread=' + encodeURIComponent(id) : '')
              : id
                ? '#thread=' + encodeURIComponent(id)
                : ''),
        )
    })(),
  )
})
