import assert from 'node:assert/strict'
import test from 'node:test'
import { launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'
import { nextLabel } from './async_question_label.mjs'
import { heldResponse } from './held_response.mjs'
import { releasedParent } from './plan_parent_catalog.mjs'

test('INT-092/093 an early rejection survives navigation and is thrown at the original read', async () => {
  const failure = new Error('synthetic response timeout')
  const read = heldResponse(Promise.reject(failure))
  await new Promise((resolve) => setImmediate(resolve))
  await assert.rejects(read(), (error) => error === failure)
  const response = { status: 409 }
  assert.equal(await heldResponse(Promise.resolve(response))(), response)
})

test('INT-092/093 closing a page after a failed action cannot mask the first error', async () => {
  const actionError = new Error('synthetic navigation failure')
  const response = Promise.withResolvers()
  const navigate = async () => {
    const read = heldResponse(response.promise)
    try {
      await Promise.reject(actionError)
      return await read()
    } finally {
      response.reject(new Error('synthetic page closed'))
    }
  }
  await assert.rejects(navigate(), (error) => error === actionError)
  await new Promise((resolve) => setImmediate(resolve))
})

test('W18-471 waits for the visible front question, excluding previews and stale text', async () => {
  const browser = await launchFixtureBrowser()
  try {
    const page = await browser.newPage()
    await page.setContent('<main>Async prompt 8?</main><aside>Async prompt 9?</aside>')
    const label = page.locator('main')
    const expected = 'Async prompt 9?'
    assert.equal(await label.innerText(), 'Async prompt 8?')
    const visible = nextLabel(label, expected)
    await page.evaluate((text) => {
      requestAnimationFrame(() =>
        requestAnimationFrame(() => (document.querySelector('main').textContent = text)),
      )
    }, expected)
    assert.equal(await visible, expected)
    // Only the negative controls use a short deadline. A preview remains visible.
    page.setDefaultTimeout(350)
    await label.evaluate((node) => (node.hidden = true))
    assert.equal(await nextLabel(label, expected), null)
    await page.setContent('<main>Async prompt 9? (old)</main><aside>Async prompt 9?</aside>')
    assert.equal(await nextLabel(label, expected), null)
    await page.setContent('<main>Async prompt 9?</main><main>Async prompt 9?</main>')
    await assert.rejects(nextLabel(label, expected), /strict mode violation/)
  } finally {
    await browser.close()
  }
})

const scope = {
  base: 'https://fixture.invalid/target',
  raw: 'parent',
  target: 'alpha',
  epoch: 'one',
  deviceId: 'device',
}
const row = { id: scope.raw, attached: false }
const data = { targetId: scope.target, epoch: scope.epoch, threads: [row] }

function catalog(overrides = {}) {
  const calls = []
  let handler
  const page = {
    async route(pattern, run, options) {
      assert.equal(pattern, scope.base + '/threads?*')
      assert.equal(options, undefined)
      handler = run
    },
  }
  const response = { ok: () => true, headers: () => ({}), json: async () => data }
  const route = {
    request: () => ({ method: () => 'GET', headers: () => ({ 'x-rc-device': scope.deviceId }) }),
    fetch(options) {
      calls.push('fetch')
      assert.deepEqual(options, { maxRedirects: 0 })
      return response
    },
    abort: async () => calls.push('abort'),
    fallback: async () => calls.push('fallback'),
    fulfill: async () => calls.push('fulfill'),
    ...overrides,
  }
  const result = releasedParent(page, scope, async () => calls.push('release'))
  return { calls, result, read: () => handler(route) }
}

test('parent release intercepts once and awaits delivery while a second read falls back', async () => {
  const started = Promise.withResolvers()
  const gate = Promise.withResolvers()
  const probe = catalog({
    async fulfill({ response }) {
      assert.deepEqual(await response.json(), data)
      started.resolve()
      await gate.promise
    },
  })
  let delivered = false
  probe.result.then(() => (delivered = true))
  const first = probe.read()
  try {
    await Promise.race([started.promise, first])
    await probe.read()
    assert.deepEqual(probe.calls, ['release', 'fetch', 'fallback'])
    assert.equal(delivered, false)
  } finally {
    gate.resolve()
  }
  await first
  assert.deepEqual(await probe.result, { row })
})

test('parent transport failures are reported without accepting a row or logging raw errors', async () => {
  const fail = async () => {
    throw new Error('synthetic detail')
  }
  const cases = {
    request: { request: () => ({ method: () => 'POST' }) },
    fetch: { fetch: fail },
    scope: {
      fetch: () => ({ ok: () => true, headers: () => ({}), json: () => ({ ...data, epoch: 'old' }) }),
    },
    row: {
      fetch: () => ({ ok: () => true, headers: () => ({}), json: () => ({ ...data, threads: [] }) }),
    },
    fulfill: { fulfill: fail },
  }
  await Promise.all(
    Object.entries(cases).map(async ([failure, options]) => {
      const probe = catalog(options)
      await probe.read()
      assert.deepEqual(await probe.result, { failure })
      assert.equal(probe.calls.at(-1), 'abort')
    }),
  )
})
