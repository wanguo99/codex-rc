import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import test from 'node:test'
import { idleHeapSampler } from './idle-heap.mjs'

const request = (path = '/api/v2/targets') => ({ method: () => 'GET', url: () => 'http://127.0.0.1' + path })
function fixture() {
  const page = new EventEmitter()
  let reads = 0
  const cdp = {
    async send(method) {
      if (method === 'HeapProfiler.collectGarbage') reads++
      if (method === 'Runtime.getHeapUsage') return { usedSize: 7000000 + reads }
      if (method === 'Memory.getDOMCounters') return { jsEventListeners: 400 + reads }
    },
  }
  page.evaluate = async () => {}
  return { page, cdp }
}

test('A running or just-finished read needs three new, idle frames', async () => {
  const { page, cdp } = fixture()
  const sample = idleHeapSampler(page, '/api/v2')
  const [a, b] = [request(), request()]
  page.emit('request', a)
  page.emit('request', b)
  let batches = 0
  page.evaluate = async () => {
    batches++
    if (batches === 1) page.emit('requestfinished', a)
    if (batches === 3) page.emit('requestfailed', b)
  }
  const { bytes } = await sample(cdp)
  assert.equal(batches, 4)
  assert.equal(bytes, 7000001)
})

test('A read wholly inside GC invalidates the sample even after it finishes', async () => {
  const { page, cdp } = fixture()
  const sample = idleHeapSampler(page, '/api/v2')
  const send = cdp.send
  let injected = false
  cdp.send = async (method) => {
    if (!injected && method === 'Memory.getDOMCounters') {
      const req = request()
      page.emit('request', req)
      page.emit('requestfinished', req)
      injected = true
    }
    return send(method)
  }
  assert.deepEqual(await sample(cdp), { bytes: 7000002, counters: { jsEventListeners: 402 } })
})

test('No retry based on a high value or a static request. CDP errors propagate', async () => {
  const { page, cdp } = fixture()
  const sample = idleHeapSampler(page, '/api/v2')
  page.emit('request', request('/assets/script.js'))
  assert.deepEqual(await sample(cdp), { bytes: 7000001, counters: { jsEventListeners: 401 } })
  cdp.send = async () => {
    throw Error('CDP failed')
  }
  await assert.rejects(sample(cdp), /CDP failed/)
})

test('Hung reads, frames and CDP calls fail within the sampling deadline', async () => {
  for (const kind of ['read', 'frame', 'cdp']) {
    const { page, cdp } = fixture()
    const sample = idleHeapSampler(page, '/api/v2', 30)
    const hung = () => new Promise(() => {})
    if (kind === 'read') {
      page.emit('request', request())
      page.evaluate = () => new Promise((resolve) => setTimeout(resolve, 5))
    }
    if (kind === 'frame') page.evaluate = hung
    if (kind === 'cdp') cdp.send = hung
    await assert.rejects(sample(cdp), /No idle API read window/)
  }
})
