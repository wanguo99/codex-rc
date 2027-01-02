// Extra diagnostics for the isolated FE13 page only. Log fixed categories; no payloads or URLs.
import { appendFileSync } from 'node:fs'

export async function observeReload(page) {
  const ledger = process.env.RC_TRACE_PATH
  const block = ledger.includes('-held-revision-')
  const note = (label) => appendFileSync(ledger + '.steps', label + ' ' + Date.now() + '\n')
  const marks = new Set([
    'ack', 'revision', 'held', 'pending', 'synchronous', 'beforeHide', 'hidden', 'hide',
    'resolved', 'rejected', 'otherFrame', 'controlFailed', 'operationsFailed', 'targetsFailed',
  ])
  let acknowledged = false
  page.on('console', msg => {
    const key = msg.text().slice('int035:'.length)
    if (msg.text().startsWith('int035:') && marks.has(key)) {
      note(key)
      if (key === 'ack') acknowledged = true
    }
  })
  page.on('pageerror', error => {
    note(error.message.includes('/pending') && error.message.includes('due to access control checks') ?
         'pendingAccess' : 'otherError')
  })
  page.on('framenavigated', frame => {
    if (acknowledged && frame === page.mainFrame()) note('navigated')
  })
  page.on('request', request => {
    if (acknowledged && request.isNavigationRequest() && request.frame() === page.mainFrame()) note('reload')
    if (acknowledged && request.url().endsWith('/pending')) note('networkPending')
  })
  await page.addInitScript(block => {
    if (window !== top) return
    const mark = key => console.debug('int035:' + key)
    let sent = false, hidden = false, revision
    addEventListener('pagehide', () => {
      hidden = true
      if (sent) mark('hide')
    })
    const open = window.fetch
    window.fetch = function(path, options) {
      const pending = sent && typeof path === 'string' && path.endsWith('/pending')
      if (pending) {
        mark('pending')
        if (revision && revision.eventPhase !== Event.NONE) mark('synchronous')
        mark(!hidden && document.visibilityState === 'visible' ? 'beforeHide' : 'hidden')
      }
      const task = open.apply(this, arguments)
      if (pending) task.then(() => mark('resolved'), () => mark('rejected'))
      if (typeof path !== 'string') return task
      if (path.endsWith('/messages') && options?.method === 'POST') {
        task.then(r => {
          if (r.status === 200) { sent = true; mark('ack') }
        }, () => {})
      }
      if (sent && options?.method === 'GET') {
        const part = path.split('?')[0].split('/').pop()
        if (['control', 'operations', 'targets'].includes(part)) {
          task.catch(() => mark(part + 'Failed'))
        }
      }
      return task
    }
    const Socket = window.WebSocket
    window.WebSocket = class extends Socket {
      constructor(...args) {
        super(...args)
        if (!this.url.endsWith('/events')) return
        let previous
        this.addEventListener('message', e => {
          const frame = JSON.parse(e.data)
          if (frame.type !== 'targets.changed') {
            if (sent) mark('otherFrame')
            return
          }
          const changed = previous && Object.entries(frame.targets).some(([key, cur]) => {
            const old = previous[key]
            return old && old.epoch === cur.epoch && cur.revision > old.revision
          })
          previous = frame.targets
          if (!sent || !changed) return
          revision = e
          mark('revision')
          if (block) {
            // Only a negative control. Never block the fresh document or change server responses.
            e.stopImmediatePropagation()
            mark('held')
          }
        }, true)
      }
    }
  }, block)
}
