import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const phone = { viewport: { width: 375, height: 812 }, hasTouch: true }

test('W15-121 · the loading shell does not read prompts or consume the workspace login', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await page.addInitScript(() => {
      window.promptMounts = []
      const request = window.fetch
      window.fetch = function (path, init) {
        if (String(path).endsWith('/api/v2/prompts')) {
          window.promptMounts.push([init?.method, !!document.querySelector('.workspace')])
        }
        return request.call(this, path, init)
      }
    })
    let loading = 0
    await page.route('**/assets/SessionWorkspace-*.js', async (route) => {
      await page.locator('[data-codex-startup]').waitFor()
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => resolve())))
      loading++
      await route.continue()
    })
    await loginWorkspace(ctx)
    assert.equal(loading, 1)
    assert.deepEqual(await page.evaluate(() => window.promptMounts), [['GET', true]])
  }))

async function editor(ctx) {
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await ctx.page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  const input = ctx.page.getByLabel('会话消息输入')
  await input.fill('保留原稿')
  await ctx.page.locator('button.send:enabled').waitFor()
  return input
}

test('W15-008–012,073–076: composition keeps touch and keyboard history out of the candidate text', () =>
  withWorkspaceFixture(async (ctx) => {
    const input = await editor(ctx)
    const previous = ctx.page.getByLabel('上一条历史输入')
    const next = ctx.page.getByLabel('下一条历史输入')
    await input.evaluate((el) => {
      el.focus()
      el.setSelectionRange(1, 3, 'backward')
    })
    await previous.tap()
    assert.equal(await input.inputValue(), '历史输入 A')
    await next.tap()
    assert.deepEqual(
      await input.evaluate((el) => [
        el.value,
        el.selectionStart,
        el.selectionEnd,
        el.selectionDirection,
        document.activeElement === el,
      ]),
      ['保留原稿', 1, 3, 'backward', true],
    )
    await input.evaluate((el) => {
      el.setSelectionRange(4, 4)
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      for (const key of ['Enter', 'ArrowUp', 'ArrowDown', 'Escape'])
        el.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
    })
    await ctx.page.locator('button.send:disabled').waitFor()
    await previous.evaluate((button) => button.click())
    assert.equal(await input.inputValue(), '保留原稿')
    assert.equal(await ctx.page.locator('.draft-count').innerText(), '4 字')
    assert.equal(await previous.isDisabled(), true)
    await input.dispatchEvent('compositionend')
    await input.evaluate((el) => {
      for (const extra of [{ keyCode: 229 }, { isComposing: true }])
        el.dispatchEvent(
          new KeyboardEvent('keydown', { key: 'Enter', ...extra, bubbles: true, cancelable: true }),
        )
    })
    await input.press('Shift+Enter')
    assert.equal(await input.inputValue(), '保留原稿\n')
    assert.deepEqual(ctx.commandWrites, [])
  }, phone))

test('W15-008,081,091: starting composition cancels a pending older-input lookup before the first input event', () =>
  withWorkspaceFixture(async (ctx) => {
    const input = await editor(ctx)
    const gate = Promise.withResolvers()
    const requests = []
    await ctx.page.route('**/east/threads/shared/transcript?*', async (route) => {
      const cursor = new URL(route.request().url()).searchParams.get('cursor')
      if (!cursor) return route.fallback()
      requests.push(cursor)
      await gate.promise
      return route.fallback()
    })
    try {
      await input.press('ArrowUp')
      const read = ctx.page.waitForRequest((request) => request.url().includes('cursor=older-messages'))
      await input.press('ArrowUp')
      await read
      const busy = ctx.page.getByText('正在读取历史输入…', { exact: true })
      await busy.waitFor()
      await input.dispatchEvent('compositionstart')
      await ctx.page.locator('[data-composing]').waitFor()
      assert.equal(await busy.count(), 0)
      assert.equal(await input.inputValue(), '历史输入 A')
      assert.deepEqual(requests, ['older-messages'])
      assert.deepEqual(ctx.commandWrites, [])
    } finally {
      gate.resolve()
    }
  }))

