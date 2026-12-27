import { test, assert, component, button, field, active } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'

const desktop = { holdVersions: () => true }
const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const more = (p) => button(p, '当前会话更多操作')
const sample = (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('created-1', '示例窗口') })

test('archive adapter is retained, independent of the user-facing batch request', async (t) => {
  const p = await component(t)
  const seen = []
  await p.route('**/api/v2/targets/east/threads/sample/archive', (r) => {
    const req = r.request()
    const body = req.postDataJSON()
    seen.push([req.method(), body])
    return r.fulfill({
      json: {
        operationId: body.operationId,
        threadId: 'sample',
        targetId: 'east',
        action: 'archive',
        reviewed: false,
        state: 'confirmed',
      },
    })
  })
  const [id, receipt] = await p.evaluate(async () => {
    const { bindSessionDevice, bindMutationReadiness } = await import('/src/api.ts')
    bindSessionDevice('fixture-device')
    bindMutationReadiness(() => true)
    const { ApiV2Adapter } = await import('/src/adapters/apiV2.ts')
    let id
    const receipt = await new ApiV2Adapter().submitLifecycle(
      { kind: 'archive', scope: { target: 'east', threadId: 'sample', epoch: 's1' } },
      (v) => {
        id = v
      },
    )
    return [id, receipt]
  })
  // CHECK life-adapter
  assert.deepEqual(seen, [['POST', { operationId: id, connectionEpoch: 's1' }]])
  assert.equal(receipt.state, 'confirmed')
  assert.equal(receipt.id, id)
})

test('creation preserves the name on target change, retries a failed picker and returns focus', () =>
  workbench(async ({ page: p, open, lifecycleWrites }) => {
    await open()
    let count = 0,
      release
    const gate = new Promise((resolve) => {
      release = resolve
    })
    await p.route('**/targets/*/models?*', async (r) => {
      count++
      if (count === 1) {
        await gate
        return r.fulfill({ status: 503, json: { detail: 'fixture' } })
      }
      return r.fulfill({
        json: {
          available: true,
          items: [
            { model: '' },
            { model: 'plain', isDefault: true, supportedReasoningEfforts: [{ reasoningEffort: 'low' }] },
          ],
        },
      })
    })
    const create = button(p, '新建会话')
    await create.click()
    const d = dialog(p, '新建会话'),
      target = field(d, '新建会话连接'),
      close = button(d, '关闭新建会话')
    const name = field(d, '会话名（可选）')
    try {
      // CHECK life-model-load
      await d.getByText('正在读取可用模型…').waitFor()
      assert.equal(await target.inputValue(), 'east')
      await name.fill('🐱'.repeat(120))
      assert.equal(await d.getByRole('alert').count(), 0)
      await close.focus()
      await close.press('Shift+Tab')
      await active(name)
      await name.press('Tab')
      await active(close)
    } finally {
      release()
    }
    // CHECK life-model-retry
    await d.getByText(/模型列表不可用/).waitFor()
    assert.equal(count, 1)
    await button(d, '重试').click()
    const model = field(d, '初始模型'),
      effort = field(d, '推理强度')
    await model.waitFor()
    assert.equal(count, 2)
    assert.equal(await model.locator('option').count(), 2)
    assert.match(await model.textContent(), /plain.*默认/)
    await model.selectOption('plain')
    await effort.selectOption('low')
    await effort.selectOption('')
    // CHECK life-defaults
    assert.equal(await effort.inputValue(), '')
    await model.selectOption('')
    assert.ok(await effort.isDisabled())
    await target.selectOption('')
    await gone(model)
    assert.ok(await button(d, '工作目录').isDisabled())
    await target.selectOption('west')
    await model.waitFor()
    assert.equal(await name.inputValue(), '🐱'.repeat(120))
    assert.equal(await model.inputValue(), '')
    await p.mouse.click(4, 4)
    await gone(d)
    // CHECK life-create-close
    await active(create)
    await create.click()
    await close.press('Escape')
    await gone(d)
    await active(create)
    assert.equal(lifecycleWrites.length, 0)
  }, desktop))

test('unavailable creation model and a rejected create keep the original choice', () =>
  workbench(async ({ page: p }) => {
    await p.route('**/targets/*/models?*', (r) => r.fulfill({ json: { available: false, items: [] } }))
    let attempts = 0
    await p.route('**/targets/west/threads', (r) => {
      if (r.request().method() !== 'POST') return r.fallback()
      attempts++
      return r.fulfill({
        json: {
          action: 'create',
          targetId: 'west',
          threadId: null,
          operationId: r.request().postDataJSON().operationId,
          state: 'rejected',
          reviewed: false,
        },
      })
    })
    await button(p, '新建会话').click()
    const d = dialog(p, '新建会话')
    await field(d, '新建会话连接').selectOption('west')
    await d.getByText(/模型列表不可用/).waitFor()
    await button(d, '工作目录').click()
    const picker = dialog(p, '选择工作目录')
    await picker.getByRole('radio', { name: /west-project/ }).check()
    await button(picker, '选择此目录').click()
    await button(d, '创建会话').click()
    // CHECK life-create-fail
    await d
      .getByRole('alert')
      .filter({ hasText: /后台未执行/ })
      .waitFor()
    assert.equal(attempts, 1)
    assert.ok(await button(d, '创建会话').isEnabled())
  }, desktop))

