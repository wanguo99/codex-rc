import { assert, button, field, shell, test } from '../harness.mjs'
import { gone, phone, swipe, tick, workbench } from '../workbench.mjs'

const identity = '**/api/v2/auth/session'
const invite = '#account=invite&username=example&code=' + 'a'.repeat(36)
const registration = (p) => p.getByRole('heading', { name: '注册普通账号' })
const invitation = (p) => p.getByRole('heading', { name: '接受注册邀请' })
const noWrites = (calls) => calls.every((entry) => entry.startsWith('GET '))

for (const how of ['click', 'online']) {
  for (const flow of ['invite', 'register']) {
    test('first identity lookup fails with ' + flow + ' then recovers by ' + how, async (t) => {
      const { page: p, origin, calls } = await shell(t)
      const isInvite = flow === 'invite'
      const query = '?keep=1' + (isInvite ? '' : '&register=1')
      await p.route(identity, (r) => r.fulfill({ status: 400, json: { detail: 'fixture' } }), { times: 1 })
      await p.goto(origin + '/' + query + (isInvite ? invite : ''))
      const retry = button(p, '重新读取登录状态')
      await retry.waitFor()
      assert.ok(await retry.isEnabled())
      assert.equal(p.url(), origin + '/' + query)
      const [response] = await Promise.all([
        p.waitForResponse(identity),
        how === 'click' ? retry.click() : p.evaluate(() => window.dispatchEvent(new Event('online'))),
      ])
      await p.locator('#login-name').waitFor()
      await tick(p)
      if (how === 'click') {
        // CHECK path-early-remark-retry-button
        assert.equal(response.request().method(), 'GET')
      } else {
        // CHECK path-early-remark-retry-online
        assert.equal(response.request().method(), 'GET')
      }
      assert.equal(p.url(), origin + '/login' + query)
      assert.ok(noWrites(calls))
      if (isInvite) {
        // CHECK path-early-remark-invite-lost
        assert.equal(await invitation(p).count(), 0)
        await p.reload()
        await p.locator('#login-name').waitFor()
        assert.equal(await invitation(p).count(), 0)
      } else {
        // CHECK path-early-remark-register-deferred
        assert.equal(await registration(p).count(), 0)
        await p.reload()
        await registration(p).waitFor()
        assert.equal(p.url(), origin + '/login?keep=1')
      }
      assert.ok(noWrites(calls))
    })
  }
}

test('invite fragment arriving while the first identity lookup is pending waits for a remount', async (t) => {
  const { page: p, origin, calls } = await shell(t)
  const gate = Promise.withResolvers()
  await p.route(identity, async (r) => {
    await gate.promise
    await r.fulfill({ json: { authenticated: false, loginVersion: 'initial', accountTickets: true } })
  })
  try {
    await Promise.all([p.waitForRequest(identity), p.goto(origin)])
    await p.evaluate(
      (fragment) =>
        new Promise((done) => {
          window.addEventListener('hashchange', () => done(true), { once: true })
          location.hash = fragment
        }),
      invite,
    )
  } finally {
    gate.resolve()
  }
  await p.locator('#login-name').waitFor()
  await tick(p)
  // CHECK path-early-remark-invite-arrival
  assert.equal(await p.evaluate((value) => location.hash === value, invite), true)
  assert.equal(await invitation(p).count(), 0)
  await p.reload()
  await invitation(p).waitFor()
  // CHECK path-early-remark-invite-remount
  assert.equal(p.url(), origin + '/login')
  assert.equal(await field(p, '用户名').inputValue(), 'example')
  assert.ok(noWrites(calls))
})

