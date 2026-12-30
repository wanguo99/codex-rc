import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'

const header = 'x-fe13-held'
const roster = '/api/v2/targets'
const isRoster = (request) => new URL(request.url()).pathname === roster

// Register before the action, including for synchronous fixture notifications.
// On a failed directory assertion do not leave a second, unhandled timeout.
export async function duringEvent(emitter, name, timeout, action) {
  const stop = new AbortController()
  const signal = AbortSignal.any([stop.signal, AbortSignal.timeout(timeout)])
  try {
    const [args] = await Promise.all([once(emitter, name, { signal }), Promise.resolve().then(action)])
    return args
  } finally {
    stop.abort()
  }
}

export async function publishRoster({ page, publish }, trace) {
  // Match by request identity. A wrong first response must fail, even if a
  // later poll happens to contain the desired permission.
  let first
  const mark = (request) => {
    if (!first && isRoster(request)) first = request
  }
  page.on('request', mark)
  try {
    const [response] = await Promise.all([
      page.waitForResponse((item) => item.request() === first),
      Promise.resolve().then(publish),
    ])
    trace?.select(first)
    assert.equal(first.method(), 'GET')
    assert.equal(response.status(), 200)
    const target = (await response.json()).items.find((row) => row.id === 'east')
    assert.ok(target)
    return target
  } finally {
    page.off('request', mark)
  }
}

// Only emit synthetic permission flags and order, never headers or response bodies.
export function captureRoster(t, page) {
  const order = new WeakMap()
  const replies = []
  const pending = []
  let index = 0
  function mark(request) {
    if (isRoster(request)) order.set(request, ++index)
  }
  function record(response) {
    const request = response.request()
    if (!isRoster(request)) return
    const info = { request: order.get(request) ?? 0, status: response.status() }
    if (request.headers()[header]) info.held = true
    replies.push(info)
    pending.push(
      response.json().then(
        (value) => {
          const east = Array.isArray(value?.items) && value.items.find((row) => row?.id === 'east')
          if (east) Object.assign(info, { manage: east.manageable, restricted: east.terminalRestricted })
        },
        () => {
          info.unreadable = true
        },
      ),
    )
  }
  page.on('request', mark)
  page.on('response', record)
  t.after(async () => {
    page.off('request', mark)
    page.off('response', record)
    await Promise.all(pending)
    t.diagnostic('H045 ' + JSON.stringify(replies))
  })
  return {
    select(request) {
      const row = replies.find((entry) => entry.request === order.get(request))
      assert.ok(row && !row.held)
      row.selected = true
    },
    check(timing) {
      const prior = replies.findIndex((entry) => entry.held)
      const current = replies.findIndex((entry) => entry.selected)
      assert.ok(prior >= 0)
      if (timing === 'missing') return assert.equal(current, -1)
      assert.ok(current >= 0 && replies[prior].request < replies[current].request)
      assert.equal(prior < current, timing === 'before')
    },
  }
}

// Dispatch an older read before E04, using the same URL, status and config revision.
// Release its already captured data on either side of the new H045.
export async function holdOldRoster({ page, targets }, order) {
  const previous = structuredClone(targets)
  const ready = new EventEmitter()
  let held
  async function release() {
    assert.ok(held)
    const route = held
    held = null
    await route.fulfill({ json: { items: previous } })
    const delivered = await page.evaluate(() => window.heldRoster)
    const east = delivered.items.find((row) => row.id === 'east')
    assert.equal(east.manageable, true)
    assert.equal(east.configRevision, 1)
  }
  await page.route('**/api/v2/targets', async (route) => {
    if (route.request().headers()[header]) {
      ready.emit('prior', route)
      return
    }
    if (held && order !== 'after') await release()
    if (order === 'missing') return route.abort()
    return route.fallback()
  })
  const [prior] = await duringEvent(ready, 'prior', 6000, () =>
    page.evaluate((header) => {
      window.heldRoster = fetch('/api/v2/targets', {
        headers: { [header]: '1', 'x-rc-device': 'fixture-device' },
      }).then((r) => r.json())
    }, header),
  )
  held = prior
  return async () => {
    if (order === 'after') await release()
    assert.equal(held, null)
  }
}
