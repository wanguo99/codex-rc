import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from './fixture-browser.mjs'
import { enrolled, withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { presentQuestions } from './workspace/question-cards.mjs'
import { commonSessionActions, openSessionMenu } from './session-inspection.mjs'

// Characterization of bfc1b09c. Change these expectations when the respective
// fix ships, keeping the request counts and negative assertions below.
const observed = {
  preview: { focus: 'inside', nextStillVisible: false },
  goalKeepsOldError: false,
  settings: { focus: 'inside', stillOpen: false },
  updateKeepsOldSuccess: false,
}

const button = (root, name) => root.getByRole('button', { name, exact: true })
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
const tab = (panel, name) => panel.getByRole('tab', { name, exact: true })
const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const focus = (panel) =>
  panel.evaluate((el) => (el.contains(document.activeElement) ? 'inside' : document.activeElement.tagName))

for (const mobile of [false, true]) {
  const profile = mobile ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {}
  const activate = (item) => (mobile ? item.tap() : item.click())
  const scenario = (title, run, options = {}) =>
    test([title, engine, mobile ? 'phone' : 'desktop'].join(' / '), { timeout: 40000 }, () =>
      withWorkspaceFixture(
        async (ctx) => {
          ctx.page.setDefaultTimeout(8000)
          ctx.updateAttention(false, undefined, false)
          await loginWorkspace(ctx)
          await run(ctx)
        },
        { ...profile, ...options },
      ),
    )
  async function openPanel(page, title) {
    if (mobile) await activate(button(page, '展开导航侧栏'))
    await activate(button(page, title))
    const panel = dialog(page, title)
    await panel.waitFor()
    return panel
  }
  async function openChat({ page, sessionRow }) {
    await activate(sessionRow('项目 A').locator('.thread-row'))
    await page.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
  }

  for (const platform of ['linux', 'windows']) {
    scenario('W05-103 close after dispatch on ' + platform, async ({ page }) => {
      const path = platform === 'linux' ? 'enroll-ssh' : 'enroll-windows-ssh'
      const requests = []
      const release = Promise.withResolvers()
      const confirmationId = 'fixture-confirmation'
      await page.route(
        '**/api/v2/{enrollment-policy,ssh-host-check,enroll-ssh,enroll-windows-ssh}',
        async (route) => {
          const request = route.request()
          const action = new URL(request.url()).pathname.split('/').at(-1)
          requests.push(request.method() + ' ' + action)
          if (action === 'enrollment-policy')
            return route.fulfill({
              json: { selfService: true, firstUseAvailable: true, windowsAvailable: true },
            })
          if (action === 'ssh-host-check')
            return route.fulfill({ json: { confirmationId, fingerprint: 'fixture', sshPlatform: platform } })
          await release.promise
          return route.fulfill({
            status: 201,
            json: enrolled(request.postDataJSON(), 'fixture', true, 'fixture'),
          })
        },
      )
      // Simulate a response already in flight. Observe cancellation while
      // still delivering a late success to exercise the form's stale guard.
      await page.evaluate((path) => {
        const fetch = window.fetch.bind(window)
        window.fetch = async (url, init) => {
          if (url !== '/api/v2/' + path) return fetch(url, init)
          window.enrollmentSignal = init.signal
          const reply = await fetch(url, { ...init, signal: undefined })
          await reply.clone().arrayBuffer()
          window.enrollmentStatus = reply.status
          return reply
        }
      }, path)
      const panel = await openPanel(page, '连接管理')
      const add = button(panel, '添加 Codex 设备')
      await activate(add)
      const form = dialog(page, '新增 SSH 连接')
      const host = form.getByLabel('主机 IP', { exact: true })
      const name = form.getByLabel('SSH 用户名', { exact: true })
      const password = form.getByLabel('SSH 密码', { exact: true })
      await host.fill('192.0.2.40')
      await name.fill('fixture')
      await password.fill('synthetic-only')
      await activate(button(form, '验证并连接'))
      try {
        const [request] = await Promise.all([
          page.waitForRequest('**/api/v2/' + path),
          activate(button(page, '信任并连接')),
        ])
        assert.equal(request.postDataJSON().confirmationId, confirmationId)
        assert.equal(await password.inputValue(), '')
        assert.ok(await host.isDisabled())
        assert.ok(await button(form, '取消').isDisabled())
        assert.equal(await page.evaluate(() => window.enrollmentSignal.aborted), false)
        await activate(button(form, '关闭新增连接'))
        await form.waitFor({ state: 'detached' })
        assert.equal(await page.evaluate(() => window.enrollmentSignal.aborted), true)
        assert.match(await page.locator('.enrollment-notice').innerText(), /已停止等待.*核对结果/)
        await activate(add)
        assert.equal(await name.inputValue(), '')
        await name.fill('next-user')
      } finally {
        release.resolve()
      }
      await page.waitForFunction(() => window.enrollmentStatus === 201)
      await tick(page)
      assert.equal(await name.inputValue(), 'next-user')
      assert.ok(await name.isEnabled())
      assert.equal(await host.inputValue(), '')
      assert.equal(await password.inputValue(), '')
      assert.equal(await page.locator('.enrollment-notice').count(), 0)
      assert.deepEqual(requests, ['GET enrollment-policy', 'POST ssh-host-check', 'POST ' + path])
    })
  }

  scenario('W18-564 Escape after changing the front question', async (ctx) => {
    const { page, windowWrites } = ctx
    await openChat(ctx)
    const questions = ['甲', '乙'].map((id) => ({
      id,
      header: '问题' + id,
      question: '请回答' + id,
      isOther: true,
      options: [{ label: '默认' }],
    }))
    presentQuestions(ctx, questions, false, true)
    const front = page.locator('.interaction-dock')
    const preview = page.locator('.interaction-stack-preview').filter({ hasText: '请回答乙' })
    await preview.waitFor()
    await activate(preview)
    await front.getByText('请回答乙', { exact: true }).waitFor()
    assert.equal(await focus(front), 'inside')
    await page.keyboard.press('Escape')
    await tick(page)
    assert.match(await front.innerText(), /请回答甲/)
    const afterFirst = await focus(front)
    await page.keyboard.press('Escape')
    await tick(page)
    assert.deepEqual({ focus: afterFirst, nextStillVisible: await front.isVisible() }, observed.preview)
    assert.deepEqual(windowWrites, [])
    assert.deepEqual(ctx.interactionWrites, [])
  })

  scenario((mobile ? 'W24-768' : 'W24-767') + ' Escape after saving settings', async ({ page }) => {
    const panel = await openPanel(page, '系统设置')
    const save = button(panel, '保存设置')
    await save.waitFor()
    const release = Promise.withResolvers()
    let puts = 0
    await page.route('**/api/v2/appearance', async (route) => {
      if (route.request().method() === 'PUT') {
        puts++
        await release.promise
      }
      await route.fallback()
    })
    try {
      await Promise.all([
        page.waitForRequest((r) => r.url().endsWith('/appearance') && r.method() === 'PUT'),
        activate(save),
      ])
      assert.ok(await save.isDisabled())
    } finally {
      release.resolve()
    }
    await panel.getByText('已保存', { exact: true }).waitFor()
    await tick(page)
    assert.ok(await save.isEnabled())
    const afterSave = await focus(panel)
    assert.ok(await save.evaluate((el) => el === document.activeElement))
    await page.keyboard.press('Escape')
    await tick(page)
    const stillOpen = await panel.isVisible()
    assert.deepEqual({ focus: afterSave, stillOpen }, observed.settings)
    await panel.waitFor({ state: 'detached' })
    assert.equal(puts, 1)
  })

  scenario(
    (mobile ? 'W24-768' : 'W24-767') + ' delayed rejection recovers focus without stealing user focus',
    async ({ page }) => {
      const panel = await openPanel(page, '系统设置')
      const save = button(panel, '保存设置')
      await save.waitFor()
      const calls = []
      let release
      await page.route('**/api/v2/appearance', async (route) => {
        const method = route.request().method()
        calls.push(method)
        if (method === 'PUT') {
          await release.promise
          return route.fulfill({ status: 422, json: { detail: 'invalid' } })
        }
        await route.fallback()
      })
      for (const switchTab of [false, true]) {
        release = Promise.withResolvers()
        const other = tab(panel, '状态')
        try {
          await Promise.all([
            page.waitForRequest((r) => r.url().endsWith('/appearance') && r.method() === 'PUT'),
            activate(save),
          ])
          assert.ok(await save.isDisabled())
          if (switchTab) {
            await activate(other)
            await other.focus()
          }
        } finally {
          release.resolve()
        }
        await panel.getByRole('alert').waitFor()
        await page.waitForFunction(() => !document.querySelector('.appearance-form button.primary')?.disabled)
        await tick(page)
        const expected = switchTab ? other : save
        assert.ok(await expected.evaluate((el) => document.activeElement === el))
      }
      assert.deepEqual(calls, ['PUT', 'GET', 'PUT', 'GET'])
      await page.keyboard.press('Escape')
      await panel.waitFor({ state: 'detached' })
    },
  )

  scenario(
    (mobile ? 'W24-768' : 'W24-767') + ' unmount during save does not reopen or steal focus',
    async ({ page }) => {
      const panel = await openPanel(page, '系统设置')
      const save = button(panel, '保存设置')
      await save.waitFor()
      const release = Promise.withResolvers()
      let puts = 0
      await page.route('**/api/v2/appearance', async (route) => {
        if (route.request().method() === 'PUT') {
          puts++
          await release.promise
        }
        await route.fallback()
      })
      const response = page.waitForResponse(
        (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
      )
      const target = page.getByPlaceholder(mobile ? '搜索' : '搜索会话、工作目录或消息', { exact: true })
      try {
        await Promise.all([
          page.waitForRequest((r) => r.url().endsWith('/appearance') && r.method() === 'PUT'),
          activate(save),
        ])
        await activate(button(panel, '关闭设置'))
        await panel.waitFor({ state: 'detached' })
        if (!mobile) await page.locator('.list-search-toggle').first().click()
        await target.focus()
      } finally {
        release.resolve()
      }
      assert.equal((await response).status(), 200)
      await tick(page)
      assert.equal(puts, 1)
      assert.equal(await panel.count(), 0)
      assert.ok(await target.evaluate((el) => document.activeElement === el))
    },
  )

  scenario('W19-700 foreground goal recovery after a quiet 403', async (ctx) => {
    const { page, a, versions, writes } = ctx
    await openChat(ctx)
    const release = Promise.withResolvers()
    const base = '**/api/v2/targets/east/threads/shared/details*'
    const reads = []
    await page.route(base, async (route) => {
      const request = route.request()
      const section = new URL(request.url()).searchParams.get('section')
      reads.push([request.method(), section])
      if (reads.length === 2) {
        await release.promise
        return route.fulfill({ status: 403, json: { detail: '模拟目标读取失败' } })
      }
      const first = reads.length === 1
      const goal = {
        status: 'active',
        objective: first ? '原任务目标' : '已复查目标',
        tokensUsed: first ? 31 : 57,
        timeUsedSeconds: 17,
        updatedAt: first ? 1 : 2,
      }
      return route.fulfill({
        json: { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared', thread: a, goal: { goal } },
      })
    })
    const visibility = (state) =>
      page.evaluate((value) => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, value })
        Object.defineProperty(document, 'hidden', { configurable: true, value: value === 'hidden' })
        document.dispatchEvent(new Event('visibilitychange'))
      }, state)
    await activate(button(commonSessionActions(await openSessionMenu(page)), '任务目标'))
    const panel = dialog(page, '任务目标')
    const usage = panel.locator('.progress-body dd').first()
    const error = panel.getByRole('alert').filter({ hasText: '模拟目标读取失败' })
    await panel.getByText('原任务目标', { exact: true }).waitFor()
    assert.equal(await usage.innerText(), '31')
    try {
      await Promise.all([
        page.waitForRequest(base),
        page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored'))),
      ])
      await visibility('hidden')
      assert.equal(await usage.innerText(), '31')
    } finally {
      release.resolve()
    }
    await error.waitFor()
    assert.equal(await usage.count(), 0)
    assert.equal(await panel.getByText('原任务目标', { exact: true }).count(), 0)
    // Remain hidden for longer than TaskProgress's 500 ms refresh timer.
    await page.waitForTimeout(650)
    assert.equal(reads.length, 2)
    await visibility('visible')
    await panel.getByText('已复查目标', { exact: true }).waitFor()
    assert.equal(await usage.innerText(), '57')
    assert.equal(await error.isVisible(), observed.goalKeepsOldError)
    assert.equal(reads.length, 3)
    await Promise.all([page.waitForResponse(base), activate(button(panel, '刷新'))])
    await error.waitFor({ state: 'detached' })
    assert.deepEqual(reads, Array(4).fill(['GET', 'goal']))
    assert.ok(!writes.some((path) => path.endsWith('/goal')))
  })

  const phases = ['permission', 'registration', 'get', 'unsubscribe', 'subscribe']
  for (const hold of phases) {
    scenario('W24-776 leave notifications during ' + hold, async ({ page }) => {
      const requests = []
      await page.route('**/api/v2/notifications', (route) => {
        requests.push(route.request().method())
        return route.fulfill({ json: { enabled: false, bark: false, publicKey: 'AQID' } })
      })
      // Never register a device. Delay each boundary independently and release
      // it only after the view is gone.
      await page.evaluate((hold) => {
        window.steps = []
        const step = async (name) => {
          window.steps.push(name)
          if (name === hold) await new Promise((done) => (window.completeStep = done))
        }
        Object.defineProperty(window, 'Notification', {
          value: {
            permission: 'granted',
            requestPermission: async () => {
              await step('permission')
              return 'granted'
            },
          },
        })
        Object.defineProperty(window, 'PushManager', { value: class {} })
        const pushManager = {
          async getSubscription() {
            await step('get')
            return {
              options: { applicationServerKey: new Uint8Array([3, 2, 1]).buffer },
              async unsubscribe() {
                await step('unsubscribe')
                return true
              },
            }
          },
          async subscribe() {
            await step('subscribe')
            return {
              endpoint: 'https://fixture.invalid/push',
              toJSON() {
                window.steps.push('serialize')
                return { keys: { auth: 'fixture', p256dh: 'fixture' } }
              },
            }
          },
        }
        Object.defineProperty(navigator, 'serviceWorker', {
          value: {
            getRegistration: async () => {
              await step('registration')
              return { active: true, pushManager }
            },
          },
        })
      }, hold)
      const panel = await openPanel(page, '系统设置')
      const enable = button(panel, '开启推送')
      await activate(tab(panel, '通知'))
      await activate(enable)
      const mounted = await enable.elementHandle()
      await page.waitForFunction(() => typeof window.completeStep === 'function')
      await activate(tab(panel, '外观'))
      await enable.waitFor({ state: 'detached' })
      assert.equal(await mounted.evaluate((node) => node.isConnected), false)
      const expected = phases.slice(0, phases.indexOf(hold) + 1)
      assert.deepEqual(await page.evaluate(() => window.steps), expected)
      await page.evaluate(() => window.completeStep())
      await tick(page)
      assert.deepEqual(await page.evaluate(() => window.steps), expected)
      assert.deepEqual(requests, ['GET'])
      await activate(tab(panel, '通知'))
      await enable.waitFor()
      assert.deepEqual(requests, ['GET', 'GET'])
      assert.deepEqual(await page.evaluate(() => window.steps), expected)
    })
  }
  scenario('notifications reject a malformed success and a stub without dispatch', async ({ page }) => {
    let reads = 0
    const writes = []
    await page.route('**/api/v2/notifications', (route) => {
      const request = route.request()
      if (request.method() !== 'GET') writes.push(request.method())
      const stub = ++reads === 1
      return route.fulfill({
        headers: stub ? { 'X-RC-Stub': 'true' } : {},
        json: {
          enabled: stub ? false : 'false',
          bark: false,
          publicKey: 'AQID',
        },
      })
    })
    const panel = await openPanel(page, '系统设置')
    await activate(tab(panel, '通知'))
    const retry = button(panel, '重新读取')
    for (let attempt = 0; attempt < 2; attempt++) {
      await retry.waitFor()
      assert.equal(await button(panel, '开启推送').count(), 0)
      assert.equal(await button(panel, '发送测试通知').count(), 0)
      if (!attempt) await activate(retry)
    }
    assert.equal(reads, 2)
    assert.deepEqual(writes, [])
  })

  scenario('notifications stop transient status retries on close', async ({ page }) => {
    const requests = []
    const path = '**/api/v2/notifications'
    const second = Promise.withResolvers()
    const release = Promise.withResolvers()
    await page.route(path, async (route) => {
      requests.push(route.request().method())
      if (requests.length === 2) {
        second.resolve()
        await release.promise
      }
      return route.fulfill({ status: 503, json: { detail: 'synthetic' } })
    })
    await page.evaluate(() => {
      const read = window.fetch.bind(window)
      window.fetch = (url, init) => {
        if (String(url).endsWith('/notifications')) window.notificationRead = init.signal
        return read(url, init)
      }
    })
    const panel = await openPanel(page, '系统设置')
    const reply = page.waitForResponse(path)
    try {
      await activate(tab(panel, '通知'))
      assert.equal((await reply).status(), 503)
      // The completed GET has already released its listener. Observe the
      // signal of a retry still in flight when its view is dismissed.
      await second.promise
      assert.equal(await page.evaluate(() => window.notificationRead.aborted), false)
      await activate(tab(panel, '外观'))
      await page.waitForFunction(() => window.notificationRead.aborted)
    } finally {
      release.resolve()
    }
    await page.waitForTimeout(800)
    assert.deepEqual(requests, ['GET', 'GET'])
  })

  scenario('W24-447 cancel a superseded notice even if the next lookup fails', async (ctx) => {
    const { page, commandWrites } = ctx
    await openChat(ctx)
    const editor = page.locator('.composer textarea')
    await editor.fill('保留草稿')
    const first = 'p'.repeat(32)
    const next = 'n'.repeat(32)
    const url = (ticket) => '**/notifications/open/' + ticket
    const fired = []
    const held = Promise.withResolvers()
    await page.route(url(first), async (route) => {
      fired.push('first')
      await held.promise
      await route.fulfill({ json: { target: 'west', thread: 'shared' } })
    })
    await page.route(url(next), (route) => {
      fired.push('next')
      return route.fulfill({ status: 404, json: {} })
    })
    const fire = (ticket) =>
      page.evaluate((ticket) => {
        navigator.serviceWorker.dispatchEvent(
          new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
        )
      }, ticket)
    try {
      const started = page.waitForRequest(url(first))
      const cancelled = page.waitForEvent('requestfailed', (r) => r.url().endsWith('/open/' + first))
      await fire(first)
      await started
      const latest = page.waitForResponse(url(next))
      await fire(next)
      assert.equal((await latest).status(), 404)
      assert.equal((await cancelled).method(), 'GET')
    } finally {
      held.resolve()
    }
    await tick(page)
    assert.deepEqual(fired, ['first', 'next'])
    assert.ok(await page.locator('.chat-heading').getByText('项目 A', { exact: true }).isVisible())
    assert.equal(await editor.inputValue(), '保留草稿')
    assert.deepEqual(commandWrites, [])
  })

  scenario(
    'update policy refuses incomplete or contradictory replies',
    async ({ page }) => {
      const panel = await openPanel(page, '系统设置')
      await activate(tab(panel, '更新'))
      const period = panel.getByLabel('版本检测周期')
      const save = button(panel, '保存更新策略')
      const saved = panel.getByText('更新策略已保存', { exact: true })
      await period.selectOption('weekly')
      const sent = []
      await page.route('**/api/v2/admin/updates', async (route) => {
        if (route.request().method() !== 'POST') return route.fallback()
        const body = route.request().postDataJSON()
        sent.push(body)
        const json = {
          ...body.settings,
          state: 'idle',
          managed: true,
          configurable: true,
          source: 'github',
          installable: false,
          operationId: null,
        }
        if (sent.length === 1) delete json.period
        if (sent.length === 2) json.period = 'monthly'
        return route.fulfill({ status: 202, json })
      })
      for (let pass = 1; pass <= 3; pass++) {
        const response = page.waitForResponse('**/api/v2/admin/updates')
        await activate(save)
        await response
        await tick(page)
        assert.equal(sent.length, pass)
        assert.equal(sent[pass - 1].settings.period, 'weekly')
        assert.equal(await saved.isVisible(), pass === 3)
        assert.equal(await period.inputValue(), 'weekly')
        assert.equal(await panel.getByRole('alert').count(), pass < 3 ? 1 : 0)
      }
      assert.equal(new Set(sent.map((s) => s.operationId)).size, 3)
    },
    { updates: [] },
  )
  const updates = []
  scenario(
    'W24-781 policy rejection after a successful save',
    async ({ page }) => {
      const panel = await openPanel(page, '系统设置')
      await activate(tab(panel, '更新'))
      const confirm = panel.getByRole('checkbox', { name: /允许服务器/ })
      const save = button(panel, '保存更新策略')
      const saved = panel.getByText('更新策略已保存', { exact: true })
      await panel.getByLabel('升级操作').selectOption('auto')
      await confirm.check()
      await activate(save)
      await saved.waitFor()
      assert.equal(await confirm.isChecked(), false)
      assert.ok(await save.isDisabled())
      assert.equal(updates.length, 1)
      assert.equal(updates[0].action, 'configure')
      assert.equal(updates[0].settings.revision, null)
      assert.ok(updates[0].operationId)
      assert.ok(updates[0].settings.confirmAutomatic)
      const rejected = []
      await page.route('**/api/v2/admin/updates', (route) => {
        if (route.request().method() !== 'POST') return route.fallback()
        rejected.push(route.request().postDataJSON())
        return route.fulfill({ status: 409, json: { detail: '模拟策略未保存' } })
      })
      await confirm.check()
      await activate(save)
      await panel.getByRole('alert').filter({ hasText: '模拟策略未保存' }).waitFor()
      assert.equal(rejected.length, 1)
      assert.equal(rejected[0].action, 'configure')
      assert.ok(rejected[0].operationId)
      assert.notEqual(rejected[0].operationId, updates[0].operationId)
      assert.deepEqual(rejected[0].settings, updates[0].settings)
      assert.ok(await confirm.isChecked())
      assert.equal(await saved.isVisible(), observed.updateKeepsOldSuccess)
      await panel.getByLabel('版本检测周期').selectOption('weekly')
      await saved.waitFor({ state: 'hidden' })
      assert.equal(await confirm.isChecked(), false)
      assert.equal(updates.length, 1)
    },
    { updates },
  )
}
