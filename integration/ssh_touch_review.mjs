// Only used in the disposable forms fixture. No target names, URLs, secrets or bodies leave this process.
import { appendFileSync } from 'node:fs'

export function observeClose(page, detail, activate, button, hidden, list, first, mode) {
  const touch = page.viewportSize().width === 390
  const pending = new Map()
  const calls = []
  const start = performance.now()
  const ms = () => Math.floor(performance.now() - start)
  const requests = (req) => {
    const target = first()
    const method = req.method()
    const tag =
      req.url() === list && method === 'GET'
        ? 'targets'
        : req.url() === target.status && method === 'GET'
          ? 'status'
          : req.url() === target.credentials && method === 'GET'
            ? 'credentials'
            : req.url() === target.root + '/connect' && method === 'POST'
              ? 'connect'
              : method !== 'GET'
                ? 'otherWrite'
                : null
    if (!tag) return
    const item = { tag, sent: ms() }
    calls.push(item)
    pending.set(req, item)
  }
  const finish = (req, status) => {
    if (!pending.has(req)) return
    Object.assign(pending.get(req), { received: ms(), status })
    pending.delete(req)
  }
  const response = (res) => finish(res.request(), res.status())
  const failed = (req) => finish(req, 0)
  if (touch) {
    page.on('request', requests)
    page.on('response', response)
    page.on('requestfailed', failed)
  }
  let firstClose = true
  return async function close() {
    if (!touch || !firstClose) {
      await activate(button(detail, '关闭连接详情'))
      await hidden(detail)
      return
    }
    firstClose = false
    const chosen = button(detail, mode === 'missing' ? '关闭连接详情（不匹配）' : '关闭连接详情')
    const actions = await page.evaluateHandle((swallow) => {
      const events = { pointer: 0, clicked: 0, blocked: 0 }
      const signal = new AbortController()
      for (const [name, key] of [
        ['pointerdown', 'pointer'],
        ['click', 'clicked'],
      ]) {
        document.addEventListener(
          name,
          (e) => {
            if (!e.target.closest('button[aria-label="关闭连接详情"]')) return
            events[key]++
            if (swallow && key === 'clicked') {
              e.preventDefault()
              e.stopImmediatePropagation()
              events.blocked++
            }
          },
          { capture: true, signal: signal.signal },
        )
      }
      return { signal, events }
    }, mode === 'swallow')
    const snapshot = async () => {
      const role = await detail.count()
      const matched = await chosen.count()
      const real = await button(detail, '关闭连接详情').count()
      return {
        role,
        matched,
        real,
        ...(await page.evaluate(() => {
          const buttons = document.querySelectorAll('button[aria-label="关闭连接详情"]')
          const b = buttons[0]
          const rect = b?.getBoundingClientRect()
          const x = rect?.x + rect?.width / 2,
            y = rect?.y + rect?.height / 2
          return {
            present: buttons.length,
            disabled: !!b?.disabled,
            inert: !!b?.closest('[inert]'),
            inside: x > 0 && x < innerWidth && y > 0 && y < innerHeight,
            hit: !!b?.contains(document.elementFromPoint(x, y)),
          }
        })),
      }
    }
    const trace = { mode, calls, before: await snapshot(), step: 'activate', begin: ms() }
    try {
      await activate(chosen)
      trace.activated = ms()
      trace.step = 'detach'
      await hidden(detail)
      trace.step = 'done'
    } finally {
      trace.end = ms()
      trace.after = await snapshot()
      trace.actions = await actions.evaluate(({ signal, events }) => {
        signal.abort()
        return events
      })
      await actions.dispose()
      page.off('request', requests)
      page.off('response', response)
      page.off('requestfailed', failed)
      trace.until = ms()
      appendFileSync('/r/close.jsonl', JSON.stringify(trace) + '\n', { flag: 'wx', mode: 0o600 })
    }
  }
}
