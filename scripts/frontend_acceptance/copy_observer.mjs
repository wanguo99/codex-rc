// Browser-only probe. Keep clipboard values and endpoint names inside the disposable page.
export function observe({ base, thread, windows = false }) {
  const native = window.fetch
  const any = AbortSignal.any
  const add = AbortSignal.prototype.addEventListener
  // Each H079 and H070 has its own attempt timer and controller. Follow the
  // shared caller through AbortSignal.any so polling cannot consume the fault.
  const callers = new WeakMap()
  let lastOwner, current
  AbortSignal.any = function (signals) {
    const result = any.call(AbortSignal, signals)
    if (Array.isArray(signals) && signals.length) callers.set(result, callers.get(signals[0]) ?? signals[0])
    return result
  }
  AbortSignal.prototype.addEventListener = function (kind, callback, options) {
    if (kind === 'abort' && options?.once) lastOwner = callers.get(this)
    return add.call(this, kind, callback, options)
  }
  const status = base + '/status',
    pending = base + '/pending'
  window.startCopy = (fault) => {
    current = { fault, events: [], copies: 0, correct: false }
  }
  window.copyObservation = () => ({
    events: current.events,
    copies: current.copies,
    correct: current.correct,
    consistent: current.consistent,
    waited: current.waited,
    expected: current.expected,
  })
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: {
      async writeText(text) {
        current.events.push('copy')
        current.copies++
        current.correct =
          !!current.path &&
          text === 'codex resume --remote unix://' + (windows ? '' : current.path) + ' ' + thread
      },
    },
  })
  window.fetch = async function (path, options) {
    const record = current
    const url = new URL(path, location.href).href
    const owner = lastOwner
    if (!record || options?.method !== 'GET') return native.call(window, path, options)
    const probe = url === status
    const same = url === pending && !!record.owner && record.owner === owner
    const session = url === location.origin + '/api/v2/auth/session'
    if (probe) {
      if (record.owner) record.events.push('duplicate')
      record.owner = owner
    }
    const reply = await native.call(window, path, options)
    if (probe) {
      const result = await reply.clone().json()
      if (
        reply.ok &&
        result.targetId === result.binding?.targetId &&
        base.endsWith('/' + encodeURIComponent(result.targetId)) &&
        result.state === 'online' &&
        (windows
          ? result.binding.socketPath === 'windows-default'
          : result.binding.socketPath?.startsWith('/'))
      ) {
        record.path = result.binding.socketPath
        record.target = result.targetId
        record.epoch = result.connectionEpoch
        record.events.push('status')
      }
    } else if (same) {
      const result = await reply.clone().json()
      record.consistent =
        reply.ok && result.targetId === record.target && result.epoch === record.epoch && !!record.epoch
      if (record.fault && !record.sent) {
        record.events.push('busy')
        const date = new Date(Date.now() + 2600).toUTCString()
        const seconds = record.fault === 'seconds'
        record.expected = seconds ? 1000 : Date.parse(date) - Date.now()
        record.sent = performance.now()
        return new Response('{}', {
          status: 429,
          headers: { 'Content-Type': 'application/json', 'Retry-After': seconds ? '1' : date },
        })
      }
      if (record.sent) record.waited = performance.now() - record.sent
      record.events.push('pending')
    } else if (session && reply.ok) record.events.push('identity')
    return reply
  }
}