for (const how of ['button', 'escape', 'backdrop']) {
  test('leave a confirmed direct enrollment after dispatch via ' + how, async (t) => {
    const { page: p, origin } = await shell(t, { user: 'fixture' })
    const windows = how === 'escape'
    const platform = windows ? 'windows' : 'linux'
    const destination = windows ? 'enroll-windows-ssh' : 'enroll-ssh'
    const policy = { selfService: true, firstUseAvailable: true, windowsAvailable: true }
    const gate = Promise.withResolvers()
    const finished = Promise.withResolvers()
    const writes = []
    let policyReads = 0
    await p.route(
      '**/api/v2/{approved-bindings,environment-requests,enrollment-policy,ssh-host-check,enroll-ssh,enroll-windows-ssh}',
      async (r) => {
        const req = r.request()
        const path = new URL(req.url()).pathname.split('/').at(-1)
        if (path === 'enrollment-policy') {
          policyReads++
          return r.fulfill({ json: policy })
        }
        if (req.method() === 'GET') return r.fulfill({ json: { items: [] } })
        writes.push(path)
        if (path === 'ssh-host-check')
          return r.fulfill({
            json: { confirmationId: 'fixture', fingerprint: 'fixture', sshPlatform: platform },
          })
        try {
          await gate.promise
          await r.fulfill({ json: { state: 'online', targetId: 'fixture', catalogEmpty: true } })
        } finally {
          finished.resolve()
        }
      },
    )
    await p.goto(origin)
    await button(p, '连接管理').click()
    const panel = p.getByRole('dialog', { name: '连接管理', exact: true })
    const add = button(panel, '添加 Codex 设备')
    const form = p.getByRole('dialog', { name: '新增 SSH 连接', exact: true })
    await add.click()
    await field(form, '主机 IP').fill('192.0.2.40')
    await field(form, 'SSH 用户名').fill('fixture')
    await field(form, 'SSH 密码').fill('fixture-local-only')
    await button(form, '验证并连接').click()
    try {
      const [enrollment] = await Promise.all([
        p.waitForRequest('**/api/v2/' + destination),
        button(p, '信任并连接').click(),
      ])
      // CHECK path-early-remark-enrollment-dispatched
      assert.equal(enrollment.postDataJSON().confirmationId, 'fixture')
      assert.equal(enrollment.method(), 'POST')
      assert.equal(await field(form, 'SSH 密码').inputValue(), '')
      assert.ok(await button(form, '取消').isDisabled())
      const close = button(form, '关闭新增连接')
      if (how === 'button') {
        await close.click()
        await form.waitFor({ state: 'detached' })
        // CHECK path-early-remark-enrollment-close
        assert.ok(await add.isEnabled())
      } else if (how === 'escape') {
        await close.press('Escape')
        await form.waitFor({ state: 'detached' })
        // CHECK path-early-remark-enrollment-escape
        assert.ok(await add.isEnabled())
      } else {
        await p.mouse.click(3, 3)
        await form.waitFor({ state: 'detached' })
        // CHECK path-early-remark-enrollment-backdrop
        assert.ok(await add.isEnabled())
      }
      await add.click()
      await field(form, 'SSH 用户名').fill('next-user')
    } finally {
      gate.resolve()
    }
    await finished.promise
    await tick(p)
    // CHECK path-early-remark-enrollment-stale
    assert.equal(await field(form, 'SSH 用户名').inputValue(), 'next-user')
    assert.equal(await field(form, '主机 IP').inputValue(), '')
    assert.equal(await field(form, 'SSH 密码').inputValue(), '')
    assert.equal(await p.locator('.enrollment-notice').count(), 0)
    assert.equal(policyReads, 1)
    assert.deepEqual(writes, ['ssh-host-check', destination])
  })
}

const compact = { ...phone, holdVersions: () => true }

test('list right swipe with open actions depends on which entry receives the initial pointer', () =>
  workbench(async ({ page: p, sessionRow }) => {
    await p.emulateMedia({ reducedMotion: 'reduce' })
    const drawer = p.locator('.rail-drawer')
    const row = sessionRow('项目 A')
    const other = sessionRow('项目 B')
    const actions = row.locator('.row-quick-actions')
    const start = async (target, same = false) => {
      await row.locator('.row-more').tap()
      await actions.waitFor()
      await target.dispatchEvent('pointerdown', {
        pointerType: 'touch',
        pointerId: 17,
        isPrimary: true,
        button: 0,
      })
      // CHECK path-early-remark-swipe-pointer
      assert.equal(await actions.count(), same ? 1 : 0)
      await swipe(target, 24, 120)
      await gone(actions)
      await tick(p)
    }
    await start(row.locator('.thread-row'), true)
    // CHECK path-early-remark-swipe-row
    assert.equal(await drawer.count(), 0)
    await start(other.locator('.thread-row'))
    await drawer.waitFor()
    // CHECK path-early-remark-swipe-other
    assert.ok(await drawer.isVisible())
    assert.equal(await actions.count(), 0)
    await p.touchscreen.tap(p.viewportSize().width - 4, 180)
    await gone(drawer)
    await start(p.locator('.thread-list'))
    await drawer.waitFor()
    // CHECK path-early-remark-swipe-empty
    assert.ok(await drawer.isVisible())
    assert.equal(await actions.count(), 0)
  }, compact))

