import { test, assert, button, component, mount, patch, active } from './harness.mjs'
import { workbench, phone, gone, tick, swipe } from './workbench.mjs'

test('rail labels preserve the actual count, current page and principal capabilities', async (t) => {
  const p = await component(t)
  await mount(p, 'ToolRail.vue', {
    drawer: false,
    expanded: false,
    pinned: false,
    mobile: false,
    attentionCount: 100,
    theme: 'dark',
    themePreference: 'system',
  })
  const sessions = button(p, '会话列表 99+')
  assert.equal(await sessions.getAttribute('aria-description'), '100 个待处理会话')
  assert.equal(await sessions.getAttribute('aria-current'), 'page')
  assert.equal(await p.locator('.rail-badge').textContent(), '99+')
  assert.equal(await button(p, '用户管理').count(), 0)
  assert.equal(await p.locator('.rail-label').count(), 0)
  await patch(p, { expanded: true, canManageUsers: true, activePanel: 'users', attentionCount: 0 })
  await p.locator('.rail-label', { hasText: '用户管理' }).waitFor()
  assert.equal(await p.locator('.rail-badge').count(), 0)
  // CHECK nav-rail
  assert.equal(await button(p, '用户管理').getAttribute('aria-current'), 'page')
})

test('hover escape, device view and switching away from a desktop preview', () =>
  workbench(async ({ page: p, statusFilter, open }) => {
    const rail = p.locator('.tool-rail')
    const expanded = p.locator('.workspace.rail-expanded')
    await rail.hover()
    await expanded.waitFor()
    await button(p, '固定侧栏').press('Escape')
    await gone(expanded)
    await p.mouse.move(900, 600)
    await statusFilter.selectOption('loaded')
    await button(p, '会话列表').click()
    assert.equal(await p.getByLabel('筛选类型', { exact: true }).inputValue(), 'device')
    await open()
    await button(p, '当前会话更多操作').click()
    await p.getByRole('dialog', { name: '会话管理' }).waitFor()
    await p.keyboard.press('Escape')
    await rail.hover()
    await expanded.waitFor()
    await p.setViewportSize(phone.viewport)
    await p.locator('.workspace.mobile-layout').waitFor()
    await p.mouse.move(320, 500)
    await p.setViewportSize({ width: 1280, height: 820 })
    await rail.waitFor()
    // CHECK nav-desktop
    assert.equal(await expanded.count(), 0)
  }))

test('keyboard and pointer cancellation never persist a preview width', () =>
  workbench(async ({ page: p }) => {
    const sep = p.getByRole('separator', { name: '调整会话列表宽度' })
    const width = () => sep.getAttribute('aria-valuenow')
    for (const [key, n] of [
      ['Home', 240],
      ['ArrowRight', 252],
      ['ArrowLeft', 240],
      ['End', 480],
      ['ArrowRight', 480],
      ['ArrowLeft', 468],
    ]) {
      await sep.press(key)
      assert.equal(await width(), String(n))
    }
    for (const ev of ['pointercancel', 'lostpointercapture', 'layout']) {
      const { x, y, width: w } = await sep.boundingBox()
      await p.mouse.move(x + w / 2, y + 100)
      await p.mouse.down()
      await p.mouse.move(x + w / 2 - 65, y + 100, { steps: 3 })
      await p.locator('.resizing-list').waitFor()
      assert.notEqual(await width(), '468')
      if (ev === 'layout') await p.setViewportSize(phone.viewport)
      else await sep.dispatchEvent(ev)
      await gone(p.locator('.resizing-list'))
      await p.mouse.up()
      if (ev === 'layout') await p.setViewportSize({ width: 1280, height: 820 })
      // CHECK nav-resize
      assert.equal(await width(), '468')
    }
  }))

