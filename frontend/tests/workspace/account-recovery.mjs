import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

test('INT-031: a missing session flag blocks entry, retries online once and never replays an invitation', () =>
  withWorkspaceFixture(async ({ page, origin, ticketCode }) => {
    let reads = 0
    const posts = []
    page.on('request', (r) => {
      if (r.method() === 'POST') posts.push(r.url())
    })
    await page.route('**/auth/session', (route) => {
      reads++
      return route.fulfill({
        json: { accountTickets: true, ...(reads > 2 ? { authenticated: false } : {}) },
      })
    })
    await page.goto(origin + '/#' + new URLSearchParams({ account: 'invite', code: ticketCode }))
    const retry = page.getByRole('button', { name: '重新读取登录状态' })
    const warning = page.getByText('暂时无法核验登录', { exact: true })
    await warning.waitFor({ timeout: 4000 })
    assert.equal(await page.locator('form').count(), 0)
    assert.equal(new URL(page.url()).hash, '')
    assert.equal(reads, 1)
    await Promise.all([
      page.waitForResponse('**/auth/session'),
      page.evaluate(() => window.dispatchEvent(new Event('online'))),
    ])
    await warning.waitFor()
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    assert.equal(reads, 2)
    await retry.click()
    await page.locator('#login-name').waitFor()
    assert.equal(reads, 3)
    assert.equal(await page.getByLabel('一次性凭据').count(), 0)
    assert.deepEqual(posts, [])
  }))

for (const action of ['invite', 'recover', 'register']) {
  test('INT-030: ' + action + ' timeout clears secrets and does not repeat the write', () =>
    withWorkspaceFixture(async ({ page, origin, ticketCode }) => {
      const invite = action === 'invite'
      const path = invite ? 'account-tickets/consume' : action
      let writes = 0
      await page.route('**/auth/' + path, () => {
        writes++
      })
      await page.goto(
        origin + (invite ? '/#' + new URLSearchParams({ account: 'invite', code: ticketCode }) : ''),
      )
      if (action === 'register') await page.getByRole('link', { name: '注册账号' }).click()
      if (action === 'recover') {
        await page.getByRole('button', { name: '忘记密码' }).click()
        await page.getByLabel('恢复方式', { exact: true }).selectOption('question')
        await page.getByLabel('辅助问题', { exact: true }).selectOption('imaginary-place')
        await page.getByLabel('找回答案', { exact: true }).fill('synthetic memorable answer')
      }
      const name = page.getByLabel('用户名', { exact: true })
      await name.fill('fixture-user')
      const secret = page.getByLabel('新密码', { exact: true })
      const confirm = page.getByLabel('确认新密码', { exact: true })
      await secret.fill('synthetic-reset-password')
      await confirm.fill('synthetic-reset-password')
      await page
        .getByRole('button', { name: action === 'register' ? '创建账号' : '设置密码', exact: true })
        .click()
      await page.getByRole('alert').waitFor({ timeout: 20000 })
      assert.equal(await name.inputValue(), 'fixture-user')
      assert.equal(await secret.inputValue(), '')
      assert.equal(await confirm.inputValue(), '')
      if (action === 'recover')
        assert.equal(await page.getByLabel('找回答案', { exact: true }).inputValue(), '')
      assert.equal(writes, 1)
      assert.match(await page.getByRole('alert').innerText(), /请求超时，结果待核对/)
    }),
  )
}

test('INT-031: rate limiting keeps entry covered and does not start a retry loop', () =>
  withWorkspaceFixture(async ({ page, origin }) => {
    let reads = 0
    await page.route('**/auth/session', (route) => {
      if (++reads === 1)
        return route.fulfill({ status: 429, headers: { 'Retry-After': '1' }, json: { detail: '请求过多' } })
      return route.fulfill({ json: { authenticated: false } })
    })
    await page.goto(origin)
    await page.getByText('请求过多', { exact: true }).waitFor({ timeout: 4000 })
    assert.equal(await page.locator('form').count(), 0)
    assert.equal(reads, 1)
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    await page.locator('#login-name').waitFor({ timeout: 4000 })
    assert.equal(reads, 2)
  }))

test('INT-031: a covered workspace waits for a manual read after one online retry', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await page.clock.install()
    await loginWorkspace(ctx)
    const path = '**/auth/session'
    let reads = 0
    let posts = 0
    page.on('request', (r) => {
      if (r.method() === 'POST') posts++
    })
    await page.route(path, (route) => {
      if (++reads > 2) return route.fallback()
      return route.fulfill({ json: {} })
    })
    const covered = page.getByRole('button', { name: '重新连接', exact: true })
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await covered.waitFor({ timeout: 4000 })
    await Promise.all([
      page.waitForResponse(path),
      page.evaluate(() => window.dispatchEvent(new Event('online'))),
    ])
    // Exercise two workspace poll cycles as well as repeat foreground events.
    await page.clock.runFor(10500)
    await page.evaluate(() => {
      window.dispatchEvent(new Event('online'))
      document.dispatchEvent(new Event('visibilitychange'))
      window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
    })
    await page.clock.runFor(10500)
    assert.equal(reads, 2)
    assert.equal(await page.locator('.workspace').isVisible(), false)
    assert.equal(await page.locator('#app').evaluate((el) => el.inert), true)
    await covered.click()
    await page.locator('.workspace').waitFor({ timeout: 4000 })
    assert.equal(reads, 3)
    assert.equal(posts, 0)
  }))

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
