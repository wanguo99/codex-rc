import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { runInNewContext } from 'node:vm'
import { assert, button, component, focused, root, test } from '../harness.mjs'
import { gone, phone, tick, workbench } from '../workbench.mjs'
import { managed, openReady, send, slot, terminal } from '../terminal-fixture.mjs'

test('自动更新策略保存后只重新勾确认框，第二次提交失败时原成功提示仍在', () => {
  const updates = []
  return workbench(
    async ({ page: p }) => {
      await button(p, '系统设置').click()
      const panel = p.getByRole('dialog', { name: '系统设置' })
      await panel.getByRole('tab', { name: '更新' }).click()
      const strategy = panel.getByLabel('升级操作')
      const confirm = panel.getByRole('checkbox', { name: /允许服务器/ })
      const save = button(panel, '保存更新策略')
      const saved = panel.getByText('更新策略已保存', { exact: true })
      await strategy.selectOption('auto')
      await confirm.check()
      await save.click()
      await saved.waitFor()
      assert.equal(await confirm.isChecked(), false)
      assert.ok(await save.isDisabled())
      assert.equal(updates.length, 1)
      const rejected = []
      await p.route('**/api/v2/admin/updates', (r) => {
        if (r.request().method() !== 'POST') return r.fallback()
        rejected.push(r.request().postDataJSON())
        return r.fulfill({ status: 409, json: { detail: '模拟策略未保存' } })
      })
      await confirm.check()
      // CHECK path-remark-confirm-only
      assert.ok(await saved.isVisible())
      assert.ok(await save.isEnabled())
      await save.click()
      const error = panel.getByRole('alert').filter({ hasText: '模拟策略未保存' })
      await error.waitFor()
      // CHECK path-remark-second-save
      assert.deepEqual([await error.isVisible(), await saved.isVisible()], [true, true])
      assert.equal(rejected.length, 1)
      assert.equal(rejected[0].action, 'configure')
      assert.deepEqual(rejected[0].settings, updates[0].settings)
      assert.notEqual(rejected[0].operationId, updates[0].operationId)
      assert.equal(await confirm.isChecked(), true)
      await panel.getByLabel('版本检测周期').selectOption('weekly')
      await gone(saved)
      assert.equal(await confirm.isChecked(), false)
    },
    { updates },
  )
})

test('桌面终端恢复会话时仅把焦点移到聊天输入框，原请求继续并将焦点带回终端', () =>
  terminal(async (ctx) => {
    const { p, panel, binary, text, input } = ctx
    await openReady(ctx)
    const resume = button(panel, '恢复会话')
    const gate = Promise.withResolvers()
    await p.route('**/targets/east/status', async (r) => {
      await gate.promise
      await r.fallback()
    })
    try {
      const pending = p.waitForRequest('**/targets/east/status')
      await resume.click()
      await pending
      await input.focus()
      // CHECK path-remark-resume-away
      assert.ok(await focused(input))
      assert.ok(await resume.isDisabled())
      assert.equal(binary.length, 0)
    } finally {
      gate.resolve()
    }
    await panel.getByRole('button', { name: '恢复会话', disabled: false }).waitFor()
    await tick(p)
    // CHECK path-remark-resume-input
    assert.equal(text(), "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared\r")
    assert.equal(binary.length, 1)
    assert.ok(await focused(panel.locator('.xterm-helper-textarea')))
    assert.equal(await input.inputValue(), '')
  }))

test('面板内核对过程中收起终端，当前通道后到的有效清单仍更新会话菜单', () =>
  terminal(
    async (ctx) => {
      const { panel, p, last, openFrames, messages, closed } = ctx
      await openReady(ctx)
      const summary = p.locator('.terminal-summary')
      await panel.locator('summary').filter({ hasText: '前台空闲' }).waitFor()
      const ws = last()
      const inspect = button(panel, '刷新终端状态')
      await inspect.click()
      await panel.getByText('核对中', { exact: true }).waitFor()
      await button(panel, '收起终端').click()
      await button(p, '当前会话更多操作').click()
      assert.equal(messages.filter((f) => f.type === 'inspect').length, 1)
      send(ws, { type: 'inventory', slots: [slot(1, 'active', 1700000000800)] })
      await summary.filter({ hasText: '运行中' }).waitFor()
      // CHECK path-remark-hidden-inventory
      assert.match(await summary.innerText(), /终端 ×1 · 运行中/)
      assert.equal(closed.includes(ws), false)
      assert.equal(openFrames().length, 1)
      assert.equal(await panel.count(), 0)
    },
    {},
    (ws, frame) => {
      if (frame.type === 'open') managed(ws, 1)
    },
  ))