test('batch select all requires a selected scope even when a status narrows the list to one device', () =>
  workbench(
    async ({ page: p, statusFilter, deviceFilter, lifecycleWrites }) => {
      const all = button(p, '全选')
      await button(p, '批量管理').click()
      const check = field(p, '选择会话 项目 B')
      await check.waitFor()
      assert.ok(await all.isDisabled())
      await statusFilter.selectOption('error')
      await tick(p)
      assert.deepEqual(await p.locator('.thread-row .session-title-text').allTextContents(), ['项目 B'])
      // CHECK path-early-remark-all-no-scope
      assert.ok(await all.isDisabled())
      assert.ok(await check.isEnabled())
      await check.check()
      assert.ok(await all.isEnabled())
      await button(p, '清空').click()
      assert.ok(await all.isDisabled())
      await deviceFilter.selectOption('west')
      // CHECK path-early-remark-all-device
      assert.ok(await all.isEnabled())
      await all.click()
      assert.ok(await check.isChecked())
      assert.deepEqual(lifecycleWrites, [])
    },
    { holdVersions: () => true },
    ({ b }) => {
      b.status = 'unknown'
    },
  ))

test('browser forward after leaving the mobile picker restores history but not the picker', () =>
  workbench(async ({ page: p, versions, lifecycleWrites }) => {
    let reads = 0
    await p.route('**/targets/west/directories', (r) => {
      reads++
      return r.fulfill({
        json: { targetId: 'west', epoch: versions.west.epoch, paths: ['/fixture/Alpha'], nextCursor: null },
      })
    })
    await button(p, '新建会话').tap()
    const dialog = p.getByRole('dialog', { name: '新建会话', exact: true })
    const picker = p.getByRole('dialog', { name: '选择工作目录', exact: true })
    await field(dialog, '新建会话连接').selectOption('west')
    await button(dialog, '工作目录').tap()
    await picker.getByRole('radio', { name: /Alpha/ }).tap()
    assert.equal(await p.evaluate(() => history.state?.directoryPicker), true)
    await p.goBack()
    await dialog.waitFor()
    // CHECK path-early-remark-picker-back
    assert.equal(await button(dialog, '创建会话').isDisabled(), true)
    await p.goForward()
    await p.waitForFunction(() => history.state?.directoryPicker === true)
    await tick(p)
    // CHECK path-early-remark-picker-forward
    assert.equal(await p.evaluate(() => history.state?.directoryPicker), true)
    assert.equal(await picker.count(), 0)
    assert.ok(await dialog.isVisible())
    assert.ok(await button(dialog, '创建会话').isDisabled())
    assert.equal(reads, 1)
    assert.deepEqual(lifecycleWrites, [])
  }, compact))

