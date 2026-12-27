import { assert, button, field, focused, shell, test } from '../harness.mjs'
import { gone, phone, swipe, tick, workbench } from '../workbench.mjs'

const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const desk = { holdVersions: () => true }

test('SSH enrollment rejects a zero port, and a pending direct verification traps both Tab directions at close', async (t) => {
  const { page: p, origin } = await shell(t, { user: 'fixture' })
  const requested = []
  const gate = Promise.withResolvers()
  const policy = { selfService: true, firstUseAvailable: true }
  await p.route(
    '**/api/v2/{enrollment-policy,environment-requests,approved-bindings,ssh-host-check}',
    async (r) => {
      const path = new URL(r.request().url()).pathname.split('/').at(-1)
      if (r.request().method() === 'GET')
        return r.fulfill({ json: path === 'enrollment-policy' ? policy : { items: [] } })
      requested.push(path)
      await gate.promise
      await r.fulfill({ status: 400, json: { detail: 'fixture' } })
    },
  )
  try {
    await p.goto(origin)
    await button(p, '连接管理').click()
    await button(dialog(p, '连接管理'), '添加 Codex 设备').click()
    const box = dialog(p, '新增 SSH 连接')
    await field(box, '主机 IP').fill('192.0.2.14')
    await field(box, 'SSH 用户名').fill('fixture')
    await box.locator('summary').click()
    const port = field(box, 'SSH 端口')
    const password = field(box, 'SSH 密码')
    await port.fill('0')
    await password.fill('fixture-local-only')
    await button(box, '验证并连接').click()
    // CHECK review-early-port-underflow
    assert.ok(await focused(port))
    assert.ok(await port.evaluate((input) => input.validity.rangeUnderflow))
    assert.deepEqual(requested, [])
    await port.fill('22')
    await password.fill('fixture-local-only')
    await Promise.all([p.waitForRequest('**/api/v2/ssh-host-check'), button(box, '验证并连接').click()])
    const close = button(box, '关闭新增连接')
    assert.ok(await port.isDisabled())
    assert.ok(await button(box, '取消').isDisabled())
    assert.ok(await close.isEnabled())
    await close.focus()
    await p.keyboard.press('Tab')
    // CHECK review-early-pending-forward
    assert.ok(await focused(close))
    await p.keyboard.press('Shift+Tab')
    // CHECK review-early-pending-back
    assert.ok(await focused(close))
    assert.deepEqual(requested, ['ssh-host-check'])
    await close.click()
    await gone(box)
  } finally {
    gate.resolve()
  }
})

test('phone drawer releases both background regions on tap and on swipe of the scrim', () =>
  workbench(
    async ({ page: p }) => {
      await p.emulateMedia({ reducedMotion: 'reduce' })
      const open = button(p, '展开导航侧栏')
      const drawer = p.locator('.rail-drawer')
      const scrim = p.locator('.rail-scrim')
      const background = () =>
        p
          .locator('.workspace > .sessions,.workspace > .chat')
          .evaluateAll((nodes) => nodes.map((n) => n.inert))
      for (const action of ['tap', 'swipe']) {
        await open.tap()
        await drawer.waitFor()
        // CHECK review-early-drawer-isolation
        assert.deepEqual(await background(), [true, true])
        if (action === 'tap') await scrim.tap({ position: { x: 380, y: 180 } })
        else await swipe(scrim, 345, -180)
        await gone(drawer)
        await tick(p)
        if (action === 'tap') {
          // CHECK review-early-drawer-tap
          assert.deepEqual(await background(), [false, false])
          assert.ok(await focused(open))
        } else {
          // CHECK review-early-drawer-swipe
          assert.deepEqual(await background(), [false, false])
          assert.ok(await focused(open))
        }
      }
    },
    { ...desk, ...phone },
  ))

test('rename and unarchive dialogs cycle at their current last enabled control', () =>
  workbench(
    async ({ page: p, statusFilter, open, menu, lifecycleWrites }) => {
      await statusFilter.selectOption('archived')
      await open('归档窗口')
      const opener = button(p, '当前会话更多操作')
      await opener.click()
      for (const action of ['rename', 'unarchive']) {
        const rename = action === 'rename'
        const title = rename ? '重命名会话' : '恢复归档'
        await button(menu, '展开全部操作').click()
        await button(menu, rename ? '重命名' : '恢复归档').click()
        const box = dialog(p, title)
        const first = box.getByTitle('关闭', { exact: true })
        const last = button(box, title)
        await first.press('Shift+Tab')
        if (rename) {
          // CHECK review-early-rename-back
          assert.ok(await focused(last))
        } else {
          // CHECK review-early-unarchive-back
          assert.ok(await focused(last))
        }
        await p.keyboard.press('Tab')
        if (rename) {
          // CHECK review-early-rename-forward
          assert.ok(await focused(first))
          await field(box, '新名称').fill(' ')
          assert.ok(await last.isDisabled())
          await first.press('Shift+Tab')
          // CHECK review-early-rename-disabled-back
          assert.ok(await focused(button(box, '取消')))
          await p.keyboard.press('Tab')
          // CHECK review-early-rename-disabled-forward
          assert.ok(await focused(first))
        } else {
          // CHECK review-early-unarchive-forward
          assert.ok(await focused(first))
        }
        await first.press('Escape')
        await gone(box)
        await menu.waitFor()
      }
      assert.deepEqual(lifecycleWrites, [])
    },
    desk,
    (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('created-1', '归档窗口'), archived: true }),
  ))