test('W15-125/127 · a denied refresh retains the prompt edit and allows one explicit read', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const panel = page.getByRole('dialog', { name: '常用提示词' })
    await panel.getByRole('button', { name: /添加常用提示词/ }).click()
    const editor = panel.getByLabel('新的常用提示词')
    await editor.fill('待确认的编辑')
    const calls = []
    await page.route('**/api/v2/prompts', async (route) => {
      calls.push(route.request().method())
      if (calls.length === 1) return route.fulfill({ status: 400, json: { detail: '隔离读取失败' } })
      await route.fallback()
    })
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    await panel.getByText(/提示词暂不可用/).waitFor()
    const submit = panel.getByRole('button', { name: '添加', exact: true })
    assert.equal(await submit.isDisabled(), true)
    assert.deepEqual(calls, ['GET'])
    await panel.getByRole('button', { name: '重新读取' }).click()
    await panel.locator('.template-add-form button.primary:enabled').waitFor()
    assert.equal(await editor.inputValue(), '待确认的编辑')
    assert.deepEqual(calls, ['GET', 'GET'])
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('W15-128–132: prompt write reads back a different ordered list once and preserves the edit', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const panel = page.getByRole('dialog', { name: '常用提示词' })
    await panel.getByRole('button', { name: /添加常用提示词/ }).click()
    const field = panel.getByLabel('新的常用提示词')
    await field.fill('本地待保存')
    const requests = []
    await page.route('**/api/v2/prompts', async (route) => {
      const req = route.request()
      requests.push(req.method())
      if (req.method() === 'PUT') {
        assert.deepEqual(req.postDataJSON(), { revision: 0, items: ['账号收藏', '本地待保存'] })
        return route.fulfill({
          json: { revision: 1, items: ['本地待保存', '账号收藏'] },
          headers: { 'X-RC-Stub': 'true' },
        })
      }
      return route.fulfill({ json: { revision: 1, items: ['本地待保存', '账号收藏'] } })
    })
    await panel.getByRole('button', { name: '添加', exact: true }).click()
    await panel.getByText('提示词已更新，请核对列表后重新保存。').waitFor()
    assert.equal(await field.inputValue(), '本地待保存')
    assert.deepEqual(await panel.locator('.template-choice').allTextContents(), ['本地待保存', '账号收藏'])
    assert.deepEqual(requests, ['PUT', 'GET'])
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('W15-209,211: delayed clipboard completion after switching sessions never affects either draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const input = await editor(ctx)
    const { page } = ctx
    await page.evaluate(() => {
      window.clipboardCalls = []
      const hold = (value) =>
        new Promise((resolve) => {
          window.clipboardCalls.push(value)
          window.finishClipboard = () => resolve('迟到的文本')
        })
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { readText: () => hold('读取'), writeText: (text) => hold(text) },
      })
    })
    const select = async (name) => {
      await ctx
        .sessionRow('项目 ' + name)
        .locator('.thread-row')
        .click()
      await page.getByText('项目 ' + name + ' 最近消息', { exact: true }).waitFor()
      await page.locator('.composer-editor textarea:enabled').waitFor()
    }
    for (const [action, next, before, value] of [
      ['paste', 'B', '保留原稿', '第二份草稿'],
      ['cut', 'A', '第二份草稿', '保留原稿'],
    ]) {
      assert.equal(await input.inputValue(), before)
      const button = page.locator('.' + action + '-button')
      await button.click()
      assert.equal(await button.getAttribute('aria-busy'), 'true')
      await select(next)
      if (next === 'B') await input.fill(value)
      await page.evaluate(async () => {
        window.finishClipboard()
        await new Promise(requestAnimationFrame)
      })
      assert.equal(await input.inputValue(), value)
      assert.equal(await button.getAttribute('aria-busy'), 'false')
      assert.equal(await page.locator('.paste-note').count(), 0)
    }
    await select('B')
    assert.equal(await input.inputValue(), '第二份草稿')
    assert.deepEqual(await page.evaluate(() => window.clipboardCalls), ['读取', '第二份草稿'])
    assert.deepEqual(ctx.commandWrites, [])
  }))
