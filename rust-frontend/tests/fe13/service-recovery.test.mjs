import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

for (const issue of ['restart', 'update', 'revoked', 'manual']) {
  test(
    'BASE-11: an unavailable service does not spend the identity check before ' + issue + ' recovery',
    async () => {
      let offline = false
      let revoked = false
      await withWorkspaceFixture(
        async (ctx) => {
          const { page, api, controls } = ctx
          await loginWorkspace(ctx)
          page.setDefaultTimeout(6000)
          const checks = []
          await page.route('**/auth/session', (route) => {
            checks.push(offline)
            return offline ? route.abort('connectionrefused') : route.fallback()
          })
          const notice = page.locator('.service-notice')
          const first = page.waitForRequest((request) =>
            [api + '/targets', api + '/auth/session'].includes(new URL(request.url()).pathname),
          )
          const socket = controls.eventSocket
          controls.interruptRead = offline = true
          if (issue === 'update' || issue === 'manual')
            socket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
          else await socket.close({ code: issue === 'restart' ? 1012 : 1008 })
          const read = await first
          assert.equal(new URL(read.url()).pathname, api + '/targets')
          assert.equal((await read.response()).status(), 502)
          await notice.waitFor()
          const planned = issue === 'manual' ? 'update' : issue
          assert.equal(await notice.getAttribute('data-state'), issue === 'revoked' ? 'network' : planned)
          assert.deepEqual(checks, [])
          const reconnect = page.getByRole('button', { name: '重新连接', exact: true })
          if (issue === 'manual') {
            await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
            await reconnect.waitFor()
            assert.ok(await page.locator('#app').evaluate((el) => el.inert))
            assert.equal(await notice.isVisible(), false)
          }
          const identity = page.waitForResponse('**/auth/session')
          if (issue === 'revoked') {
            revoked = true
            controls.expireOnRead = api + '/targets'
          }
          controls.interruptRead = offline = false
          if (issue === 'manual') await reconnect.click()
          const result = await identity
          assert.equal((await result.json()).authenticated, issue !== 'revoked')
          // The foreground event opened a replacement socket while the
          // fixture was offline. Release its withheld map after the check.
          if (issue === 'manual') {
            assert.notEqual(controls.eventSocket, socket)
            ctx.publish()
          }
          if (issue === 'revoked') {
            await page.locator('#login-name').waitFor()
            assert.equal(await page.locator('.workspace').count(), 0)
          } else {
            await page.getByText('服务已恢复，已自动重连', { exact: true }).waitFor()
            assert.notEqual(controls.eventSocket, socket)
            assert.equal(await page.locator('#app').evaluate((el) => el.inert), false)
            await notice.waitFor({ state: 'detached' })
          }
          assert.deepEqual(checks, issue === 'manual' ? [true, false] : [false])
          for (const writes of [
            ctx.lifecycleWrites,
            ctx.commandWrites,
            ctx.interactionWrites,
            ctx.scanWrites,
          ])
            assert.equal(writes.length, 0)
        },
        { holdVersions: () => offline || revoked },
      )
    },
  )
}