const watchReadSignals = (p) =>
  p.evaluate(() => {
    const original = window.fetch
    window.reviewSignals = []
    window.fetch = (path, options) => {
      if (typeof path === 'string' && /\/threads\/shared\/(?:items\/|history-search$|details$)/.test(path))
        window.reviewSignals.push(options.signal)
      return original(path, options)
    }
  })
const aborted = (p) => p.evaluate(() => window.reviewSignals.map((s) => s.aborted))

async function exitDialog(p, box, buttonLabel, how) {
  if (how === 'button') await button(box, buttonLabel).click()
  else if (how === 'escape') await button(box, buttonLabel).press('Escape')
  else {
    const rect = await box.boundingBox()
    await p.mouse.move(rect.x + 20, rect.y + 16)
    await p.mouse.down()
    await p.mouse.move(3, 3)
    await p.mouse.up()
    await tick(p)
    assert.ok(await box.isVisible())
    assert.ok((await aborted(p)).every((state) => !state))
    await p.mouse.click(3, 3)
  }
  await gone(box)
  await tick(p)
}

for (const how of ['button', 'escape', 'backdrop']) {
  test(
    'leaving history via ' + how + ' aborts the pending preview and next page, and keeps the local query',
    () =>
      workbench(async ({ page: p, menu, open, chat, commandWrites }) => {
        const gate = Promise.withResolvers()
        const queryRoute = '**/targets/east/threads/shared/history-search'
        const previewRoute = '**/targets/east/threads/shared/items/*?*'
        const waitForExit = async (route) => {
          await gate.promise
          await route.fulfill({ status: 400, json: { detail: 'fixture' } })
        }
        await open()
        await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await button(p, '当前会话更多操作').click()
        await button(menu, '展开全部操作').click()
        await button(menu, '查找消息').click()
        const q = field(p, '查找已加载消息')
        const previous = button(p, '搜索更早历史')
        await q.fill('最近消息')
        await previous.click()
        const box = dialog(p, '搜索会话历史')
        await field(box, '历史搜索词').fill('合成摘要')
        const cursors = []
        await p.route(queryRoute, (route) => {
          const { cursor } = route.request().postDataJSON()
          cursors.push(cursor)
          if (cursor) return waitForExit(route)
          return route.fulfill({
            json: {
              matches: [{ turnId: 'earlier', itemId: 'preview', role: 'assistant', excerpt: '合成摘要' }],
              scanned: 1,
              partialCount: 0,
              nextCursor: 'fixture-next',
              limitReached: false,
            },
          })
        })
        await p.route(previewRoute, waitForExit)
        await button(box, '开始搜索').click()
        const next = button(box, '继续搜索更早历史')
        await next.waitFor()
        await watchReadSignals(p)
        try {
          await Promise.all([p.waitForRequest(previewRoute), button(box, '查看原消息').click()])
          await Promise.all([p.waitForRequest(queryRoute), next.click()])
          await button(box, '停止').waitFor()
          assert.deepEqual(await aborted(p), [false, false])
          await exitDialog(p, box, '关闭历史搜索', how)
          if (how === 'button') {
            // CHECK review-early-history-button
            assert.deepEqual(await aborted(p), [true, true])
          } else if (how === 'escape') {
            // CHECK review-early-history-escape
            assert.deepEqual(await aborted(p), [true, true])
          } else {
            // CHECK review-early-history-backdrop
            assert.deepEqual(await aborted(p), [true, true])
          }
          // CHECK review-early-history-local
          assert.ok(await focused(previous))
          assert.equal(await q.inputValue(), '最近消息')
          assert.deepEqual(cursors, [null, 'fixture-next'])
          assert.deepEqual(commandWrites, [])
        } finally {
          gate.resolve()
        }
      }, desk),
  )
  test('closing details via ' + how + ' stops the details read and returns to the current chat', () =>
    workbench(async ({ page: p, menu, open, chat, commandWrites }) => {
      await open()
      const last = chat.getByText('项目 A 最近消息', { exact: true })
      await last.waitFor()
      const trigger = button(p, '当前会话更多操作')
      const box = dialog(p, '会话详情')
      const gate = Promise.withResolvers()
      const endpoint = '**/targets/east/threads/shared/details'
      await p.route(endpoint, async (route) => {
        await gate.promise
        await route.fulfill({ status: 400, json: { detail: 'fixture' } })
      })
      await trigger.click()
      await watchReadSignals(p)
      try {
        await button(menu, '展开全部操作').click()
        await Promise.all([p.waitForRequest(endpoint), button(menu, '会话详情').click()])
        assert.deepEqual(await aborted(p), [false])
        assert.ok(await button(box, '刷新').isDisabled())
        await exitDialog(p, box, '关闭会话详情', how)
        if (how === 'button') {
          // CHECK review-early-details-button
          assert.deepEqual(await aborted(p), [true])
        } else if (how === 'escape') {
          // CHECK review-early-details-escape
          assert.deepEqual(await aborted(p), [true])
        } else {
          // CHECK review-early-details-backdrop
          assert.deepEqual(await aborted(p), [true])
        }
        // CHECK review-early-details-chat
        assert.ok(await focused(trigger))
        assert.ok(await last.isVisible())
        assert.deepEqual(commandWrites, [])
      } finally {
        gate.resolve()
      }
    }, desk),
  )
}

