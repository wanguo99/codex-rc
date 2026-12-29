// The catalog poll holds transient AbortSignal listeners. Start tracking before
// navigation. A GET during the three frames, GC or counters invalidates this
// sample, regardless of the measured values. Never pause or skip the poll.
export function idleHeapSampler(page, api, timeoutMs = 6000) {
  const pending = new Set()
  let generation = 0
  page.on('request', (request) => {
    if (request.method() !== 'GET' || !new URL(request.url()).pathname.startsWith(api + '/')) return
    pending.add(request)
    generation++
  })
  for (const event of ['requestfinished', 'requestfailed'])
    page.on(event, (request) => {
      if (pending.delete(request)) generation++
    })
  return async (cdp) => {
    let timeout
    const deadline = new Promise((_, reject) => {
      timeout = setTimeout(() => reject(new Error('No idle API read window for heap sampling')), timeoutMs)
    })
    const bounded = (operation) => Promise.race([operation, deadline])
    try {
      for (;;) {
        const start = generation
        await bounded(
          page.evaluate(async () => {
            for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame)
          }),
        )
        if (pending.size || generation !== start) continue
        if (!cdp) return {}
        await bounded(cdp.send('HeapProfiler.collectGarbage'))
        const { usedSize: bytes } = await bounded(cdp.send('Runtime.getHeapUsage'))
        const counters = await bounded(cdp.send('Memory.getDOMCounters'))
        if (!pending.size && generation === start) return { bytes, counters }
      }
    } finally {
      clearTimeout(timeout)
    }
  }
}
