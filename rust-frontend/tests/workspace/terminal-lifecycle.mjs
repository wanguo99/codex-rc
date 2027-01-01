import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const instance = 'c'.repeat(32)
function withPane(mobile, run) {
  return withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const controls = []
      let bytes = 0
      const end = Promise.withResolvers()
      const closed = Promise.withResolvers()
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => {
          if (typeof raw !== 'string') {
            bytes += raw.length
            return
          }
          const frame = JSON.parse(raw)
          if (frame.type !== 'resize') controls.push([frame.type, frame.instance])
          if (frame.type === 'open')
            ws.send(
              JSON.stringify({
                type: 'ready',
                user: 'fixture',
                host: 'fixture.invalid',
                port: 22,
                persistent: true,
                slot: 1,
                instances: { 1: instance },
              }),
            )
          if (frame.type === 'end') end.resolve(ws)
          if (frame.type === 'close') closed.resolve()
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      const open = page.getByRole('button', { name: 'SSH 终端', exact: true })
      await open.click()
      const pane = page.getByRole('region', { name: 'SSH 终端' })
      const button = (name) => pane.getByRole('button', { name, exact: true })
      await pane
        .locator('strong')
        .filter({ hasText: 'fixture@fixture.invalid' })
        .waitFor({ state: 'attached' })
      await run({ page, pane, open, button, controls, end: end.promise, closed: closed.promise })
      assert.equal(bytes, 0)
      assert.deepEqual(ctx.commandWrites, [])
    },
    {
      terminal: true,
      ...(mobile
        ? { hasTouch: true, viewport: { width: 375, height: 812 } }
        : { viewport: { width: 1240, height: 800 } }),
    },
  )
}

test(
  'W23-124,125,128,130,400,401,404: loss after explicit end is uncertain, never retried',
  { timeout: 25000 },
  () =>
    withPane(true, async ({ page, pane, button, controls, end }) => {
      await button('终端 1 管理').tap()
      page.once('dialog', (dialog) => dialog.dismiss())
      await button('断开终端').tap()
      assert.deepEqual(controls, [['open', undefined]])
      assert.equal(await button('粘贴').isEnabled(), true)
      page.once('dialog', (dialog) => dialog.accept())
      await button('断开终端').tap()
      const peer = await end
      assert.deepEqual(controls, [
        ['open', undefined],
        ['end', instance],
      ])
      assert.equal(await button('粘贴').isDisabled(), true)
      assert.equal(await button('断开终端').isDisabled(), true)
      await peer.close()
      const notice = pane.getByText('终端结束结果待核对，请重新打开查看。', { exact: false })
      await notice.waitFor()
      assert.equal(await notice.isVisible(), true)
      assert.equal(await button('接回终端').isVisible(), true)
      assert.equal(await button('粘贴').isDisabled(), true)
      await button('关闭').tap()
      await pane.waitFor({ state: 'hidden' })
      assert.deepEqual(controls, [
        ['open', undefined],
        ['end', instance],
      ])
    }),
)

test(
  'W23-131: hiding and reopening retains a single channel, pagehide only detaches',
  { timeout: 25000 },
  () =>
    withPane(false, async ({ page, pane, open, button, controls, closed }) => {
      await button('收起终端').click()
      await pane.waitFor({ state: 'hidden' })
      assert.deepEqual(controls, [['open', undefined]])
      await open.click()
      await pane.waitFor({ state: 'visible' })
      assert.equal(await button('粘贴').isEnabled(), true)
      assert.deepEqual(controls, [['open', undefined]])
      await page.evaluate(() => window.dispatchEvent(new Event('pagehide')))
      await closed
      await pane.waitFor({ state: 'hidden' })
      assert.deepEqual(controls, [
        ['open', undefined],
        ['close', undefined],
      ])
    }),
)
