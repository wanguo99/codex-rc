// Inject a failed or delayed module into the isolated production workspace.
// H088 must wait for a committed view, including after the menu was cached.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
import { commonSessionActions } from '../../frontend/tests/session-inspection.mjs'

const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const phone = { hasTouch: true, viewport: { width: 390, height: 820 } }
const draft = '等待任务面板的合成草稿'
const plan = '工作计划'
const edit = '编辑常用操作'
const details = '/api/v2/targets/east/threads/shared/details'

async function scenario(ctx, mobile, name, source, outcome) {
  const { page } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  const activate = (el) => (mobile ? el.tap() : el.click())
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const more = button(page, '当前会话更多操作')
  const toggle = button(page.locator('.chat-header'), plan)
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const failure = page.getByText(/加载失败.*刷新/)
  const chunk = name === edit ? 'SessionMenuEditor' : 'TaskProgress'
  const abort = outcome.startsWith('abort')
  const script = '**/assets/' + chunk + '-*.js'
  const held = Promise.withResolvers()
  const reads = []
  const saves = []
  let loads = 0
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.pathname.endsWith('/details')) reads.push([url.pathname, url.searchParams.get('section')])
    if (url.pathname.endsWith('/appearance') && request.method() !== 'GET') saves.push(request.method())
  })
  await page.route('**' + details + '?section=plan', (route) =>
    route.fulfill({
      json: { targetId: 'east', epoch: ctx.versions.east.epoch, threadId: ctx.a.id, thread: ctx.a },
    }),
  )
  await page.route(script, async (route) => {
    loads++
    await held.promise
    return abort ? route.abort('failed') : route.fallback()
  })
  try {
    await loginWorkspace(ctx)
    await activate(ctx.sessionRow('项目 A').locator('.thread-row'))
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
    await editor.fill(draft)
    const workspace = await page.locator('.workspace').elementHandle()
    if (source !== 'header') {
      await activate(more)
      await menu.waitFor()
      if (source === 'warm') {
        await activate(button(menu, '关闭会话管理'))
        await menu.waitFor({ state: 'detached' })
      }
    }
    const entry = source === 'menu' ? button(commonSessionActions(menu), name) : toggle
    assert.equal(loads, 0)
    const [request] = await Promise.all([page.waitForRequest(script), activate(entry)])
    assert.equal(request.method(), 'GET')
    assert.deepEqual(reads, [])
    let value = draft
    if (abort) {
      // Hold any modulepreload until Vite has loaded its companion styles.
      // A failure before import() may otherwise be retried by the browser.
      await page.waitForFunction(() =>
        [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => link.sheet),
      )
      await page.evaluate(
        () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
      )
      if (outcome === 'abortTyping') {
        await activate(editor)
        await page.keyboard.press('End')
        await page.keyboard.insertText('仍在输入')
        value += '仍在输入'
        assert.equal(await editor.inputValue(), value)
        assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
      }
      const failed = page.waitForEvent('requestfailed', (r) => r === request)
      held.resolve()
      await failed
      await failure.waitFor()
    } else {
      if (name === plan) {
        // A floating plan may not block chat even while its code is in flight.
        assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
        await activate(editor)
        await page.keyboard.press('End')
        await page.keyboard.insertText('等待中')
        value += '等待中'
        assert.equal(await editor.inputValue(), value)
        await activate(toggle)
        assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
      } else {
        const cancel = button(page.getByRole('dialog'), '取消')
        await cancel.and(page.locator(':focus')).waitFor()
        if (outcome === 'escape') await page.keyboard.press('Escape')
        else await activate(cancel)
        await cancel.waitFor({ state: 'detached' })
        if (name === edit) {
          await entry.and(page.locator(':focus')).waitFor()
          await page.keyboard.press('Escape')
          await menu.waitFor({ state: 'detached' })
        }
      }
      await activate(editor)
      const pending = page.waitForResponse(script)
      held.resolve()
      const response = await pending
      assert.ok(response.ok())
      // Wait for module evaluation before checking late side effects.
      await page.evaluate(async (url) => {
        await import(url)
      }, response.url())
    }
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
    assert.equal(loads, 1)
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
    assert.equal(await page.getByRole('dialog', { name, exact: true }).count(), 0)
    assert.ok(
      await workspace.evaluate((el) => el.isConnected && !sessionStorage.getItem('codex-rc.startup-retry')),
    )
    if (!abort) {
      assert.equal(await failure.count(), 0)
      assert.ok(await editor.evaluate((el) => el === document.activeElement))
    } else if (outcome === 'abortTyping') {
      assert.ok(await editor.evaluate((el) => el === document.activeElement))
    } else if (await menu.isVisible()) {
      await entry.and(page.locator(':focus')).waitFor()
      await page.keyboard.press('Escape')
      await menu.waitFor({ state: 'detached' })
    } else {
      const trigger = source === 'menu' ? more : toggle
      await trigger.and(page.locator(':focus')).waitFor()
    }
    await activate(editor)
    assert.equal(await editor.inputValue(), value)
    await page.keyboard.press('End')
    await page.keyboard.insertText('继续')
    assert.equal(await editor.inputValue(), value + '继续')
    await activate(more)
    await button(menu, edit).waitFor()
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'detached' })
    assert.deepEqual(reads, [])
    if (!abort) {
      const [reply] = await Promise.all([
        page.waitForResponse('**' + details + '?section=plan'),
        activate(toggle),
      ])
      assert.ok(reply.ok() && reply.request().method() === 'GET')
      await page
        .getByRole('dialog', { name: plan, exact: true })
        .getByText('还没有方案', { exact: true })
        .waitFor()
      assert.deepEqual(reads, [[details, 'plan']])
      await activate(toggle)
      await button(page, '关闭工作计划').waitFor({ state: 'detached' })
    }
    assert.equal(await page.getByRole('dialog').count(), 0)
    assert.deepEqual(saves, [])
    assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.interactionWrites], [[], [], []])
  } finally {
    held.resolve()
  }
}

for (const [id, name, source, outcome, mobile] of [
  ['W19-469', plan, 'header', 'abort', false],
  ['W19-469', plan, 'header', 'abortTyping', false],
  ['W19-469', plan, 'warm', 'abort', true],
  ['W19-010', plan, 'menu', 'abort', false],
  ['W19-014', '任务目标', 'menu', 'abort', true],
  ['W19-012', '子智能体', 'menu', 'abort', false],
  ['W19-011', '任务目标', 'menu', 'escape', false],
  ['W19-015', '子智能体', 'menu', 'cancel', true],
  ['W19-013', plan, 'menu', 'dismiss', true],
  ['W07-169', edit, 'menu', 'abort', false],
  ['W07-169', edit, 'menu', 'escape', false],
]) {
  test(`${id} ${name} ${source} ${outcome} leaves chat usable · mobile=${mobile}`, () =>
    withWorkspaceFixture((ctx) => scenario(ctx, mobile, name, source, outcome), mobile ? phone : {}))
}
