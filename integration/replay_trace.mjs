// Private test helper. Never persist URLs, headers, frame bodies or console messages.
import { writeFileSync } from 'node:fs'
import { performance } from 'node:perf_hooks'
import { routes } from './replay_routes.mjs'

let serial = 0
let device = 0
const start = performance.now()
const events = []
process.once('exit', () => {
  if (process.env.RC_TRACE_PATH) {
    writeFileSync(process.env.RC_TRACE_PATH, JSON.stringify(events), { flag: 'wx', mode: 0o600 })
  }
})

export function watch(page, origin) {
  const id = ++device
  const requests = new WeakMap()
  const log = (kind, ...values) => events.push([Math.floor(performance.now() - start), id, kind, ...values])
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.origin !== origin || !url.pathname.startsWith('/api/v2/')) return
    const parts = url.pathname.split('/')
    const hits = routes.filter(([_, method, pattern]) =>
      method === request.method() && pattern.length === parts.length &&
      pattern.every((part, i) => part === parts[i] || (part === null && parts[i])),
    )
    const sequence = ++serial
    requests.set(request, sequence)
    log('request', sequence, hits.length === 1 ? hits[0][0] : 'unclassified')
  })
  page.on('response', (response) => {
    const sequence = requests.get(response.request())
    if (sequence) log('response', sequence, response.status())
  })
  page.on('requestfailed', (request) => {
    const sequence = requests.get(request)
    if (sequence) log('failed', sequence)
  })
  page.on('websocket', (socket) => {
    const channel = ++serial
    log('socket', channel)
    for (const event of ['framesent', 'framereceived', 'socketerror', 'close']) {
      socket.on(event, () => log(event, channel))
    }
  })
  page.on('console', (message) => {
    if (message.type() === 'error') log('console')
  })
  page.on('pageerror', () => log('pageerror'))
  page.on('crash', () => log('crash'))
}