for (const mobile of [false, true]) {
  test((mobile ? '手机' : '桌面') + '切换管理勿扰会话明细，切换分类后继续保持展开', () => {
    const personal = { revision: 2, settings: { mutedSessions: [{ target: 'east', threadId: 'shared' }] } }
    return workbench(
      async ({ page: p }) => {
        const activate = (entry) => (mobile ? entry.tap() : entry.click())
        if (mobile) await button(p, '展开导航侧栏').tap()
        await activate(button(p, '系统设置'))
        const panel = p.getByRole('dialog', { name: '系统设置' })
        const tab = (name) => activate(panel.getByRole('tab', { name }))
        await tab('交互')
        const details = panel.locator('details').filter({ hasText: '管理勿扰会话' })
        const summary = details.locator('summary')
        const remove = button(details, '取消勿扰')
        const state = async () => [await details.evaluate((el) => el.open), await remove.isVisible()]
        await activate(summary)
        if (mobile) {
          // CHECK path-remark-mutes-touch-open
          assert.deepEqual(await state(), [true, true])
        } else {
          // CHECK path-remark-mutes-click-open
          assert.deepEqual(await state(), [true, true])
        }
        await tab('外观')
        await gone(summary)
        await tab('交互')
        // CHECK path-remark-mutes-tabs
        assert.deepEqual(await state(), [true, true])
        await activate(summary)
        if (mobile) {
          // CHECK path-remark-mutes-touch-close
          assert.deepEqual(await state(), [false, false])
        } else {
          // CHECK path-remark-mutes-click-close
          assert.deepEqual(await state(), [false, false])
          await summary.press('Enter')
          // CHECK path-remark-mutes-enter-open
          assert.deepEqual(await state(), [true, true])
          await summary.press('Space')
          // CHECK path-remark-mutes-space-close
          assert.deepEqual(await state(), [false, false])
          await summary.press('Space')
          // CHECK path-remark-mutes-space-open
          assert.deepEqual(await state(), [true, true])
          await summary.press('Enter')
          // CHECK path-remark-mutes-enter-close
          assert.deepEqual(await state(), [false, false])
        }
        assert.equal(await summary.innerText(), '管理勿扰会话（1）')
        assert.equal(personal.revision, 2)
      },
      { ...(mobile ? phone : {}), personal },
    )
  })
}

test('请求出错时区分缺少说明、空字符串和无法解析正文的 401', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('fixture-page')
    let expired = 0
    window.addEventListener(api.AUTH_EXPIRED, () => expired++)
    const results = []
    for (const [status, raw] of [
      [409, '{}'],
      [409, '{"detail":""}'],
      [401, 'not-json'],
      [401, '{"detail":"expired"}'],
    ]) {
      window.fetch = async () => new Response(raw, { status })
      try {
        await api.request('/api/v2/targets/east/status', undefined, 'GET', undefined, false)
      } catch (e) {
        results.push([e.status, e.message, expired])
      }
    }
    return results
  })
  // CHECK path-remark-empty-detail
  assert.deepEqual(results.slice(0, 2), [
    [409, '请求失败', 0],
    [409, '', 0],
  ])
  // CHECK path-remark-invalid-detail
  assert.deepEqual(results.slice(2), [
    [401, '响应无效，请刷新核对。', 0],
    [401, 'expired', 1],
  ])
})