test('message search uses only Shift to choose the direction and also handles an Enter key during composition', () =>
  workbench(
    async ({ page: p, open, chat, menu, commandWrites }) => {
      await p.route('**/targets/east/threads/shared/transcript?*', (r) =>
        r.fulfill({
          json: {
            targetId: 'east',
            epoch: 'east-epoch',
            threadId: 'shared',
            nextCursor: null,
            turns: [
              {
                id: 'turn',
                status: 'completed',
                items: [1, 2, 3].map((id) => ({
                  id: String(id),
                  type: 'agentMessage',
                  text: '样例 ' + id,
                })),
              },
            ],
          },
        }),
      )
      await open()
      await chat.getByText('样例 3', { exact: true }).waitFor()
      await button(p, '当前会话更多操作').click()
      await button(menu, '展开全部操作').click()
      await button(menu, '查找消息').click()
      const q = field(p, '查找已加载消息')
      const current = p.locator('.message-search [role="status"]')
      await q.fill('样例')
      assert.equal(await current.innerText(), '3 / 3')
      await q.press('Control+Enter')
      // CHECK path-early-remark-find-control
      assert.equal(await current.innerText(), '1 / 3')
      await q.press('Meta+Enter')
      // CHECK path-early-remark-find-meta
      assert.equal(await current.innerText(), '2 / 3')
      await q.press('Alt+Enter')
      // CHECK path-early-remark-find-alt
      assert.equal(await current.innerText(), '3 / 3')
      await q.press('Control+Shift+Enter')
      // CHECK path-early-remark-find-reverse
      assert.equal(await current.innerText(), '2 / 3')
      const canceled = await q.evaluate((input) => {
        input.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
        const enter = new KeyboardEvent('keydown', {
          key: 'Enter',
          code: 'Enter',
          bubbles: true,
          cancelable: true,
          isComposing: true,
          keyCode: 229,
        })
        input.dispatchEvent(enter)
        input.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
        return enter.defaultPrevented
      })
      // CHECK path-early-remark-find-composing
      assert.equal(canceled, true)
      assert.equal(await current.innerText(), '3 / 3')
      assert.equal(await q.inputValue(), '样例')
      assert.deepEqual(commandWrites, [])
    },
    { holdVersions: () => true },
  ))

test('history reader keeps the previous preview on another item error, and the error until the next scan', () =>
  workbench(
    async ({ page: p, open, menu, commandWrites }) => {
      const scans = []
      const itemIds = []
      await p.route('**/targets/east/threads/shared/history-search', (r) => {
        scans.push(r.request().postDataJSON().query)
        return r.fulfill({
          json: {
            matches: ['first', 'second'].map((itemId) => ({
              turnId: 'turn',
              itemId,
              role: 'assistant',
              excerpt: '样例 ' + itemId,
            })),
            scanned: 2,
            partialCount: 0,
            nextCursor: null,
            limitReached: false,
          },
        })
      })
      await p.route('**/targets/east/threads/shared/items/*?*', (r) => {
        const id = new URL(r.request().url()).pathname.split('/').at(-1)
        itemIds.push(id)
        if (itemIds.length === 2) return r.fulfill({ status: 400, json: { detail: 'fixture' } })
        return r.fulfill({ json: { text: '正文 ' + id, nextOffset: null } })
      })
      await open()
      await button(p, '当前会话更多操作').click()
      await button(menu, '展开全部操作').click()
      await button(menu, '查找消息').click()
      await field(p, '查找已加载消息').fill('样例')
      await button(p, '搜索更早历史').click()
      const dialog = p.getByRole('dialog', { name: '搜索会话历史' })
      const start = button(dialog, '开始搜索')
      const read = button(dialog, '查看原消息')
      const preview = dialog.locator('.history-search-preview pre')
      const error = dialog.locator('.error')
      await start.click()
      await read.first().click()
      await preview.filter({ hasText: '正文 first' }).waitFor()
      await read.last().click()
      await error.waitFor()
      // CHECK path-early-remark-history-prior
      assert.equal(await preview.innerText(), '正文 first')
      assert.deepEqual(itemIds, ['first', 'second'])
      const warning = await error.innerText()
      await read.last().click()
      await preview.filter({ hasText: '正文 second' }).waitFor()
      // CHECK path-early-remark-history-retry
      assert.equal(await error.innerText(), warning)
      assert.deepEqual(itemIds, ['first', 'second', 'second'])
      await button(dialog, '关闭').click()
      await gone(preview)
      // CHECK path-early-remark-history-close
      assert.ok(await error.isVisible())
      assert.equal(await preview.count(), 0)
      await start.click()
      await read.first().waitFor()
      // CHECK path-early-remark-history-new
      assert.equal(await error.count(), 0)
      assert.deepEqual(scans, ['样例', '样例'])
      assert.deepEqual(commandWrites, [])
    },
    { holdVersions: () => true },
  ))
