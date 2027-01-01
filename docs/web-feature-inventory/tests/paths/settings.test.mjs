import { assert, button, field, test } from '../harness.mjs'
import { gone, phone, tick, workbench } from '../workbench.mjs'

test('保存结果的 2500 毫秒计时器在到期、再编辑和关闭窗口三条路径中分别释放', () =>
  workbench(
    async ({ page }) => {
      const dialog = page.getByRole('dialog', { name: '系统设置', exact: true })
      await button(page, '系统设置').click()
      await dialog.waitFor()
      // Only control the lifetime of the saved indicator. Leave unrelated polling and frames alone.
      await page.evaluate(() => {
        const set = window.setTimeout.bind(window)
        const clear = window.clearTimeout.bind(window)
        const active = new Map()
        const trace = []
        window.setTimeout = (fn, ms, ...args) => {
          if (ms !== 2500) return set(fn, ms, ...args)
          const id = set(() => {}, 60000)
          trace.push(ms)
          active.set(id, () => fn(...args))
          return id
        }
        window.clearTimeout = (id) => {
          if (active.delete(id)) trace.push('cancel')
          clear(id)
        }
        window.savedIndicator = {
          expire() {
            const [callback] = active.values()
            callback()
          },
          state: () => [active.size, trace.slice()],
        }
      })
      const saved = dialog.getByText('已保存', { exact: true })
      const save = async () => {
        await button(dialog, '保存设置').click()
        await saved.waitFor()
      }
      const read = () => page.evaluate(() => window.savedIndicator.state())
      await save()
      // CHECK path-setting-delay
      assert.deepEqual(await read(), [1, [2500]])
      await page.evaluate(() => window.savedIndicator.expire())
      await gone(saved)
      // CHECK path-setting-ended
      assert.deepEqual(await read(), [0, [2500, 'cancel']])
      await save()
      await field(dialog, '正文宽度百分比').fill('66')
      await gone(saved)
      // CHECK path-setting-edited
      assert.deepEqual(await read(), [0, [2500, 'cancel', 2500, 'cancel']])
      await save()
      await dialog.getByRole('tab', { name: '外观' }).press('Escape')
      await gone(dialog)
      await tick(page)
      // CHECK path-setting-unmounted
      assert.deepEqual(await read(), [0, [2500, 'cancel', 2500, 'cancel', 2500, 'cancel']])
    },
    { personal: { revision: 0, settings: null } },
  ))

test('离开通知页不保留未提交的本机输入，重复操作一开始便清掉上次错误', () => {
  const calls = []
  const release = Promise.withResolvers()
  let attempts = 0
  return workbench(
    async ({ page }) => {
      await button(page, '系统设置').click()
      const dialog = page.getByRole('dialog', { name: '系统设置', exact: true })
      const tab = (name) => dialog.getByRole('tab', { name, exact: true })
      const input = field(dialog, 'Bark 设备密钥')
      const add = button(dialog, '启用 Bark')
      const channels = dialog.locator('.channels')
      const status = channels.getByRole('status')
      await tab('通知').click()
      await input.fill('demo-first')
      assert.ok(await add.isEnabled())
      await tab('外观').click()
      await gone(channels)
      await tab('通知').click()
      await input.waitFor()
      // CHECK path-notification-reset
      assert.equal(await input.inputValue(), '')
      assert.ok(await add.isDisabled())
      assert.deepEqual(calls, ['GET', 'GET'])
      await input.fill('demo-retry')
      await add.click()
      await status.waitFor()
      assert.match(await status.innerText(), /操作未确认/)
      await input.fill('demo-only')
      try {
        const changing = page.waitForRequest(
          (r) => r.url().endsWith('/api/v2/notifications') && r.method() === 'PUT',
        )
        await add.click()
        await changing
        await tick(page)
        // CHECK path-notification-busy
        assert.equal(await status.count(), 0)
        assert.ok(await add.isDisabled())
        assert.equal(await input.inputValue(), '')
      } finally {
        release.resolve()
      }
      await button(dialog, '移除 Bark').waitFor()
      assert.deepEqual(calls, ['GET', 'GET', 'PUT', 'PUT'])
      assert.equal(await status.count(), 0)
    },
    {},
    async ({ page }) => {
      await page.route('**/api/v2/notifications', async (route) => {
        const method = route.request().method()
        calls.push(method)
        if (method === 'PUT') {
          if (!attempts++) return route.fulfill({ status: 409, json: {} })
          await release.promise
        }
        return route.fulfill({ json: { enabled: false, bark: method === 'PUT', publicKey: 'BAAA' } })
      })
    },
  )
})

for (const [name, profile] of [
  ['桌面', {}],
  ['手机', phone],
]) {
  test(name + '设置保存按钮禁用后在页面本体按 Esc 和在面板中按 Esc 分开处理', () =>
    workbench(
      async ({ page: p }) => {
        const dialog = p.getByRole('dialog', { name: '系统设置', exact: true })
        if (profile.hasTouch) await button(p, '展开导航侧栏').tap()
        const menu = button(p, '系统设置')
        if (profile.hasTouch) await menu.tap()
        else await menu.click()
        const save = button(dialog, '保存设置')
        await save.waitFor()
        const release = Promise.withResolvers()
        let requests = 0
        await p.route('**/api/v2/appearance', async (route) => {
          if (route.request().method() === 'PUT') {
            requests++
            await release.promise
          }
          await route.fallback()
        })
        try {
          const request = p.waitForRequest((r) => r.url().endsWith('/appearance') && r.method() === 'PUT')
          if (profile.hasTouch) await save.tap()
          else await save.click()
          await request
          await tick(p)
          // CHECK path-setting-busy
          assert.ok(await save.isDisabled())
        } finally {
          release.resolve()
        }
        await dialog.getByText('已保存', { exact: true }).waitFor()
        await tick(p)
        // CHECK path-setting-focus
        assert.equal(await p.evaluate(() => document.activeElement === document.body), true)
        await p.keyboard.press('Escape')
        await tick(p)
        // CHECK path-setting-stay
        assert.ok(await dialog.isVisible())
        assert.ok(await save.isEnabled())
        await dialog.getByRole('tab', { name: '外观', exact: true }).press('Escape')
        await gone(dialog)
        // CHECK path-setting-reenter
        assert.equal(await dialog.count(), 0)
        assert.equal(requests, 1)
      },
      { personal: { revision: 0, settings: null }, ...profile },
    ),
  )
}
