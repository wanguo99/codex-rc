import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { swipe } from './touch.mjs'

const chunk = '**/assets/SessionManagement-*.js'
const mobile = { hasTouch: true, viewport: { width: 390, height: 844 } }
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const waitForFrames = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

for (const mode of ['keyboard', 'touch', 'revoke', 'failure', 'preview']) {
  test('session menu: ' + mode + ' during the first menu load never commits a stale action', () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(7000)
        ctx.updateAttention(false, undefined, false)
        const gate = Promise.withResolvers()
        const started = Promise.withResolvers()
        let loads = 0
        await page.route(chunk, async (route) => {
          loads++
          started.resolve()
          await gate.promise
          if (mode === 'failure') await route.abort()
          else await route.continue()
        })
        try {
          await loginWorkspace(ctx)
          await ctx.sessionRow('项目 A').locator('.thread-row').click()
          const editor = page.getByLabel('会话消息输入')
          await editor.fill('合成草稿')
          const entry = button(page, '当前会话更多操作')
          const pending = page.getByRole('dialog', { name: '正在加载会话操作', exact: true })
          const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
          const transcript = page.locator('.chat .transcript')
          assert.equal(loads, 0)
          const loading = page.waitForRequest(chunk)
          if (mode === 'preview') await swipe(transcript, 275, -172, 0, 'hold')
          else if (mode === 'touch') await entry.tap()
          else await entry.press('Enter')
          await loading
          await started.promise
          assert.equal(loads, 1)
          assert.equal(await menu.count(), 0)
          if (mode === 'preview') {
            assert.equal(await pending.count(), 0)
            await transcript.dispatchEvent('touchcancel')
            await page.locator('.workspace[data-swipe]').waitFor({ state: 'detached' })
          } else {
            await pending.waitFor()
            if (mode === 'keyboard') await button(pending, '取消').press('Escape')
            if (mode === 'touch') await button(pending, '取消').tap()
            if (mode === 'revoke') {
              const index = ctx.targets.findIndex((target) => target.id === 'east')
              assert.notEqual(index, -1)
              ctx.targets.splice(index, 1)
              ctx.versions.east.revision++
              ctx.publish()
            }
          }
          if (mode !== 'failure') await pending.waitFor({ state: 'detached' })
          const arrival = mode === 'failure' ? null : page.waitForResponse(chunk)
          gate.resolve()
          if (mode === 'failure') {
            await page.getByText('会话操作加载失败，请刷新页面后重试。', { exact: true }).waitFor()
            await pending.waitFor({ state: 'detached' })
          } else await arrival
          await waitForFrames(page)
          assert.equal(await menu.count(), 0)
          assert.equal(await page.getByRole('dialog', { name: '工作计划' }).count(), 0)
          if (mode !== 'revoke') {
            assert.equal(await editor.inputValue(), '合成草稿')
            if (mode === 'keyboard')
              assert.equal(await entry.evaluate((el) => document.activeElement === el), true)
            if (mode === 'failure') {
              await page.unroute(chunk)
              await page.reload()
              await entry.waitFor()
            }
            await entry.click()
            await menu.waitFor()
            await page.keyboard.press('Escape')
            await menu.waitFor({ state: 'detached' })
            assert.equal(loads, 1)
          }
          assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.interactionWrites], [[], [], []])
        } finally {
          gate.resolve()
        }
      },
      ['touch', 'preview'].includes(mode) ? mobile : {},
    ),
  )
}

test('a direct plan requests both modules concurrently and cancels before either can read details', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    const held = Promise.withResolvers()
    const observed = []
    let reads = 0
    const plan = '**/assets/TaskProgress-*.js'
    await page.route('**/targets/east/threads/shared/details?*', async (route) => {
      reads++
      await route.fallback()
    })
    for (const asset of [chunk, plan])
      await page.route(asset, async (route) => {
        observed.push(asset)
        await held.promise
        await route.continue()
      })
    try {
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      const entry = button(page, '工作计划')
      await entry.waitFor()
      assert.deepEqual(observed, [])
      await Promise.all([page.waitForRequest(chunk), page.waitForRequest(plan), entry.click()])
      assert.equal(await entry.getAttribute('aria-expanded'), 'true')
      assert.deepEqual(observed.sort(), [chunk, plan].sort())
      await entry.click()
      assert.equal(await entry.getAttribute('aria-expanded'), 'false')
      const responses = [page.waitForResponse(chunk), page.waitForResponse(plan)]
      held.resolve()
      await Promise.all(responses)
      await waitForFrames(page)
      assert.equal(reads, 0)
      assert.equal(await page.getByRole('dialog', { name: '工作计划', exact: true }).count(), 0)
      assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.interactionWrites], [[], [], []])
    } finally {
      held.resolve()
    }
  }))
