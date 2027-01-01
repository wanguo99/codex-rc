// Keep the first real targets.changed available to the page. Delay the rest only until
// the third gesture or the original assertion's failure. No fabricated wire payloads.
import { writeFileSync } from 'node:fs'
import { watch as observe } from './rank_read_origin.mjs'

export async function watch(page, original, args, control) {
  await page.addInitScript(() => {
    const queue = []
    const arrivals = []
    let resumed = false
    let released = 0
    let keys = 0
    let boundary = null
    const resume = () => {
      if (resumed) return
      resumed = true
      boundary = keys
      for (const [socket, event] of queue) {
        socket.dispatchEvent(event)
        released++
      }
      queue.length = 0
    }
    window.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' && e.isTrusted && ++keys === 3) resume()
    }, true)
    window.WebSocket = new Proxy(WebSocket, {
      construct(target, args) {
        const socket = new target(...args)
        socket.addEventListener('message', (event) => {
          if (resumed || JSON.parse(event.data)?.type !== 'targets.changed') return
          arrivals.push(keys)
          if (arrivals.length > 1) {
            event.stopImmediatePropagation()
            queue.push([socket, event])
          }
        }, true)
        return socket
      },
    })
    window.__resumeMarkers = () => {
      resume()
      return { arrivals, released, boundary, keys }
    }
  })
  try {
    await observe(page, original, args, control)
  } finally {
    const value = await page.evaluate(() => window.__resumeMarkers())
    writeFileSync(process.env.RC_TRACE_PATH + '.marker', JSON.stringify(value), { flag: 'wx', mode: 0o600 })
  }
}
