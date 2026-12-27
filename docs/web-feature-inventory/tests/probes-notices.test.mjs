import { active, assert, button, field, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'
import { openReady, terminal } from './terminal-fixture.mjs'

const notice = async (p, token, target, thread = 'shared') => {
  const ticket = token.repeat(32)
  const path = '/api/v2/notifications/open/' + ticket
  await p.route('**' + path, (route) => route.fulfill({ json: { target, thread } }))
  const seen = p.waitForResponse((r) => r.url().endsWith(path))
  await p.evaluate((ticket) => {
    navigator.serviceWorker.dispatchEvent(
      new MessageEvent('message', {
        data: { type: 'rc-open-notice', ticket },
      }),
    )
  }, ticket)
  await seen
  await tick(p)
}

test('手机抽屉打开时通知切回聊天，侧栏本体隐藏，须轻点残留的遮罩才能继续输入', () =>
  workbench(async ({ page: p, open, input, commandWrites, controls }) => {
    await open()
    await controls.waitForLiveSelection('east', 'shared')
    await input.fill('示例草稿')
    await button(p, '返回会话列表').tap()
    await button(p, '展开导航侧栏').tap()
    const drawer = p.locator('.rail-drawer')
    await drawer.waitFor()
    await controls.waitForLiveSelection(undefined, undefined)
    assert.equal(controls.liveSelection.scope, null)
    await notice(p, 'd', 'east')
    // CHECK probe-notice-under-drawer
    await p.locator('.workspace.mobile-chat').waitFor()
    assert.equal(await drawer.count(), 1)
    assert.equal(await drawer.isVisible(), false)
    assert.ok(await p.locator('main.chat').evaluate((el) => el.inert))
    await controls.waitForLiveSelection('east', 'shared')
    // CHECK probe-notice-drawer-subscription
    assert.equal(controls.liveSelection.scope.threadId, 'shared')
    const overlay = button(p, '关闭导航侧栏')
    assert.ok(await overlay.isVisible())
    await overlay.tap()
    // CHECK probe-notice-release-drawer
    await gone(overlay)
    assert.equal(await drawer.count(), 0)
    assert.equal(await p.locator('main.chat').evaluate((el) => el.inert), false)
    await active(button(p, '返回会话列表'))
    assert.equal(await input.inputValue(), '示例草稿')
    assert.deepEqual(commandWrites, [])
  }, phone))

test('切换通知目标时设置浮层保留未提交选择，新会话在其下方载入', () =>
  workbench(async ({ page: p, open, commandWrites }) => {
    await open()
    await button(p, '系统设置').click()
    const dialog = p.getByRole('dialog', { name: '系统设置', exact: true })
    const choice = field(dialog, '正文宽度百分比')
    await choice.fill('83')
    await notice(p, 'w', 'west')
    await p.locator('.chat-heading').getByText('项目 B', { exact: true }).waitFor()
    // CHECK probe-notice-under-settings
    assert.ok(await dialog.isVisible())
    assert.equal(await choice.inputValue(), '83')
    assert.ok(await p.locator('main.chat').evaluate((el) => el.inert))
    await button(dialog, '关闭设置').click()
    await gone(dialog)
    assert.equal(await p.locator('main.chat').evaluate((el) => el.inert), false)
    assert.deepEqual(commandWrites, [])
  }))

test('打开另一设备上同号会话的通知，不切走原独立终端，临时撤掉恢复会话入口', () =>
  terminal(async (ctx) => {
    const { p, panel, openFrames, binary } = ctx
    await openReady(ctx)
    const resume = button(panel, '恢复会话')
    await resume.waitFor()
    await notice(p, 'w', 'west')
    await p.locator('.chat-heading').getByText('项目 B', { exact: true }).waitFor()
    // CHECK probe-notice-terminal-away
    await gone(resume)
    assert.ok(await panel.isVisible())
    assert.deepEqual(
      openFrames().map((f) => [f.targetId, f.threadId]),
      [['east', 'shared']],
    )
    await notice(p, 'e', 'east')
    await p.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
    // CHECK probe-notice-terminal-return
    await resume.waitFor()
    assert.equal(openFrames().length, 1)
    assert.deepEqual(binary, [])
  }))

test('同一设备切换会话后任务目标窗口保留原会话范围，原工作计划浮窗则自动退出', () =>
  workbench(async ({ page: p, open, a, versions, commandWrites }) => {
    await open()
    const reads = []
    await p.route('**/targets/*/threads/*/details*', (route) => {
      const url = new URL(route.request().url())
      reads.push([url.pathname.split('/').at(-2), url.searchParams.get('section')])
      return route.fulfill({
        json: {
          targetId: 'east',
          epoch: versions.east.epoch,
          threadId: 'shared',
          thread: a,
          children: { items: [] },
          goal: { goal: null },
        },
      })
    })
    await button(p, '当前会话更多操作').click()
    await button(p, '任务目标').click()
    const panel = p.getByRole('dialog', { name: '任务目标', exact: true })
    await button(panel, '创建目标').waitFor()
    await notice(p, 'h', 'east', 'auxiliary-id')
    await p.locator('.chat-heading').getByText('辅助项目', { exact: true }).waitFor()
    // CHECK probe-notice-origin-goal
    assert.ok(await panel.getByText('项目 A', { exact: true }).isVisible())
    const refreshed = p.waitForResponse('**/targets/east/threads/shared/details*')
    await button(panel, '刷新').click()
    await refreshed
    await button(panel, '创建目标').waitFor()
    assert.deepEqual(reads, [
      ['shared', 'goal'],
      ['shared', 'goal'],
    ])
    await button(panel, '关闭任务目标').click()
    await notice(p, 'e', 'east')
    await p.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
    await button(p.locator('.chat-header'), '工作计划').click()
    const plan = p.getByRole('dialog', { name: '工作计划', exact: true })
    await plan.waitFor()
    await notice(p, 'a', 'east', 'auxiliary-id')
    // CHECK probe-notice-plan-dismiss
    await gone(plan)
    assert.equal(await p.locator('.plan-layer').count(), 0)
    assert.deepEqual(commandWrites, [])
  }))

test('首屏同时有旧目标片段和通知票据，先按旧目标定位，票据核对成功后再打开新目标', () =>
  workbench(async ({ page: p, origin, commandWrites }) => {
    const ticket = 'p'.repeat(32)
    const pending = Promise.withResolvers()
    await p.route('**/notifications/open/' + ticket, async (route) => {
      await pending.promise
      await route.fulfill({ json: { target: 'west', thread: 'shared' } })
    })
    try {
      await p.goto(origin + '/?test=both#target=east&thread=auxiliary-id&notice=' + ticket)
      await p.locator('.chat-heading').getByText('辅助项目', { exact: true }).waitFor()
      // CHECK probe-notice-both-before
      assert.equal(new URL(p.url()).hash, '')
    } finally {
      pending.resolve()
    }
    // CHECK probe-notice-both-after
    await p.locator('.chat-heading').getByText('项目 B', { exact: true }).waitFor()
    assert.equal(new URL(p.url()).search, '?test=both')
    assert.deepEqual(commandWrites, [])
  }))

test('新通知核对未通过也会使先前在途票据失效，旧票据迟到不能切走现有会话', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await open()
    await input.fill('保留输入')
    const earlier = 'o'.repeat(32)
    const later = 'n'.repeat(32)
    const pending = Promise.withResolvers()
    const fire = (value) =>
      p.evaluate((ticket) => {
        navigator.serviceWorker.dispatchEvent(
          new MessageEvent('message', {
            data: { type: 'rc-open-notice', ticket },
          }),
        )
      }, value)
    await p.route('**/notifications/open/' + earlier, async (r) => {
      await pending.promise
      await r.fulfill({ json: { target: 'west', thread: 'shared' } })
    })
    await p.route('**/notifications/open/' + later, (r) => r.fulfill({ status: 404, json: {} }))
    const started = p.waitForRequest('**/notifications/open/' + earlier)
    const first = p.waitForResponse('**/notifications/open/' + earlier)
    const second = p.waitForResponse('**/notifications/open/' + later)
    try {
      await fire(earlier)
      await started
      await fire(later)
      assert.equal((await second).status(), 404)
    } finally {
      pending.resolve()
    }
    assert.equal((await first).status(), 200)
    await tick(p)
    // CHECK probe-notice-latest-rejected
    assert.ok(await p.locator('.chat-heading').getByText('项目 A', { exact: true }).isVisible())
    assert.equal(await input.inputValue(), '保留输入')
    assert.deepEqual(commandWrites, [])
  }))
