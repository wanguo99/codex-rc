import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const chunk = '**/assets/InteractionCenter-*.js'
const inline = { personal: { revision: 1, settings: { autoInteractionPopup: false } } }
const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const untouched = (ctx) =>
  assert.deepEqual([ctx.windowWrites, ctx.interactionWrites, ctx.commandWrites], [[], [], []])
const row = (ctx, name) => ctx.sessionRow('项目 ' + name).locator('.thread-row')
const detailReads = (ctx) =>
  ctx.reads.filter((path) => path.endsWith('/targets/west/threads/shared/interactions')).length
const loading = (page) =>
  page.locator('.reader-inline-interaction').getByRole('status').filter({ hasText: '正在核对请求' })
const controls = (page) => page.locator('.reader-inline-interaction :is(button:enabled,input:enabled)')

test('W18-659 the default dock renders without fetching the alternate inline panel', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    let loads = 0
    await page.route(chunk, (route) => {
      loads++
      return route.continue()
    })
    await loginWorkspace(ctx)
    const allow = page.locator('.interaction-dock').getByRole('button', { name: '同意本次', exact: true })
    await allow.waitFor()
    assert.equal(await allow.isEnabled(), true)
    assert.equal(loads, 0)
    untouched(ctx)
  }))
for (const mode of ['open', 'switch', 'revoke', 'failure']) {
  test('W18-622/659/728/730 no actionable controls during inline module loading · ' + mode, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, targets, versions } = ctx
      page.setDefaultTimeout(9000)
      const gate = Promise.withResolvers()
      let loads = 0
      await page.route(chunk, async (route) => {
        loads++
        await gate.promise
        if (mode === 'failure' && loads === 1) await route.abort()
        else await route.continue()
      })
      try {
        await loginWorkspace(ctx)
        assert.equal(loads, 0)
        await Promise.all([page.waitForRequest(chunk), row(ctx, 'B').click()])
        await loading(page).waitFor()
        assert.equal(await controls(page).count(), 0)
        assert.equal(detailReads(ctx), 0)
        if (mode === 'switch') {
          await row(ctx, 'A').click()
          await page.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
          await loading(page).waitFor({ state: 'detached' })
        } else if (mode === 'revoke') {
          const index = targets.findIndex((target) => target.id === 'west')
          assert.notEqual(index, -1)
          targets.splice(index, 1)
          await page.route('**/targets/west/pending', (route) =>
            route.fulfill({ status: 403, json: { code: 'HTTP_403', detail: 'fixture' } }),
          )
          const denied = page.waitForResponse(
            (response) => response.url().endsWith('/targets/west/pending') && response.status() === 403,
          )
          versions.west.revision++
          ctx.publish()
          await denied
          await loading(page).waitFor({ state: 'detached' })
        }
        if (mode === 'failure') {
          gate.resolve()
          const error = page.getByRole('alert').filter({ hasText: '待处理交互加载失败' })
          await error.waitFor()
          assert.match(await error.innerText(), /刷新页面后重试/)
          assert.equal(await loading(page).count(), 0)
        } else {
          const loaded = page.waitForResponse(chunk)
          gate.resolve()
          await (await loaded).finished()
          await tick(page)
        }
        if (mode === 'open') {
          const card = page.locator('.reader-inline-interaction .request-card')
          await card.waitFor()
          assert.match(await card.innerText(), /合成审批/)
          assert.ok((await controls(page).count()) > 0)
          assert.equal(detailReads(ctx), 1)
        } else {
          assert.equal(await controls(page).count(), 0)
          assert.equal(await page.locator('.request-card').count(), 0)
          assert.equal(detailReads(ctx), 0)
        }
        assert.equal(loads, 1)
        if (mode === 'failure') {
          await page.reload()
          await row(ctx, 'B').click()
          await page.locator('.reader-inline-interaction .request-card').waitFor()
          assert.equal(loads, 2)
          assert.equal(detailReads(ctx), 1)
          assert.equal(await page.getByRole('alert').filter({ hasText: '待处理交互加载失败' }).count(), 0)
        }
        untouched(ctx)
      } finally {
        gate.resolve()
      }
    }, inline),
  )
}

