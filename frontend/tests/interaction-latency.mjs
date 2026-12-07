import assert from 'node:assert/strict'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'

const server = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  server: { host: '127.0.0.1', port: 0 },
  logLevel: 'error',
})
await server.listen()
const browser = await launchFixtureBrowser()
try {
  for (const outcome of ['confirmed', 'awaiting_confirmation', 'unknown', 'changed', 'degraded']) {
    const page = await browser.newPage({ viewport: { width: 390, height: 720 } })
    const pending = {
      key: 'request',
      method: 'item/commandExecution/requestApproval',
      title: '命令执行审批',
      reason: '',
      command: 'fixture command',
      submitted: false,
      options: ['accept', 'decline'],
    }
    const scope = { targetId: 'fixture', epoch: 'epoch', threadId: 'thread' }
    const session = {
      authenticated: true,
      user: { id: 'fixture-user', username: 'fixture' },
      workspace: { id: 'fixture-workspace' },
      deviceId: 'fixture-device',
    }
    const requests = []
    let operation = null
    let changed = false
    let submitting = false
    let degraded = false
    let stageStart = 0
    let postAt = 0
    const delay = 120
    await page.route('**/api/v2/**', async (route) => {
      const path = new URL(route.request().url()).pathname
      requests.push({ path, at: Math.round(performance.now() - stageStart) })
      // Post-confirmation detail reads are deliberately slow. The confirmed
      // card must disappear without waiting for this extra refresh.
      await new Promise((r) => setTimeout(r, operation && path.endsWith('/interactions') ? 1500 : delay))
      let json
      if (path.endsWith('/auth/session')) json = session
      else if (path.endsWith('/targets'))
        json = { items: [{ id: 'fixture', label: 'fixture', manageable: true, connectionState: 'online' }] }
      else if (path.endsWith('/control'))
        json = {
          ...scope,
          thread: {
            id: 'thread',
            title: 'fixture',
            cwd: '/fixture',
            flags: [],
            pendingCount: 1,
            pendingKeys: ['request'],
            needsAttention: true,
            canSend: false,
          },
        }
      else if (path.endsWith('/operations')) json = { items: operation ? [operation] : [] }
      else if (/\/operations\/[^/]+$/.test(path)) json = operation
      else if (path.endsWith('/interactions')) {
        if (outcome === 'degraded' && submitting && !degraded) {
          degraded = true
          await page.evaluate(() => window.fixture.degrade())
        }
        json = {
          ...scope,
          attached: true,
          needsAttention: true,
          pendingUncertain: false,
          pending: [{ ...pending, command: changed ? 'changed context' : pending.command }],
        }
      } else if (path.endsWith('/responses')) {
        assert.ok(!['changed', 'degraded'].includes(outcome), 'Changed or degraded context must not be sent')
        assert.equal(operation, null, 'Never send duplicate response')
        const body = route.request().postDataJSON()
        assert.equal(body.choice, 'accept')
        operation = {
          ...scope,
          operationId: body.operationId,
          action: 'interaction',
          state: outcome,
          reviewed: false,
        }
        postAt = performance.now()
        json = operation
      } else throw new Error('Unexpected fixture request: ' + path)
      await route.fulfill({ json })
    })
    await page.goto(server.resolvedUrls.local[0] + 'tests/fixtures/interaction-latency.html')
    await page.waitForFunction(() => !!window.fixture)
    await page.evaluate(() => {
      window.popupFrames = []
      window.popupStartedAt = performance.now()
      window.popupClosedAt = 0
      window.popupClickAt = 0
      window.popupFirstAt = 0
      document.addEventListener(
        'click',
        (event) => {
          if (event.target.closest('.interaction-banner-buttons .primary'))
            window.popupClickAt = performance.now()
        },
        true,
      )
      new MutationObserver(() => {
        const title = document.querySelector('.interaction-banner-title')
        if (title) {
          window.popupFirstAt ||= performance.now()
          window.popupFrames.push([
            title.textContent,
            !!document.querySelector('.interaction-banner-context'),
          ])
        } else if (window.popupClickAt && !window.popupClosedAt) window.popupClosedAt = performance.now()
      }).observe(document.body, { childList: true, subtree: true, characterData: true })
    })
    requests.length = 0
    stageStart = performance.now()
    await page.evaluate(() => window.fixture.start())
    const accept = page.getByRole('button', { name: '同意本次', exact: true })
    await accept.waitFor()
    assert.ok(await accept.isEnabled())
    const openMs = Math.round(performance.now() - stageStart)
    const frames = await page.evaluate(() => window.popupFrames)
    assert.ok(frames.length && frames.every(([title, context]) => title === '命令执行审批' && context))
    const start = (suffix) => requests.find((item) => item.path.endsWith(suffix))?.at
    assert.ok(start('/operations') < start('/control'))
    assert.ok(start('/targets') < start('/control'))
    assert.equal(start('/auth/session'), undefined, 'Ordinary approval reads must not poll identity')
    if (outcome === 'changed') changed = true
    submitting = true
    requests.length = 0
    stageStart = performance.now()
    await accept.click()
    await page.getByText('正在提交…', { exact: true }).waitFor()
    assert.ok(await accept.isDisabled())
    if (outcome === 'confirmed') {
      await accept.waitFor({ state: 'detached' })
      assert.ok(operation)
      assert.equal(await page.evaluate(() => window.fixture.blockedWrite(true)), 'WEB_SCOPE_NOT_READY')
      assert.ok(!requests.some((item) => item.path.endsWith('/prompts')))
      const closeAfterPostMs = Math.round(performance.now() - postAt)
      assert.ok(closeAfterPostMs < 1000, 'Confirmed closure must not wait for slow read')
      const dom = await page.evaluate(() => {
        const response = performance
          .getEntriesByType('resource')
          .find((entry) => entry.name.endsWith('/responses'))
        return {
          firstRenderMs: Math.round(window.popupFirstAt - window.popupStartedAt),
          clickToCloseMs: Math.round(window.popupClosedAt - window.popupClickAt),
          closeAfterResponseMs: response ? Math.round(window.popupClosedAt - response.responseEnd) : null,
        }
      })
      assert.ok(dom.clickToCloseMs > 0 && dom.closeAfterResponseMs !== null && dom.closeAfterResponseMs < 500)
      console.log(
        JSON.stringify({
          engine,
          outcome,
          openMs,
          submitMs: Math.round(performance.now() - stageStart),
          closeAfterPostMs,
          ...dom,
        }),
      )
      await page.waitForTimeout(200)
      assert.equal(
        requests.filter((item) => item.path.endsWith('/interactions')).length,
        1,
        'Last confirmed request does not need another full detail read',
      )
    } else if (outcome === 'awaiting_confirmation') {
      await page.getByText('已提交，等待确认', { exact: true }).first().waitFor()
      assert.ok(await accept.isDisabled())
      await page.evaluate(() => window.fixture.finish())
      await accept.waitFor({ state: 'detached' })
    } else if (outcome === 'unknown') {
      await page.getByText('操作结果待核对，请勿重复提交。', { exact: true }).waitFor()
      assert.ok(await accept.isDisabled())
      assert.ok(await accept.isVisible())
      await page.waitForTimeout(1800)
      assert.ok(await accept.isDisabled(), 'A later stale detail response cannot re-enable unknown operation')
      assert.equal(requests.filter((item) => item.path.endsWith('/responses')).length, 1)
    } else {
      await page.getByText('请求已处理或内容已变化，请重新核对。', { exact: true }).waitFor()
      assert.equal(operation, null)
      if (outcome === 'degraded') {
        assert.equal(degraded, true)
        assert.equal(await page.evaluate(() => window.fixture.blockedWrite()), 'WEB_SCOPE_NOT_READY')
        assert.ok(!requests.some((item) => item.path.endsWith('/prompts')))
      }
    }
    assert.ok(!requests.some((item) => item.path.endsWith('/auth/session')))
    await page.close()
  }
  console.log(
    'PASS atomic approval presentation, parallel preflight, confirmed closure, pending and unknown safety, context mismatch and degradation: ' +
      engine,
  )
} finally {
  await browser.close()
  await server.close()
}