test('phone drawer traps focus, accepts a scrim swipe and releases background', () =>
  workbench(async ({ page: p, statusFilter }) => {
    const drawer = p.locator('.rail-drawer')
    const show = async () => {
      await button(p, '展开导航侧栏').click()
      await drawer.waitFor()
    }
    await statusFilter.selectOption('loaded')
    await show()
    assert.deepEqual(
      await p
        .locator('.workspace > .sessions,.workspace > .chat')
        .evaluateAll((els) => els.map((el) => el.inert)),
      [true, true],
    )
    await drawer.locator('.rail-version').press('Shift+Tab')
    await active(drawer.locator('.account-trigger'))
    await p.keyboard.press('Tab')
    await active(drawer.locator('.rail-version'))
    await button(drawer, '会话列表').click()
    await gone(drawer)
    assert.equal(await p.getByLabel('筛选类型', { exact: true }).inputValue(), 'device')
    await show()
    await swipe(p.locator('.rail-scrim'), 345, -180)
    await gone(drawer)
    await active(button(p, '展开导航侧栏'))
    await show()
    await p.setViewportSize({ width: 1280, height: 820 })
    await gone(drawer)
    // CHECK nav-mobile
    assert.equal(await p.locator('.sessions').evaluate((n) => n.inert), false)
  }, phone))

test('phone header distinguishes a fast flick, distance, cancellation and back', () =>
  workbench(async ({ page: p, open, input }) => {
    await p.emulateMedia({ reducedMotion: 'reduce' })
    await open()
    await input.waitFor()
    const head = p.locator('.chat-header')
    const stable = () => gone(p.locator('.workspace[data-swipe]'))
    const menu = p.getByRole('dialog', { name: '会话管理' })
    await swipe(head, 250, -56, 0, 'touchend', 300)
    await stable()
    assert.equal(await menu.count(), 0)
    await swipe(head, 250, -56, 0, 'touchend', 50)
    await menu.waitFor()
    await p.keyboard.press('Escape')
    await gone(menu)
    await swipe(head, 250, -130, 0, 'hold')
    await p.locator('.workspace[data-swipe=menu]').waitFor()
    await p.setViewportSize({ width: 1280, height: 820 })
    await stable()
    // CHECK nav-threshold
    assert.equal(await menu.count(), 0)
    await p.setViewportSize(phone.viewport)
    await p.locator('.workspace.mobile-layout').waitFor()
    await swipe(head, 80, 160)
    await gone(p.locator('.workspace.mobile-chat'))
    // CHECK nav-head
    assert.equal(await p.evaluate(() => history.state?.codexRcOpenSession), null)
  }, phone))

test('fullscreen restores only on an accessible chat and resets the input on return', () =>
  workbench(async ({ page: p, open, input, targets }) => {
    await open()
    await input.waitFor()
    await button(p, '窗口内全屏').click()
    await button(p, '收起输入区').click()
    await gone(input)
    await p.waitForFunction(() => history.state?.codexRcOpenSession?.fullscreen)
    await p.reload()
    await button(p, '退出全屏').waitFor()
    await input.waitFor()
    await p.setViewportSize(phone.viewport)
    await p.locator('.workspace.mobile-layout').waitFor()
    assert.equal(await button(p, '返回会话列表').count(), 0)
    await swipe(p.locator('.chat .transcript'), 70, 170)
    await gone(p.locator('.workspace.chat-fullscreen'))
    await open()
    await input.waitFor()
    await p.setViewportSize({ width: 1280, height: 820 })
    await button(p, '窗口内全屏').click()
    targets[0].manageable = false
    await p.reload()
    await p.locator('.thread-row').first().waitFor()
    await p.waitForFunction(() => !history.state?.codexRcOpenSession)
    // CHECK nav-layout
    assert.equal(await p.locator('.workspace.chat-fullscreen').count(), 0)
  }))

test('full-screen keeps the first visible message when not following', async (t) => {
  const p = await component(t)
  const offsets = await p.evaluate(async () => {
    const { useChatFullscreen } = await import('/src/workspace/chatFullscreen.ts')
    const view = document.createElement('div')
    view.style.cssText = 'height:150px;overflow:auto;overflow-anchor:none'
    view.innerHTML =
      '<div class="message" style="height:62px">one</div><div class="message" style="height:200px">two</div><div style="height:500px"></div>'
    document.body.append(view)
    view.scrollTop = 85
    const { toggleFullscreen } = useChatFullscreen(Vue.ref(view), Vue.ref(false))
    const offset = () => view.children[1].getBoundingClientRect().top - view.getBoundingClientRect().top
    const old = offset()
    toggleFullscreen()
    view.children[0].style.height = '124px'
    await Vue.nextTick()
    return [old, offset(), view.scrollTop]
  })
  // CHECK nav-anchor
  assert.equal(offsets[0], offsets[1])
  assert.equal(offsets[2], 147)
})