// These are isolated Notification API doubles. No browser or real device is registered.
const noticeFixture = async (t, replacing) => {
  const p = await component(t)
  const writes = []
  await p.route('**/api/v2/notifications', (r) => {
    if (r.request().method() === 'GET')
      return r.fulfill({ json: { enabled: false, bark: false, publicKey: 'AQID' } })
    writes.push([r.request().method(), r.request().postDataJSON()])
    return r.fulfill({ status: 422, json: { detail: '模拟订阅参数缺失' } })
  })
  await p.evaluate(async (replacing) => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('fixture-page')
    api.bindMutationReadiness(() => true)
    window.steps = []
    window.hold = Promise.withResolvers()
    Object.defineProperty(window, 'Notification', {
      value: { permission: 'granted', requestPermission: async () => 'granted' },
    })
    Object.defineProperty(window, 'PushManager', { value: class {} })
    const manager = {
      async getSubscription() {
        if (!replacing) return null
        return {
          options: { applicationServerKey: new Uint8Array([3, 2, 1]).buffer },
          async unsubscribe() {
            window.steps.push('unsubscribe')
            await window.hold.promise
            return true
          },
        }
      },
      async subscribe() {
        window.steps.push('subscribe')
        return {
          endpoint: 'https://fixture.invalid/subscription',
          toJSON() {
            window.steps.push('serialize')
            return { keys: replacing ? { auth: 'fixture', p256dh: 'fixture' } : { auth: 'fixture' } }
          },
        }
      },
    }
    Object.defineProperty(navigator, 'serviceWorker', {
      value: { getRegistration: async () => ({ active: true, pushManager: manager }) },
    })
    await window.mount('NotificationPanel.vue')
  }, replacing)
  await button(p, '开启推送').click()
  return { p, writes }
}

test('旧本机订阅注销期间关闭通知页，浏览器仍发起新订阅但不登记服务器配置', async (t) => {
  const { p, writes } = await noticeFixture(t, true)
  await p.waitForFunction(() => window.steps.includes('unsubscribe'))
  await p.evaluate(() => {
    window.mountedApp.unmount()
    window.hold.resolve()
  })
  await p.waitForFunction(() => window.steps.includes('serialize'))
  await tick(p)
  // CHECK path-remark-after-unsubscribe
  assert.deepEqual(await p.evaluate(() => window.steps), ['unsubscribe', 'subscribe', 'serialize'])
  // CHECK path-remark-unmounted-skip
  assert.deepEqual(writes, [])
})

test('订阅序列化含 keys 对象但缺一项时仍交服务器校验，服务拒绝后不显示已开启', async (t) => {
  const { p, writes } = await noticeFixture(t, false)
  await p.getByRole('status').filter({ hasText: '操作未确认' }).waitFor()
  // CHECK path-remark-partial-keys
  assert.deepEqual(writes, [
    [
      'PUT',
      { subscription: { endpoint: 'https://fixture.invalid/subscription', keys: { auth: 'fixture' } } },
    ],
  ])
  assert.ok(await button(p, '开启推送').isEnabled())
  assert.equal(await button(p, '关闭推送').count(), 0)
})

test('通知窗口聚焦成功但转交消息同步报错时继续枚举，均失败时才打开新窗口', async () => {
  const code = readFileSync(join(root, 'public/sw.js'), 'utf8')
  const origin = 'https://fixture.invalid'
  const ticket = 't'.repeat(32)
  const calls = [],
    jobs = []
  const handlers = {}
  const clients = [1, 2].map((id) => ({
    url: origin + '/',
    async focus() {
      calls.push('focus' + id)
    },
    postMessage(msg) {
      calls.push('post' + id)
      if (id === 1 || rejectBoth) throw new Error('closed')
      calls.push([msg.type, msg.ticket])
    },
  }))
  let rejectBoth = false
  const self = {
    registration: { scope: origin + '/' },
    clients: { matchAll: async () => clients, openWindow: async (url) => calls.push(['open', url]) },
    addEventListener(name, fn) {
      handlers[name] = fn
    },
  }
  runInNewContext(code, { URL, self })
  const click = async () => {
    handlers.notificationclick({
      notification: { data: { ticket }, close() {} },
      waitUntil: (job) => jobs.push(job),
    })
    await Promise.all(jobs.splice(0))
    return calls.splice(0)
  }
  const prefix = ['focus1', 'post1', 'focus2', 'post2']
  // CHECK path-remark-post-next
  assert.deepEqual(await click(), [...prefix, ['rc-open-notice', ticket]])
  rejectBoth = true
  // CHECK path-remark-post-open
  assert.deepEqual(await click(), [...prefix, ['open', origin + '/#notice=' + ticket]])
})
