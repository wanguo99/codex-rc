// Record issuance in the same event loop as the two-stage filter, including the interval before its choice.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

function observe() {
  const held = Promise.withResolvers()
  const calls = []
  const state = (window.archiveProbe = {
    calls,
    completed: [],
    phase: 'ordinary',
    delivered: false,
    stale: false,
  })
  const value = () => document.querySelector('select[aria-label="筛选值"]')?.value
  addEventListener(
    'change',
    (event) => {
      if (event.target.getAttribute?.('aria-label') !== '筛选值' || value() !== 'archived') return
      state.phase = 'archive'
      let clear = false
      new MutationObserver(() => {
        const count = document.querySelectorAll('.thread-row').length
        if (!count) clear = true
        else if (clear) state.stale = true
      }).observe(document.body, { subtree: true, childList: true })
      held.resolve()
    },
    true,
  )
  addEventListener(
    'click',
    (event) => {
      const button = event.target.closest?.('button')
      if (!button || value() !== 'archived') return
      const label = button.getAttribute('aria-label') || button.innerText.trim()
      if (label === '刷新历史') state.phase = 'manual'
      if (label === '扫描活动会话') state.phase = 'scan'
    },
    true,
  )
  addEventListener(
    'keydown',
    (event) => {
      if (
        event.key === 'Enter' &&
        event.target.getAttribute?.('aria-label') === '搜索会话' &&
        value() === 'archived'
      )
        state.phase = 'search'
    },
    true,
  )
  const send = window.fetch.bind(window)
  window.fetch = async (input, options) => {
    const url = new URL(input.url ?? input, location.origin)
    const path = /^\/api\/v2\/targets\/(east|west)\/(active-threads|threads|scan)$/.exec(url.pathname)
    if (!path) return send(input, options)
    const [_, target, endpoint] = path
    const { phase } = state
    const method = options?.method ?? input.method ?? 'GET'
    const request = [phase, value(), target, method, endpoint, Object.fromEntries(url.searchParams)]
    calls.push(request)
    const response = await send(input, options)
    if (response.ok) state.completed.push(phase)
    if (phase === 'ordinary' && target === 'east' && endpoint === 'threads') {
      // Hold an already returned first page. The west button and east active rows can render independently.
      const body = await response.arrayBuffer()
      state.held = true
      await held.promise
      state.delivered = value()
      return new Response(body, { headers: response.headers, status: response.status })
    }
    return response
  }
}

const targets = ['east', 'west']
const expected = (phase, terms = ['']) =>
  targets.flatMap((target) =>
    terms.map((search) => [
      phase,
      'archived',
      target,
      'GET',
      'threads',
      { archived: 'true', limit: '30', search },
    ]),
  )
const order = (calls) =>
  calls.sort((a, b) => a[2].localeCompare(b[2]) || a[5].search.localeCompare(b[5].search))

test('archive, both refresh controls and title search reject prior ordinary results on both targets', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, statusFilter, scanWrites } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    await page.addInitScript(observe)
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: /加载更多会话/ }).waitFor()
    await page.waitForFunction(() => window.archiveProbe.held)
    const rows = page.locator('.thread-row')
    const empty = page.getByText('没有匹配的会话', { exact: true })
    assert.equal(await rows.count(), 3)
    const button = (name) => page.getByRole('button', { name, exact: true })
    async function read(name, count) {
      await page.waitForFunction(
        ({ name, count }) => window.archiveProbe.completed.filter((x) => x === name).length >= count,
        { name, count },
      )
      await empty.waitFor()
      await page.waitForFunction(
        () => document.querySelector('button[aria-label="刷新历史"]')?.disabled === false,
      )
      const result = await page.evaluate(() => window.archiveProbe)
      assert.equal(await statusFilter.inputValue(), 'archived')
      assert.equal(await rows.count(), 0)
      assert.equal(await empty.isVisible(), true)
      assert.equal(result.stale, false)
      return result
    }
    await statusFilter.selectOption('archived')
    const archived = await read('archive', 2)
    assert.equal(archived.delivered, 'archived')
    assert.deepEqual(
      archived.calls
        .filter((x) => x[0] === 'ordinary' && x[4] === 'threads')
        .map((x) => [x[2], x[5]])
        .sort(),
      targets.map((target) => [target, { search: '', archived: 'false', limit: '30' }]),
    )
    assert.deepEqual(order(archived.calls.filter((x) => x[0] === 'archive')), expected('archive'))
    await button('刷新历史').click()
    const manual = await read('manual', 2)
    assert.deepEqual(order(manual.calls.filter((x) => x[0] === 'manual')), expected('manual'))
    await button('扫描活动会话').click()
    const scan = await read('scan', 2)
    assert.deepEqual(order(scan.calls.filter((x) => x[0] === 'scan')), expected('scan'))
    await button('搜索会话').click()
    const query = page.getByLabel('搜索会话', { exact: true })
    await query.fill('needle')
    await query.press('Enter')
    const search = await read('search', 4)
    assert.deepEqual(order(search.calls.filter((x) => x[0] === 'search')), expected('search', ['', 'needle']))
    assert.deepEqual(
      search.calls.filter((x) => x[0] !== 'ordinary').map((x) => x[0]),
      ['archive', 'archive', 'manual', 'manual', 'scan', 'scan', 'search', 'search', 'search', 'search'],
    )
    assert.equal(search.completed.length, search.calls.length)
    assert.deepEqual(scanWrites, [])
  }))