for (const mobile of [false, true])
  test('menu details, keyboard cycle, positioning and close ' + (mobile ? 'phone' : 'desktop'), () =>
    workbench(
      async ({ page: p, menu, open }) => {
        await open()
        const opener = more(p)
        if (mobile) await opener.tap()
        else await opener.click()
        const fold = menu.locator('.all-actions .menu-expand')
        const last = button(menu, '永久删除')
        await menu.waitFor()
        if (!mobile) await fold.click()
        // CHECK life-menu-toggle
        assert.ok(await last.isVisible())
        if (!mobile) {
          await fold.press('Enter')
          await gone(last)
          await fold.press('Space')
          await last.waitFor()
          await fold.click()
          await gone(last)
        }

        const close = button(menu, '关闭会话管理')
        await close.focus()
        await close.press('Shift+Tab')
        assert.ok(
          await menu.evaluate(
            (el) => el.contains(document.activeElement) && document.activeElement.title !== '关闭会话管理',
          ),
        )
        await p.keyboard.press('Tab')
        await active(close)
        if (!mobile) await p.setViewportSize({ width: 940, height: 554 })
        await tick(p)
        const area = await menu.boundingBox(),
          view = p.viewportSize()
        // CHECK life-place
        assert.ok(
          (mobile
            ? Math.abs(area.width - view.width) <= 1 && Math.abs(area.height - view.height) <= 1
            : area.width <= 360) &&
            area.x >= 0 &&
            area.y >= 0 &&
            area.x + area.width <= view.width + 1 &&
            area.y + area.height <= view.height + 1,
        )
        if (mobile) await close.tap()
        else await p.mouse.click(2, 2)
        await gone(menu)
        await active(opener)
      },
      mobile ? { ...desktop, ...phone } : desktop,
    ),
  )

test('manual clipboard and validation failure avoid opening a terminal', () =>
  workbench(async ({ page: p, menu, open }) => {
    await open()
    await more(p).click()
    await p.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: async () => {
            throw Error()
          },
        },
      })
      document.execCommand = () => false
      window.prompts = []
      window.prompt = (message, value) => window.prompts.push([message, value])
    })
    await button(menu, '复制会话 ID').click()
    await p.waitForFunction(() => window.prompts.length === 1)
    // CHECK life-copy-fallback
    assert.deepEqual(await p.evaluate(() => window.prompts), [['请手动复制会话 ID', 'shared']])
    await p.route('**/targets/east/status', (r) =>
      r.fulfill({
        json: {
          targetId: 'east',
          binding: { targetId: 'east', socketPath: 'windows-default', sshPlatform: 'windows' },
        },
      }),
    )
    await button(menu, '展开全部操作').click()
    await button(menu.locator('.all-actions'), '复制终端恢复命令').click()
    await p.waitForFunction(() => window.prompts.length === 2)
    // CHECK life-copy-windows
    assert.deepEqual(await p.evaluate(() => window.prompts[1]), [
      '请手动复制终端恢复命令',
      'codex resume --remote unix:// shared',
    ])
    await p.route('**/targets/east/status', (r) => r.fulfill({ json: { targetId: 'other' } }))
    await button(menu.locator('.all-actions'), '复制终端恢复命令').click()
    // CHECK life-copy-error
    await menu
      .getByRole('alert')
      .filter({ hasText: /连接已变化/ })
      .waitFor()
    assert.equal(await p.evaluate(() => window.prompts.length), 2)
  }, desktop))

test('rename submit by Enter and shortcut delete cancel, initial safe focus', () =>
  workbench(
    async ({ page: p, sessionRow, lifecycleWrites }) => {
      const entry = sessionRow('示例窗口')
      await entry.locator('.row-more').click()
      await button(entry, '重命名').click()
      const d = dialog(p, '重命名会话'),
        input = field(d, '新名称')
      await input.fill('  ')
      assert.ok(await button(d, '重命名会话').isDisabled())
      await input.fill('  改名后  ')
      await input.press('Enter')
      await gone(d)
      const next = sessionRow('改名后')
      // CHECK life-rename-enter
      await next.waitFor()
      assert.deepEqual(
        lifecycleWrites.map((x) => x.body.name),
        ['改名后'],
      )
      for (const exit of ['cancel', 'escape', 'backdrop', 'close']) {
        await next.locator('.row-more').click()
        await button(next, '删除').click()
        const deletion = dialog(p, '永久删除会话'),
          cancel = button(deletion, '取消'),
          confirm = button(deletion, '确认删除')
        await cancel.waitFor()
        // CHECK life-delete-focus
        await active(cancel)
        const close = deletion.getByTitle('关闭', { exact: true })
        await confirm.focus()
        await confirm.press('Tab')
        await active(close)
        await close.press('Shift+Tab')
        await active(confirm)
        if (exit === 'cancel') await cancel.click()
        if (exit === 'escape') await cancel.press('Escape')
        if (exit === 'backdrop') await p.mouse.click(3, 3)
        if (exit === 'close') await close.click()
        await gone(deletion)
        // CHECK life-delete-close
        assert.equal(lifecycleWrites.length, 1)
      }
    },
    desktop,
    sample,
    { expectedRows: 4 },
  ))