for (const [number, status] of [
  [650, 405],
  [650, 422],
  [650, 200],
  [651, 401],
  [652, 403],
  [653, 404],
]) {
  test(
    'W18-' +
      number +
      ' verification failure while an approval is visible · ' +
      (status === 200 ? 'stub' : status),
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, versions } = ctx
        page.setDefaultTimeout(9000)
        await loginWorkspace(ctx)
        const dock = page.locator('.interaction-dock')
        const allow = dock.getByRole('button', { name: '同意本次', exact: true })
        const decline = dock.getByRole('button', { name: '拒绝', exact: true })
        await allow.waitFor()
        assert.equal(await allow.isEnabled(), true)
        const path = '**/targets/west/threads/shared/interactions'
        if (status === 401) ctx.controls.expireOnRead = ctx.api + '/targets/west/threads/shared/interactions'
        else
          await page.route(path, (route) =>
            route.fulfill({
              status,
              ...(status === 200 ? { headers: { 'X-RC-Stub': 'true' } } : {}),
              json:
                status === 200
                  ? {
                      targetId: 'west',
                      threadId: 'shared',
                      epoch: versions.west.epoch,
                      attached: true,
                      needsAttention: false,
                      pendingUncertain: false,
                      pending: [],
                    }
                  : { code: 'HTTP_' + status, detail: 'fixture' },
            }),
          )
        const failed = page.waitForResponse(
          (response) =>
            response.url().endsWith('/targets/west/threads/shared/interactions') &&
            response.status() === status,
        )
        versions.west.revision++
        ctx.publish()
        await failed
        if (number === 650) {
          await dock.locator('.interaction-banner-copy').waitFor()
          await page.waitForFunction(
            () =>
              document.querySelector('.interaction-dock .interaction-banner-buttons button.primary')
                ?.disabled,
          )
          assert.equal(await allow.isDisabled(), true)
          assert.equal(await decline.isDisabled(), true)
          assert.equal(await dock.isVisible(), true)
          await dock.getByRole('button', { name: '查看详情', exact: true }).click()
          await dock.getByRole('alert').first().waitFor()
          assert.ok((await dock.getByRole('alert').first().innerText()).length > 0)
          assert.equal(await dock.locator('.option:enabled').count(), 0)
        } else {
          await dock.waitFor({ state: 'detached' })
          await tick(page)
          assert.equal(await dock.count(), 0)
          assert.equal(await page.locator('.request-card').count(), 0)
          if (status === 401) {
            const login = page.getByRole('button', { name: '登录', exact: true })
            await login.waitFor()
            assert.equal(await login.isVisible(), true)
          }
        }
        untouched(ctx)
      }),
  )
}

test('W18-654 an empty attention view offers terminal guidance without any default decision', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, versions } = ctx
    await page.route('**/targets/west/threads/shared/interactions', (route) =>
      route.fulfill({
        json: {
          targetId: 'west',
          threadId: 'shared',
          epoch: versions.west.epoch,
          attached: true,
          needsAttention: true,
          pendingUncertain: false,
          pending: [],
        },
      }),
    )
    await loginWorkspace(ctx)
    const dock = page.locator('.interaction-dock')
    const open = dock.locator('.interaction-banner-main')
    await open.waitFor()
    assert.equal(await dock.locator('.interaction-banner-buttons .primary').count(), 0)
    await open.click()
    const guidance = dock.locator('.dialog-empty')
    await guidance.waitFor()
    assert.match(await guidance.innerText(), /后台尚未提供可响应请求.*原终端处理/)
    assert.equal(await dock.locator('.request-card, .option, input,textarea').count(), 0)
    assert.equal(await dock.getByRole('button', { name: /同意|拒绝|提交|排队/ }).count(), 0)
    await tick(page)
    untouched(ctx)
  }))
