import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const settingsButton = (page) => page.getByRole('button', { name: /^模型与权限：.+/ })
const panel = (page) => page.getByRole('dialog', { name: '模型与权限设置', exact: true })
async function select(ctx) {
  const { page, sessionRow, controls } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await controls.waitForLiveSelection('east', 'shared')
  await page.locator('.attach-button:enabled').waitFor()
  await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
}

for (const change of ['account', 'configuration', 'epoch']) {
  test(
    'FE13.9 W20-050,130,189 a changed ' +
      change +
      ' retires both model and permission choices for the same thread',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, versions, preferences, targets } = ctx
        const reads = []
        await select(ctx)
        await page.route(/\/targets\/east\/threads\/shared\/(models|permission-profiles)$/, (route) => {
          const req = route.request()
          const path = new URL(req.url()).pathname.split('/').at(-1)
          reads.push([req.method(), path])
          if (reads.length <= 2) return route.fallback()
          return route.fulfill({
            json:
              path === 'models'
                ? {
                    available: true,
                    provider: 'fixture',
                    items: [
                      {
                        model: 'current-model',
                        displayName: '新目录',
                        supportedReasoningEfforts: [{ reasoningEffort: 'medium' }],
                      },
                    ],
                  }
                : { current: 'current-profile', items: [{ id: 'current-profile', allowed: true }] },
          })
        })
        const dialog = panel(page),
          model = dialog.locator('select').first()
        await settingsButton(page).click()
        await model.selectOption('fixture-next')
        await dialog.getByLabel('后续轮次权限模式').selectOption('fixture-narrow')
        assert.ok(await dialog.getByRole('button', { name: '应用模型', exact: true }).isEnabled())
        const target = targets.find((row) => row.id === 'east')
        if (change === 'account') {
          preferences.east.scope = 'd'.repeat(64)
          versions.east.preferencesRevision = 1
        } else if (change === 'configuration') target.configRevision++
        else versions.east.epoch = 'new-east'
        versions.east.revision++
        versions.west.epoch = 'peer-reconnected'
        ctx.publish()
        await page.waitForFunction(
          ({ account, revision, epoch }) => {
            const saved = history.state?.codexRcOpenSession
            return saved?.account === account && saved.revision === revision && saved.epoch === epoch
          },
          { account: preferences.east.scope, revision: target.configRevision, epoch: versions.east.epoch },
        )
        await page.locator('.attach-button:enabled').waitFor()
        assert.equal(
          await dialog.locator('option[value="fixture-next"],option[value="fixture-narrow"]').count(),
          0,
        )
        if (!(await dialog.count())) await settingsButton(page).click()
        await dialog.locator('option[value="current-model"]').waitFor({ state: 'attached' })
        assert.equal(await dialog.locator('option[value="current-profile"]').count(), 1)
        assert.equal(
          await dialog.locator('option[value="fixture-next"],option[value="fixture-narrow"]').count(),
          0,
        )
        assert.deepEqual(reads.sort(), [
          ['GET', 'models'],
          ['GET', 'models'],
          ['GET', 'permission-profiles'],
          ['GET', 'permission-profiles'],
        ])
        assert.deepEqual([ctx.commandWrites, ctx.settingsWrites, ctx.lifecycleWrites], [[], [], []])
      }),
  )
}

test('W20-130,137 two late catalogs cannot replace options selected on a different target with the same thread ID', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls } = ctx
    ctx.b.model = 'fixture-model'
    await select(ctx)
    await page.evaluate(() => {
      const fetch = window.fetch.bind(window)
      window.catalogs = []
      window.fetch = (path, init) => {
        const match = String(path).match(/\/targets\/east\/threads\/shared\/(models|permission-profiles)$/)
        if (!match) return fetch(path, init)
        return new Promise((resolve) => {
          window.catalogs.push({
            type: match[1],
            signal: init.signal,
            method: init.method,
            finish: () =>
              resolve(
                Response.json(
                  match[1] === 'models'
                    ? {
                        available: true,
                        provider: 'fixture',
                        items: [
                          {
                            model: 'old-model',
                            displayName: '旧目录',
                            supportedReasoningEfforts: [{ reasoningEffort: 'medium' }],
                          },
                        ],
                      }
                    : { current: 'old-profile', items: [{ id: 'old-profile', allowed: true }] },
                ),
              ),
          })
        })
      }
    })
    await settingsButton(page).click()
    await page.waitForFunction(() => window.catalogs.length === 2)
    const dialog = panel(page)
    assert.ok(await dialog.getByRole('button', { name: '应用模型', exact: true }).isDisabled())
    await dialog.getByRole('button', { name: '关闭模型与权限设置', exact: true }).click()
    await ctx.sessionRow('项目 B').locator('.thread-row').click()
    await controls.waitForLiveSelection('west', 'shared')
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    await settingsButton(page).click()
    const model = dialog.locator('select').first(),
      profile = dialog.getByLabel('后续轮次权限模式')
    await model.selectOption('fixture-next')
    await profile.selectOption('fixture-narrow')
    assert.deepEqual(
      await page.evaluate(async () => {
        for (const item of window.catalogs) item.finish()
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        return window.catalogs.map((c) => [c.type, c.method, c.signal.aborted]).sort()
      }),
      [
        ['models', 'GET', true],
        ['permission-profiles', 'GET', true],
      ],
    )
    assert.equal(await model.inputValue(), 'fixture-next')
    assert.equal(await profile.inputValue(), 'fixture-narrow')
    assert.equal(await dialog.locator('option[value="old-model"],option[value="old-profile"]').count(), 0)
    assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.settingsWrites], [[], [], []])
  }))