test('opening the desktop account menu holds the rail width and closing the profile keeps the active chat', () =>
  workbench(async ({ page: p, open, chat, sessionRow, input }) => {
    await open()
    const last = chat.getByText('项目 A 最近消息', { exact: true })
    await last.waitFor()
    await input.fill('本页草稿')
    const trigger = button(p, /用户账户菜单$/)
    const rail = p.locator('.tool-rail')
    const menu = p.getByRole('menu', { name: '用户账户菜单' })
    const profile = menu.getByRole('menuitem', { name: '用户资料' })
    const width = () => rail.evaluate((el) => el.getBoundingClientRect().width)
    for (const compact of [false, true]) {
      await trigger.hover()
      await p.locator('.workspace.rail-expanded').waitFor()
      const before = await width()
      await trigger.click()
      await menu.waitFor()
      await p.mouse.move(700, 380)
      await tick(p)
      // CHECK review-early-account-width
      assert.equal(await width(), before)
      assert.ok(await focused(profile))
      await profile.click()
      const box = dialog(p, '用户资料')
      await box.waitFor()
      if (compact) {
        await p.setViewportSize(phone.viewport)
        await p.locator('.workspace.mobile-chat').waitFor()
      }
      await button(box, '关闭用户资料').click()
      await gone(box)
      await tick(p)
      if (compact) {
        // CHECK review-early-account-reader
        assert.ok(await focused(button(p, '返回会话列表')))
      } else {
        // CHECK review-early-account-desktop
        assert.ok(await focused(trigger))
        assert.equal(await sessionRow('项目 A').locator('.thread-row').getAttribute('aria-current'), 'true')
      }
      // CHECK review-early-account-selection
      assert.equal(await menu.count(), 0)
      assert.ok(await last.isVisible())
      assert.equal(await input.inputValue(), '本页草稿')
    }
  }, desk))

test('Escape inside another row closes its quick actions while preserving the active conversation', () =>
  workbench(async ({ page: p, open, chat, sessionRow, preferenceWrites }) => {
    await open()
    const last = chat.getByText('项目 A 最近消息', { exact: true })
    await last.waitFor()
    const other = sessionRow('项目 B')
    const more = other.locator('.row-more')
    const before = preferenceWrites.length
    await more.click()
    assert.equal(await more.getAttribute('aria-expanded'), 'true')
    await button(other, '置顶').press('Escape')
    await tick(p)
    // CHECK review-early-row-escape
    assert.equal(await more.getAttribute('aria-expanded'), 'false')
    assert.equal(await other.locator('.row-quick-actions').count(), 0)
    assert.ok(await focused(more))
    assert.ok(await last.isVisible())
    assert.equal(await other.locator('.thread-row').getAttribute('aria-current'), null)
    assert.equal(preferenceWrites.length, before)
  }, desk))

test('backdrop closes a menu with a copy notice or failure, so neither appears after reopening', () =>
  workbench(async ({ page: p, open, menu }) => {
    await open()
    await p.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', { value: { writeText: async () => {} } })
    })
    await p.route('**/targets/east/status', (r) => r.fulfill({ json: { targetId: 'east', binding: null } }))
    const opener = button(p, '当前会话更多操作')
    await opener.click()
    for (const failure of [false, true]) {
      await button(menu, failure ? '复制终端恢复命令' : '复制会话 ID').click()
      const previous = menu.getByText(failure ? '连接已变化或 Socket 不可用。' : '已复制会话 ID', {
        exact: true,
      })
      await previous.waitFor()
      await p.mouse.click(2, 2)
      await gone(menu)
      await tick(p)
      // CHECK review-early-menu-return
      assert.ok(await focused(opener))
      await opener.click()
      await menu.waitFor()
      if (failure) {
        // CHECK review-early-menu-clear-error
        assert.equal(await previous.count(), 0)
      } else {
        // CHECK review-early-menu-clear-notice
        assert.equal(await previous.count(), 0)
      }
    }
  }, desk))
