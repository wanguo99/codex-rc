import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'

test('prompt library: drag and keyboard reorder persist without sending', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, promptLibraries, commandWrites } = ctx
    const items = ['第一条', '第二条', '第三条']
    promptLibraries[0].items = items
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const choices = page.locator('.template-choice')
    const save = () =>
      page.waitForResponse((r) => r.url().endsWith('/prompts') && r.request().method() === 'PUT', {
        timeout: 5000,
      })
    const first = await choices.first().boundingBox()
    const last = await choices.last().boundingBox()
    await page.mouse.move(first.x + 10, first.y + 10)
    await page.mouse.down()
    await page.mouse.move(last.x + 10, last.y + 10, { steps: 6 })
    const ghost = page.locator('.drag-preview')
    assert.match(await ghost.textContent(), /第一条/)
    assert.ok(Math.abs((await ghost.boundingBox()).y - last.y) < 6)
    assert.ok((await page.locator('[data-drag-slot]').boundingBox()).y > first.y)
    await Promise.all([save(), page.mouse.up()])
    assert.equal(await ghost.count(), 0)
    assert.deepEqual(promptLibraries[0].items, [items[1], items[2], items[0]])
    await page.waitForFunction(
      () => document.querySelectorAll('.template-choice')[2].textContent.trim() === '第一条',
    )
    await page.locator('.template-remove:enabled').last().waitFor()
    await Promise.all([save(), choices.last().press('ArrowUp')])
    assert.deepEqual(promptLibraries[0].items, [items[1], items[0], items[2]])
    assert.equal(commandWrites.length, 0)
  })
})

test('prompt library: use the fewest columns that fit and scroll only within the list', async () => {
  await withWorkspaceFixture(async (context) => {
    const { page, promptLibraries, commandWrites } = context
    const items = Array.from({ length: 12 }, (_, i) => '提示词 ' + (i + 1))
    items[0] += ' 长文本'.repeat(8)
    promptLibraries[0].items = items
    await loginWorkspace(context)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const list = page.locator('.template-list')
    await list.getByText(items[0], { exact: true }).waitFor()
    async function check(width, height, columns, scroll) {
      await page.setViewportSize({ width, height })
      await page.waitForFunction(
        ([n, overflow]) => {
          const el = document.querySelector('.template-list')
          const left = [...el.querySelectorAll('.template-choice')].map((b) => b.getBoundingClientRect().left)
          return new Set(left).size === n && el.scrollHeight > el.clientHeight === overflow
        },
        [columns, scroll],
      )
      assert.equal(await list.evaluate((el) => el.scrollWidth <= el.clientWidth), true)
    }
    await check(1440, 1100, 1, false)
    await check(1440, 630, 2, false)
    await check(1440, 475, 3, false)
    await check(1440, 350, 3, true)
    await check(390, 640, 1, true)
    await check(1440, 1100, 1, false)
    assert.deepEqual(await list.locator('.template-choice').allTextContents(), items)
    const dialog = page.getByRole('dialog', { name: '常用提示词' })
    const height = await dialog.evaluate((el) => el.offsetHeight)
    await check(1440, height, 2, false)
    await list.getByRole('button', { name: '移除常用提示词' }).first().click()
    await check(1440, height, 1, false)
    await dialog.getByRole('button', { name: /添加常用提示词/ }).click()
    await dialog.getByLabel('新的常用提示词').fill(items[0])
    await dialog.getByRole('button', { name: '添加', exact: true }).click()
    await list.getByText(items[0], { exact: true }).waitFor()
    await check(1440, height, 2, false)
    assert.equal(commandWrites.length, 0)
  })
})

test('accounts and devices: a fresh identity receives no previous session or prompt data', async () => {
  await loggedIn(async ({ page, controls, enrollmentAttempts, environmentWrites }) => {
    await page.getByRole('button', { name: /用户账户菜单$/ }).click()
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    controls.secondAccount = true
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
    assert.equal(await page.locator('.thread-entry').count(), 0)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const prompts = page.getByRole('dialog', { name: '常用提示词', exact: true })
    await prompts.getByRole('button', { name: '另一账号收藏', exact: true }).waitFor()
    assert.equal(await prompts.getByRole('button', { name: '账号收藏', exact: true }).count(), 0)
    assert.equal(enrollmentAttempts.length, 0)
    assert.equal(environmentWrites.length, 0)
  })
})

test('registration: public registration does not provision any environment', async () => {
  await withWorkspaceFixture(
    async ({ page, origin, recoveryCode, enrollmentAttempts, environmentWrites }) => {
      await page.goto(origin + '/?register=1')
      await page.getByRole('heading', { name: '注册普通账号', exact: true }).waitFor()
      await page.getByLabel('用户名', { exact: true }).fill('fixture-public')
      await page.getByLabel('新密码', { exact: true }).fill('synthetic-public-password')
      await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-public-password')
      await page.getByRole('button', { name: '创建账号', exact: true }).click()
      await page.getByText('账号已创建。请保存这组单次恢复码，它只显示这一次。').waitFor()
      assert.equal(await page.getByLabel('恢复码', { exact: true }).inputValue(), recoveryCode)
      assert.equal(enrollmentAttempts.length, 0)
      assert.equal(environmentWrites.length, 0)
    },
  )
})