test('viewport scheduler releases keyboard geometry after leaving the shell', () =>
  workbench(async ({ page: p }) => {
    await p.waitForFunction(() => document.documentElement.classList.contains('rc-mobile-viewport'))
    await button(p, '展开导航侧栏').click()
    await button(p, /用户账户菜单$/).click()
    await p.getByRole('menuitem', { name: '退出登录' }).click()
    await p.getByRole('heading', { name: '登录工作台' }).waitFor()
    await tick(p)
    // CHECK nav-viewport
    assert.deepEqual(
      await p.evaluate(() =>
        ['--app-top', '--app-height'].map((key) => document.documentElement.style.getPropertyValue(key)),
      ),
      ['', ''],
    )
  }, phone))

test('history keeps only coordinates, rejects another owner and tolerates storage restrictions', async (t) => {
  const p = await component(t)
  const observed = await p.evaluate(async () => {
    const { saveOpenSession, readOpenSession } = await import('/src/workspace/openSessionHistory.ts')
    const user = { principalId: 'owner', workspaceId: 'space', deviceId: 'device' }
    const ref = { target: 'lab', epoch: 'current', threadId: 'alpha', body: 'marker' }
    const layout = { account: 'account', revision: 1, fullscreen: false }
    history.replaceState({ retain: true }, '')
    saveOpenSession(user, ref, false, layout)
    const stored = history.state.codexRcOpenSession
    saveOpenSession(user, ref, false, { account: 'second', revision: 2, fullscreen: true })
    const updated = readOpenSession(user)
    for (const key of Object.keys(user)) {
      saveOpenSession(user, ref, false, layout)
      if (readOpenSession({ ...user, [key]: 'different' }) || history.state.codexRcOpenSession)
        throw new Error(key)
    }
    for (const invalid of [
      { target: '' },
      { threadId: 'x'.repeat(129) },
      { epoch: false },
      { archived: 'true' },
    ]) {
      history.replaceState({ ...history.state, codexRcOpenSession: { ...stored, ...invalid } }, '')
      if (readOpenSession(user) || history.state.codexRcOpenSession) throw new Error('invalid')
    }
    history.replaceState = () => {
      throw new Error('blocked')
    }
    saveOpenSession(user, ref, true, layout)
    return { stored, updated, retain: history.state.retain, blocked: readOpenSession(user) }
  })
  assert.equal(observed.retain, true)
  assert.equal(observed.blocked, null)
  assert.deepEqual(Object.keys(observed.stored).sort(), [
    'account',
    'archived',
    'epoch',
    'fullscreen',
    'owner',
    'revision',
    'target',
    'threadId',
  ])
  // CHECK nav-history
  assert.deepEqual(observed.updated, {
    target: 'lab',
    epoch: 'current',
    threadId: 'alpha',
    account: 'second',
    revision: 2,
    fullscreen: true,
    archived: false,
  })
})

test('refresh finds an older row by original id, then forgets an absent row', () =>
  workbench(async ({ page: p, open, lifecycleWrites }) => {
    await button(p, /加载更多会话/).click()
    await open('历史项目')
    const searched = (id) => p.waitForRequest((r) => new URL(r.url()).searchParams.get('search') === id)
    const first = searched('older-id')
    await p.reload()
    await first
    await p.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
    await p.evaluate(() =>
      history.replaceState(
        {
          ...history.state,
          codexRcOpenSession: { ...history.state.codexRcOpenSession, threadId: 'missing-id' },
        },
        '',
      ),
    )
    const second = searched('missing-id')
    await p.reload()
    await second
    await p.waitForFunction(() => !history.state?.codexRcOpenSession)
    // CHECK nav-later
    assert.equal(lifecycleWrites.length, 0)
  }))

for (const mismatch of ['revision', 'access']) {
  test('stale refresh does not select a different scope: ' + mismatch, () =>
    workbench(async ({ page: p, open, targets, versions, lifecycleWrites }) => {
      await open()
      await p.waitForFunction(() => history.state?.codexRcOpenSession?.account)
      if (mismatch === 'revision') {
        targets[0].configRevision++
        versions.east.epoch = 'new-epoch'
      } else targets[0].manageable = false
      await p.reload()
      await p.locator('.thread-row').first().waitFor()
      await p.waitForFunction(() => !history.state?.codexRcOpenSession)
      assert.equal(await p.locator('.chat-heading h2').textContent(), 'Codex RC')
      // CHECK nav-mismatch
      assert.equal(lifecycleWrites.length, 0)
    }),
  )
}
