import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const session = '**/auth/session'
const chip = (page) => page.locator('.session-status-bar .quota-control')
const dialog = (page) => page.getByRole('dialog', { name: '账户额度', exact: true })

async function setup(ctx) {
  const { page } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await page.evaluate(() => {
    window.expired = 0
    window.addEventListener('codex-rc:auth-expired', () => window.expired++)
  })
}

for (const kind of ['complete', 'truncated', 'stalled', '409', '503']) {
  test('INT-100 · H064 401 withdraws open quota and verifies once · ' + kind, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      await setup(ctx)
      const start = Date.now()
      await page.clock.setFixedTime(new Date(start))
      const select = (name) => ctx.sessionRow(name).locator('.thread-row').click()
      await select('项目 A')
      await chip(page).waitFor()
      assert.equal(await chip(page).getAttribute('title'), '额度 75% · 60%')
      await select('项目 B')
      await page.getByRole('button', { name: /额度 30% · 60%/ }).waitFor()
      await page.evaluate((kind) => {
        const fetch = window.fetch.bind(window)
        window.quotaReads = []
        window.fetch = async (path, init) => {
          if (!path.endsWith('/targets/east/limits')) return fetch(path, init)
          window.quotaReads.push([init.method, init.headers['X-RC-Device']])
          if (window.quotaReads.length === 1 && (kind === '409' || kind === '503'))
            return Response.json(
              { code: kind === '409' ? 'STALE_SCOPE' : 'TARGET_READ_UNAVAILABLE' },
              { status: Number(kind) },
            )
          // A current 401 must invalidate the workspace even if the response body never completes.
          await new Promise((resolve) => (window.rejectQuota = resolve))
          if (kind === 'stalled') return new Response(new ReadableStream(), { status: 401 })
          if (kind === 'truncated') return new Response('{"code":', { status: 401 })
          return Response.json({ code: 'AUTH_REQUIRED' }, { status: 401 })
        }
      }, kind)
      const identity = Promise.withResolvers()
      const checks = []
      await page.route(session, async (route) => {
        checks.push(route.request().method())
        await identity.promise
        await route.fulfill({ json: { authenticated: false } })
      })
      try {
        await page.clock.setFixedTime(new Date(start + 30000))
        await select('项目 A')
        if (kind === '409' || kind === '503') {
          await chip(page).click()
          await dialog(page).getByText('暂时无法更新，显示上次有效额度。').waitFor()
          await dialog(page)
            .getByText(/剩余 75%/)
            .waitFor()
          assert.deepEqual(checks, [])
          assert.equal(await page.evaluate(() => window.expired), 0)
          await dialog(page).getByRole('button', { name: '关闭额度详情' }).click()
          await select('项目 B')
          await page.getByRole('button', { name: /额度 30% · 60%/ }).waitFor()
          await page.clock.setFixedTime(new Date(start + 60000))
          await select('项目 A')
        }
        await page.waitForFunction(() => !!window.rejectQuota)
        await chip(page).click()
        await dialog(page)
          .getByText(/剩余 75%/)
          .waitFor()
        await Promise.all([page.waitForRequest(session), page.evaluate(() => window.rejectQuota())])
        await dialog(page).waitFor({ state: 'detached' })
        assert.equal(await chip(page).count(), 0)
        assert.equal(await page.getByLabel('用户名', { exact: true }).count(), 0)
        assert.equal(await page.evaluate(() => window.expired), 1)
        await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:auth-expired')))
        identity.resolve()
        await page.getByLabel('用户名', { exact: true }).waitFor()
        assert.deepEqual(checks, ['GET'])
        const count = kind === '409' || kind === '503' ? 2 : 1
        assert.deepEqual(
          await page.evaluate(() => window.quotaReads),
          Array(count).fill(['GET', 'fixture-device']),
        )
        assert.deepEqual([ctx.settingsWrites, ctx.commandWrites], [[], []])
      } finally {
        identity.resolve()
      }
    }),
  )
}

test('INT-100 · an old H064 401 cannot invalidate a newly signed-in account', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await setup(ctx)
    await page.evaluate(() => {
      const fetch = window.fetch.bind(window)
      window.fetch = async (path, init) => {
        if (!path.endsWith('/targets/east/limits')) return fetch(path, init)
        window.fetch = fetch
        window.oldQuota = init.signal
        await new Promise((resolve) => (window.releaseOld = resolve))
        return Response.json({ code: 'AUTH_REQUIRED' }, { status: 401 })
      }
    })
    await ctx.sessionRow('项目 A').locator('.thread-row').click()
    await page.waitForFunction(() => !!window.releaseOld)
    await page.getByRole('button', { name: /用户账户菜单$/ }).click()
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    ctx.controls.secondAccount = true
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    const empty = page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true })
    await empty.waitFor()
    const checks = ctx.reads.filter((path) => path === ctx.api + '/auth/session').length
    assert.equal(
      await page.evaluate(async () => {
        window.releaseOld()
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        return window.oldQuota.aborted && window.expired === 0
      }),
      true,
    )
    assert.ok(await empty.isVisible())
    assert.equal(ctx.reads.filter((path) => path === ctx.api + '/auth/session').length, checks)
  }))