// Delay either the first acknowledgement or the read that reconciles a concurrent add.
for (const scenario of [
  'direct',
  'conflict',
  'management',
  'changed back',
  'composition',
  'cancel',
  'unchanged',
  'same list',
  'different list',
]) {
  test('prompt save applies only to the submitted edit · ' + scenario, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, promptLibraries, sessionRow, commandWrites } = ctx
      const library = promptLibraries[0]
      library.items = []
      const conflict = ['conflict', 'same list', 'different list'].includes(scenario)
      const managed = scenario === 'management'
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const draft = page.getByLabel('会话消息输入')
      if (!managed) {
        await sessionRow('项目 A').click()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await draft.fill('独立的聊天草稿')
      }
      const open = page.getByRole('button', { name: '常用提示词', exact: true })
      await open.click()
      const dialog = page.getByRole('dialog', { name: '常用提示词' })
      if (managed) {
        await dialog.getByText(/管理常用提示词/).waitFor()
        assert.equal(await draft.count(), 0)
      }
      const add = dialog.getByRole('button', { name: /添加常用提示词/ })
      await add.click()
      const editor = dialog.getByLabel('新的常用提示词')
      const submit = dialog.getByRole('button', { name: '添加', exact: true })
      const close = dialog.getByRole('button', { name: '关闭常用提示词' })
      const first = '收藏的第一条'
      const next = '未提交的下一条'
      await editor.fill(first)
      const writes = []
      let release
      const gate = new Promise((resolve) => {
        release = resolve
      })
      let reconcile = false
      await page.route('**/api/v2/prompts', async (route) => {
        const req = route.request()
        if (req.method() === 'PUT') {
          writes.push(req.postDataJSON())
          if (writes.length > 1) return route.fallback()
          library.revision = 1
          library.items = [scenario === 'different list' ? '另一端收藏' : first]
          if (conflict) {
            reconcile = true
            return route.fulfill({ status: 409, json: { detail: '提示词已变化。' } })
          }
        } else if (reconcile) reconcile = false
        else return route.fallback()
        await gate
        await route.fulfill({ json: library })
      })
      const pending = page.waitForRequest(
        (r) => r.url().endsWith('/prompts') && r.method() === (conflict ? 'GET' : 'PUT'),
        { timeout: 6000 },
      )
      try {
        await submit.click()
        await pending
        assert.ok(await submit.isDisabled())
        assert.ok(await editor.isEditable())
        if (scenario === 'cancel') {
          await dialog.getByRole('button', { name: '取消', exact: true }).click()
          await close.click()
          await open.click()
          await close.focus()
        } else if (scenario === 'composition') {
          await editor.focus()
          await editor.dispatchEvent('compositionstart', { data: '拼' })
        } else if (!['unchanged', 'same list'].includes(scenario)) {
          await editor.fill(next)
          if (scenario === 'changed back') await editor.fill(first)
        }
      } finally {
        release()
      }
      await dialog.locator('.template-remove:enabled').waitFor()
      assert.deepEqual(writes, [{ revision: 0, items: [first] }])
      assert.deepEqual(await dialog.locator('.template-choice').allTextContents(), library.items)
      if (['unchanged', 'same list'].includes(scenario)) {
        await dialog.getByText('已添加。', { exact: true }).waitFor()
        assert.equal(await editor.count(), 0)
        assert.ok(await add.evaluate((el) => document.activeElement === el))
      } else if (scenario === 'cancel') {
        assert.equal(await editor.count(), 0)
        assert.ok(await close.evaluate((el) => document.activeElement === el))
        assert.equal(await dialog.getByText('已添加。', { exact: true }).count(), 0)
      } else {
        assert.ok(await editor.isVisible())
        assert.ok(await editor.evaluate((el) => document.activeElement === el))
        assert.equal(
          await editor.inputValue(),
          ['changed back', 'composition'].includes(scenario) ? first : next,
        )
        assert.equal(await dialog.getByText('已添加。', { exact: true }).count(), 0)
        if (scenario === 'different list') await dialog.getByText(/提示词已更新/).waitFor()
        if (scenario === 'composition') assert.ok(await submit.isDisabled())
        if (['direct', 'conflict', 'management'].includes(scenario)) {
          assert.ok(await submit.isEnabled())
          await submit.click()
          await dialog.getByText('已添加。', { exact: true }).waitFor()
          assert.equal(writes.length, 2)
          assert.deepEqual(writes[1], { revision: 1, items: [first, next] })
          assert.deepEqual(library.items, [first, next])
        }
      }
      if (!managed) assert.equal(await draft.inputValue(), '独立的聊天草稿')
      assert.equal(commandWrites.length, 0)
    })
  })
}

test('W15-121 · only the mounted workspace reads prompts on login', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    // Count dispatches even when replacing the loading shell cancels the response.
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
