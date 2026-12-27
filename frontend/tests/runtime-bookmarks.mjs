// Navigation and split-load checks against the private built workspace only.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

test('W01-002..004 W01-014 W02-002 bookmarks replace only the current history entry for both identities', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, origin } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await page.addInitScript(() => {
      window.initialNavigation = { length: history.length, path: location.pathname }
      if (location.search.includes('account-slot'))
        history.replaceState({ ...history.state, codexRcAccountSlot: 'obsolete', unrelated: 'kept' }, '')
    })
    const open = async (path, signedIn) => {
      await page.goto(origin + path + '?keep=fixture&account-slot=' + 'a'.repeat(32))
      if (signedIn) await ctx.sessionRow('项目 A').waitFor()
      else await page.getByRole('heading', { name: '登录工作台', exact: true }).waitFor()
      const observed = await page.evaluate(() => ({
        from: window.initialNavigation.path,
        path: location.pathname,
        search: location.search,
        added: history.length - window.initialNavigation.length,
        removed: !Object.hasOwn(history.state, 'codexRcAccountSlot'),
        other: history.state.unrelated,
      }))
      assert.deepEqual(observed, {
        from: path,
        path: signedIn ? '/' : '/login',
        search: '?keep=fixture',
        added: 0,
        removed: true,
        other: 'kept',
      })
      assert.equal(await page.locator('.workspace').count(), Number(signedIn))
    }
    for (const path of ['/central/login', '/central/', '/login']) await open(path, false)
    assert.equal(ctx.controls.eventSocket, undefined)
    await loginWorkspace(ctx)
    for (const path of ['/central/login', '/central/', '/login']) await open(path, true)
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('W01-025 a failed private script leaves a usable keyboard reload and recovers the same page', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, origin } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    const address = origin + '/?keep=fixture'
    await page.goto(address)
    const set = (name, value) => page.getByLabel(name, { exact: true }).fill(value)
    await set('用户名', 'fixture')
    await set('密码', 'synthetic-fixture')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.getByRole('heading', { name: '设置新密码', exact: true }).waitFor()
    await set('当前密码', 'synthetic-fixture')
    await set('新密码', 'synthetic-replacement')
    await set('确认新密码', 'synthetic-replacement')
    // Block scripts only during the transition to the authorized workspace.
    // Do this before the first mount to avoid a warm browser module cache.
    const script = (url) => url.origin === origin && url.pathname.endsWith('.js')
    let blocked = 0
    const hold = (route) => {
      blocked++
      return route.abort()
    }
    await page.route(script, hold)
    await page.getByRole('button', { name: '修改密码', exact: true }).click()
    const status = page.getByRole('status')
    await status.filter({ hasText: '工作台资源未加载，请重新加载。' }).waitFor()
    const reload = page.getByRole('link', { name: '重新加载', exact: true })
    assert.ok(blocked > 0)
    assert.equal((await status.textContent()).trim(), '工作台资源未加载，请重新加载。')
    assert.equal(await page.locator('.workspace').count(), 0)
    assert.ok(await reload.isVisible())
    await page.unroute(script, hold)
    await reload.focus()
    await Promise.all([
      page.waitForEvent('framenavigated', (frame) => frame === page.mainFrame()),
      page.keyboard.press('Enter'),
    ])
    await ctx.sessionRow('项目 A').waitFor()
    assert.equal(page.url(), address)
    assert.equal(await page.locator('.workspace').count(), 1)
    assert.equal(await reload.count(), 0)
    assert.deepEqual(ctx.commandWrites, [])
  }))
