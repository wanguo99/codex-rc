import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
const quotaDialog = (page) => page.getByRole('dialog', { name: '账户额度', exact: true })
const openQuota = (page) => page.locator('.session-status-bar .quota-control')
async function select(ctx) {
  const { page } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await ctx.controls.waitForLiveSelection('east', 'shared')
}

test('W20-057,062,065,241 a transient failure marks the previous quota, a denial clears it inside the open panel', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls } = ctx
    controls.controlStatusOverride = { status: 'systemError', quotaRecovery: 'waiting' }
    await page.addInitScript(() => {
      const schedule = window.setInterval.bind(window)
      const now = Date.now.bind(Date)
      let offset = 0
      Date.now = () => now() + offset
      window.setInterval = (fn, ms, ...args) => {
        if (ms === 10000)
          window.checkQuota = (elapsed) => {
            offset += elapsed
            fn()
          }
        return schedule(fn, ms, ...args)
      }
    })
    const reads = []
    await page.route('**/targets/east/limits', (route) => {
      reads.push(route.request().method())
      if (reads.length === 1) return route.fallback()
      const denied = reads.length === 3
      return route.fulfill(
        denied
          ? { status: 403, json: { detail: '已无权读取' } }
          : { status: 503, json: { code: 'TARGET_READ_UNAVAILABLE', detail: '暂不可用' } },
      )
    })
    await select(ctx)
    const chip = openQuota(page),
      dialog = quotaDialog(page)
    await chip.click()
    await dialog.getByRole('progressbar').first().waitFor()
    assert.equal(await chip.getAttribute('title'), '额度 75% · 60%')
    await page.evaluate(() => window.checkQuota(31000))
    await dialog.getByText('暂时无法更新，显示上次有效额度。').waitFor()
    assert.equal(await chip.getAttribute('title'), '额度 75% · 60% · 上次读取')
    assert.equal(await dialog.getByRole('progressbar').count(), 2)
    await page.evaluate(() => window.checkQuota(1000))
    assert.deepEqual(reads, ['GET', 'GET'])
    await page.evaluate(() => window.checkQuota(30000))
    await dialog.getByText('账户额度不可用（并非无限额度）。').waitFor()
    assert.equal((await dialog.getByRole('progressbar').count()) + (await chip.count()), 0)
    assert.equal(await dialog.getByText(/合成额度|更新于|上次有效/).count(), 0)
    assert.deepEqual(reads, ['GET', 'GET', 'GET'])
    assert.deepEqual([ctx.settingsWrites, ctx.commandWrites], [[], []])
  }))

for (const change of ['epoch', 'logout']) {
  test(
    'W20-058,068–070 a quota returned after ' + change + ' cannot populate a different device or connection',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, versions } = ctx
        await page.addInitScript(() => {
          const fetch = window.fetch.bind(window)
          window.fetch = (path, init) => {
            if (!String(path).endsWith('/targets/east/limits')) return fetch(path, init)
            window.fetch = fetch
            return new Promise((resolve) => {
              window.held = {
                signal: init.signal,
                method: init.method,
                finish: () =>
                  resolve(
                    Response.json({
                      available: true,
                      updatedAt: 1700000000,
                      items: [
                        {
                          id: 'old',
                          label: '旧额度',
                          windows: [{ kind: 'primary', durationMinutes: 60, usedPercent: 19 }],
                        },
                      ],
                    }),
                  ),
              }
            })
          }
        })
        await select(ctx)
        await page.waitForFunction(() => window.held)
        if (change === 'epoch') {
          versions.east.epoch = 'new-east'
          ctx.publish()
          await page.waitForFunction(
            (epoch) => history.state?.codexRcOpenSession?.epoch === epoch,
            versions.east.epoch,
          )
          await openQuota(page).click()
          await quotaDialog(page).getByText('合成额度', { exact: true }).waitFor()
        } else {
          await page.getByRole('button', { name: /用户账户菜单$/ }).click()
          await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
          await page.getByRole('heading', { name: '登录工作台' }).waitFor()
          ctx.controls.secondAccount = true
          await page.getByLabel('用户名', { exact: true }).fill('fixture')
          await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
          await button(page, '登录').click()
          await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
        }
        assert.deepEqual(
          await page.evaluate(async () => {
            const { signal, method, finish } = window.held
            finish()
            await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
            return [signal.aborted, method]
          }),
          [true, 'GET'],
        )
        assert.equal(await page.getByText(/旧额度|额度 81%/).count(), 0)
        if (change === 'epoch') {
          assert.equal(await openQuota(page).getAttribute('title'), '额度 75% · 60%')
          assert.equal(await quotaDialog(page).getByRole('progressbar').count(), 2)
        } else assert.equal(await openQuota(page).count(), 0)
        assert.deepEqual([ctx.settingsWrites, ctx.commandWrites], [[], []])
      }),
  )
}
