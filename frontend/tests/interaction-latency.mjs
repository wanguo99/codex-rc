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
  for (const outcome of [
    'confirmed',
    'awaiting_confirmation',
    'rejected',
    'unknown',
    'lost',
    'changed',
    'degraded',
  ]) {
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
    const preflight = Promise.withResolvers()
    const delay = 120
    await page.route('**/api/v2/**', async (route) => {
      const path = new URL(route.request().url()).pathname
      requests.push({ path, at: Math.round(performance.now() - stageStart) })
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
        if (submitting) await preflight.promise
        if (outcome === 'degraded' && submitting && !degraded) {
          degraded = true
          await page.evaluate(() => window.fixture.degrade())
        }
        json = {
          ...scope,
          attached: true,
          needsAttention: true,
          pendingUncertain: false,
          pending: [
            {
              ...pending,
              contextVersion: (changed ? 'b' : 'a').repeat(64),
              command: changed ? 'changed context' : pending.command,
            },
          ],
        }
      } else if (path.endsWith('/responses')) {
        assert.ok(!['changed', 'degraded'].includes(outcome), 'Changed or degraded context must not be sent')
        assert.equal(operation, null, 'Never send duplicate response')
        const body = route.request().postDataJSON()
        assert.equal(body.choice, 'accept')
        assert.equal(body.contextVersion, 'a'.repeat(64))
        operation = {
          ...scope,
          operationId: body.operationId,
          action: 'interaction',
          state: outcome === 'lost' ? 'unknown' : outcome,
          reviewed: false,
        }
        if (outcome === 'lost') {
          await route.fulfill({ status: 503, json: { detail: 'Fixture response lost' } })
          return
        }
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
    assert.ok(frames.length && frames.every(([title, context]) => title === 'fixture · east' && context))
    const start = (suffix) => requests.find((item) => item.path.endsWith(suffix))?.at
    assert.ok(start('/operations') < start('/control'))
    assert.ok(start('/targets') < start('/control'))
    assert.equal(start('/auth/session'), undefined, 'Ordinary approval reads must not poll identity')
    if (outcome === 'changed') changed = true
    submitting = true
    requests.length = 0
    stageStart = performance.now()
    const response = ['changed', 'degraded'].includes(outcome)
      ? null
      : page.waitForResponse((reply) => reply.url().endsWith('/responses'))
    try {
      await accept.click()
      await accept.waitFor({ state: 'detached', timeout: 3000 })
      assert.equal(operation, null, 'The card closes before its background operation can execute')
    } finally {
      preflight.resolve()
    }
    await response
    if (outcome === 'confirmed') {
      assert.ok(operation)
      assert.equal(await page.evaluate(() => window.fixture.blockedWrite(true)), 'WEB_SCOPE_NOT_READY')
      assert.ok(!requests.some((item) => item.path.endsWith('/prompts')))
      const dom = await page.evaluate(() => {
        return {
          firstRenderMs: Math.round(window.popupFirstAt - window.popupStartedAt),
          clickToCloseMs: Math.round(window.popupClosedAt - window.popupClickAt),
        }
      })
      assert.ok(dom.clickToCloseMs >= 0 && dom.clickToCloseMs < 500)
      console.log(
        JSON.stringify({
          engine,
          outcome,
          openMs,
          submitMs: Math.round(performance.now() - stageStart),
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
      await page.waitForTimeout(250)
      assert.equal(await accept.count(), 0, 'An accepted reply stays dismissed while awaiting confirmation')
      await page.evaluate(() => window.fixture.finish())
    } else if (outcome === 'rejected') {
      await page.getByText('交互请求未执行。', { exact: true }).waitFor()
    } else if (outcome === 'unknown' || outcome === 'lost') {
      await page.getByText('操作结果待核对，请勿重复提交。', { exact: true }).waitFor()
      assert.ok(await accept.isDisabled())
      assert.ok(await accept.isVisible())
      await page.waitForTimeout(1800)
      assert.ok(await accept.isDisabled(), 'A later stale detail response cannot re-enable unknown operation')
      assert.equal(requests.filter((item) => item.path.endsWith('/responses')).length, 1)
    } else {
      await page
        .getByText(
          outcome === 'changed'
            ? '本次操作未发送，请按最新内容操作。'
            : '请求已处理或内容已变化，请重新核对。',
          { exact: true },
        )
        .waitFor()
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
    'PASS immediate dismissal, background preflight, rejected and unknown recovery, context mismatch and degradation: ' +
      engine,
  )
} finally {
  await browser.close()
  await server.close()
}
