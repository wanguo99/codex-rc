import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { swipe } from '../workspace/touch.mjs'

const phone = { viewport: { width: 390, height: 844 }, hasTouch: true }
const button = (root, name) => root.getByRole('button', { name, exact: true })
const editor = (page) => page.getByRole('textbox', { name: '会话消息输入', exact: true })
const field = (page) => page.getByLabel('筛选类型', { exact: true })
const position = (page) => page.evaluate(() => history.state?.codexRcOpenSession)
const frames = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const focused = (locator) =>
  locator.evaluate((el) => el === document.activeElement && !!el.getClientRects().length)
const gone = (locator) => locator.waitFor({ state: 'detached' })
const row = (ctx) => ctx.sessionRow('项目 A').locator('.thread-row')

function workspace(run, options = {}) {
  return withWorkspaceFixture(
    async (ctx) => {
      const errors = []
      ctx.page.setDefaultTimeout(6000)
      ctx.page.on('pageerror', (error) => errors.push(error.name))
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await run(ctx)
      await frames(ctx.page)
      assert.deepEqual(errors, [])
      assert.deepEqual(ctx.commandWrites, [])
      assert.deepEqual(ctx.interactionWrites, [])
      assert.deepEqual(ctx.lifecycleWrites, [])
      assert.deepEqual(ctx.windowWrites, [])
    },
    { ...options, holdVersions: () => true },
  )
}

function coordinates(ctx, target = 'east', threadId = 'shared') {
  return {
    owner: JSON.stringify(['central', 'fixture-device', 'fixture-user', 'fixture-workspace']),
    account: ctx.preferences[target].scope,
    revision: ctx.targets.find((item) => item.id === target).configRevision,
    target,
    threadId,
    epoch: ctx.versions[target].epoch,
    archived: false,
    fullscreen: false,
  }
}

async function open(ctx) {
  const { page } = ctx
  await row(ctx).click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await editor(page).waitFor()
}

async function assertDeviceView(page) {
  assert.equal(await field(page).inputValue(), 'device')
  assert.equal(await page.getByLabel('筛选值', { exact: true }).inputValue(), '')
  assert.equal(await page.locator('.workspace > .sessions').isVisible(), true)
}

test('W07-009 desktop list retains an open chat and resets the filter', () =>
  workspace(async (ctx) => {
    const { page } = ctx
    await ctx.statusFilter.selectOption('loaded')
    assert.equal(await field(page).inputValue(), 'status')
    await open(ctx)
    const before = await position(page)
    assert.deepEqual(before, coordinates(ctx))
    assert.equal(await row(ctx).getAttribute('aria-current'), 'true')
    await button(page, '会话列表').click()
    await assertDeviceView(page)
    assert.equal(await row(ctx).getAttribute('aria-current'), 'true')
    assert.equal(await page.locator('.thread-row[aria-current=true]').count(), 1)
    assert.deepEqual(await position(page), before)
    assert.ok(await editor(page).isVisible())
  }))

for (const mobile of [false, true]) {
  const name = mobile ? 'W07-028 drawer' : 'W07-009 desktop'
  test(name + ' list cancels a pending H080 lookup even when the original row arrives', () =>
    workspace(
      async (ctx) => {
        const { page } = ctx
        await button(page, '加载更多会话 · west').click()
        await ctx.sessionRow('历史项目').locator('.thread-row').click()
        await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
        const saved = coordinates(ctx, 'west', 'older-id')
        assert.deepEqual(await position(page), saved)
        const lookup = (url) =>
          url.pathname === '/api/v2/targets/west/threads' && url.searchParams.get('search') === saved.threadId
        const gate = Promise.withResolvers()
        await page.route(lookup, async (route) => {
          await gate.promise
          await route.fallback()
        })
        const request = page.waitForRequest((item) => lookup(new URL(item.url())))
        try {
          await page.reload()
          assert.equal((await request).method(), 'GET')
          await row(ctx).waitFor()
          await ctx.statusFilter.selectOption('loaded')
          assert.equal(await field(page).inputValue(), 'status')
          assert.deepEqual(await position(page), saved)
          if (mobile) {
            const trigger = button(page, '展开导航侧栏')
            await trigger.tap()
            const drawer = page.locator('.rail-drawer')
            await button(drawer, '会话列表').tap()
            await gone(drawer)
            assert.equal(await focused(trigger), true)
          } else await button(page, '会话列表').click()
          await assertDeviceView(page)
          assert.equal(await position(page), null)
          const response = page.waitForResponse((item) => lookup(new URL(item.url())))
          const offset = ctx.reads.length
          gate.resolve()
          const reply = await response
          assert.equal(reply.status(), 200)
          assert.deepEqual(
            (await reply.json()).threads.map((item) => item.id),
            ['older-id'],
          )
          await frames(page)
          await assertDeviceView(page)
          assert.equal(await position(page), null)
          assert.equal(await page.locator('.thread-row[aria-current=true],.workspace.mobile-chat').count(), 0)
          assert.equal(await page.locator('.chat-heading h2').textContent(), 'Codex RC')
          assert.ok(!ctx.reads.slice(offset).some((path) => path.includes('/threads/older-id/')))
          if (mobile) assert.equal(await focused(button(page, '展开导航侧栏')), true)
        } finally {
          gate.resolve()
        }
      },
      mobile ? phone : {},
    ),
  )
}

test('W07-033 desktop transition removes drawer isolation without stealing row focus', () =>
  workspace(async (ctx) => {
    const { page } = ctx
    await button(page, '展开导航侧栏').tap()
    await page.locator('.rail-drawer .rail-version').waitFor()
    const background = page.locator('.workspace > .sessions,.workspace > .chat')
    assert.deepEqual(await background.evaluateAll((nodes) => nodes.map((node) => node.inert)), [true, true])
    await row(ctx).evaluate((node) => {
      window.focusLog = []
      document.addEventListener('focusin', (event) => {
        window.focusLog.push(event.target === node ? 'row' : 'other')
      })
      const layout = matchMedia('(max-width: 760px)')
      layout.addEventListener(
        'change',
        () => {
          // Focus the existing row as soon as Vue releases the inert background.
          queueMicrotask(() => node.focus())
        },
        { once: true },
      )
    })
    await page.setViewportSize({ width: 1280, height: 800 })
    await gone(page.locator('.rail-drawer'))
    await gone(page.locator('.rail-scrim'))
    await page.locator('.workspace:not(.mobile-layout)').waitFor()
    await frames(page)
    assert.deepEqual(await background.evaluateAll((nodes) => nodes.map((node) => node.inert)), [false, false])
    assert.equal(await focused(row(ctx)), true)
    assert.deepEqual(await page.evaluate(() => window.focusLog), ['row'])
  }, phone))

test('W07-072 blocking only the open-session locator preserves editing and disables refresh restoration', () =>
  workspace(async (ctx) => {
    const { page } = ctx
    await page.evaluate(() => {
      const replace = history.replaceState.bind(history)
      window.blocked = 0
      history.replaceState = (state, ...args) => {
        if (state?.codexRcOpenSession) {
          window.blocked++
          throw new DOMException('Synthetic history restriction', 'SecurityError')
        }
        return replace(state, ...args)
      }
    })
    await open(ctx)
    const input = editor(page)
    await input.fill('不能记住定位')
    await input.press('End')
    await page.keyboard.insertText('仍可继续编辑')
    assert.ok(await input.isEditable())
    assert.equal(await input.inputValue(), '不能记住定位仍可继续编辑')
    assert.equal(await row(ctx).getAttribute('aria-current'), 'true')
    assert.ok(await page.evaluate(() => window.blocked > 0))
    assert.equal((await position(page)) ?? null, null)
    const offset = ctx.reads.length
    await page.reload()
    await row(ctx).waitFor()
    await ctx.sessionRow('项目 B').waitFor()
    await frames(page)
    assert.equal((await position(page)) ?? null, null)
    assert.equal(await page.locator('.thread-row[aria-current=true]').count(), 0)
    assert.equal(await page.locator('.chat-heading h2').textContent(), 'Codex RC')
    assert.equal(await input.isVisible(), false)
    assert.ok(!ctx.reads.slice(offset).some((path) => path.endsWith('/transcript')))
  }))

test('W07-078 fullscreen refresh verifies owner, account, configuration, epoch and duplicate thread ID', () =>
  workspace(async (ctx) => {
    const { page } = ctx
    await open(ctx)
    await button(page, '窗口内全屏').click()
    await page.locator('.workspace.chat-fullscreen').waitFor()
    const expected = { ...coordinates(ctx), fullscreen: true }
    assert.deepEqual(await position(page), expected)
    const offset = ctx.reads.length
    await page.reload()
    await button(page, '退出全屏').waitFor()
    await editor(page).waitFor()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    assert.equal(await page.getByText('项目 B 最近消息', { exact: true }).count(), 0)
    assert.ok(await page.locator('.workspace.chat-fullscreen').isVisible())
    assert.deepEqual(await position(page), expected)
    const transcripts = ctx.reads.slice(offset).filter((path) => path.endsWith('/transcript'))
    assert.ok(transcripts.length > 0)
    assert.deepEqual([...new Set(transcripts)], ['/api/v2/targets/east/threads/shared/transcript'])
  }))

test('W07-086 returning through settings and connections makes the list and editor focusable', () =>
  workspace(async (ctx) => {
    const { page } = ctx
    await open(ctx)
    const areas = page.locator('.workspace > .sessions,.workspace > .chat')
    const isolation = () => areas.evaluateAll((nodes) => nodes.map((node) => node.inert))
    const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
    const connections = page.getByRole('dialog', { name: '连接管理', exact: true })
    await button(page, '系统设置').click()
    await settings.waitFor()
    assert.deepEqual(await isolation(), [true, true])
    await button(page, '连接管理').click()
    await gone(settings)
    await connections.waitFor()
    assert.deepEqual(await isolation(), [true, true])
    await button(page, '会话列表').click()
    await gone(connections)
    await assertDeviceView(page)
    assert.deepEqual(await isolation(), [false, false])
    for (const control of [row(ctx), editor(page)]) {
      await control.focus()
      await frames(page)
      assert.equal(await focused(control), true)
    }
  }))

test('W07-096 a second left swipe keeps the menu, a right swipe returns to the original draft', () =>
  workspace(async (ctx) => {
    const { page, menu } = ctx
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await open(ctx)
    const input = editor(page)
    const draft = '菜单手势前的草稿'
    await input.fill(draft)
    await input.blur()
    const before = await position(page)
    assert.deepEqual(before, coordinates(ctx))
    await button(page, '当前会话更多操作').tap()
    await menu.waitFor()
    for (const [start, distance, visible] of [
      [250, -155, true],
      [90, 165, false],
    ]) {
      await swipe(menu, start, distance)
      await frames(page)
      assert.equal(await menu.isVisible(), visible)
      assert.equal(await page.locator('.chat-heading h2').textContent(), '项目 A')
      assert.equal(await page.locator('textarea[aria-label="会话消息输入"]').inputValue(), draft)
      assert.deepEqual(await position(page), before)
      assert.equal(ctx.commandWrites.length, 0)
      assert.equal(ctx.interactionWrites.length, 0)
    }
    assert.equal(await input.inputValue(), draft)
    assert.ok(await input.isEditable())
  }, phone))

test('W07-426 desktop transcript whitespace preserves the normal chat and draft', () =>
  workspace(async (ctx) => {
    const { page } = ctx
    await open(ctx)
    const input = editor(page)
    const draft = '点击正文外侧留白'
    await input.fill(draft)
    await input.blur()
    const plan = button(page.locator('.chat-header'), '工作计划')
    assert.equal(await plan.getAttribute('aria-expanded'), 'false')
    assert.equal(await page.locator('.interaction-window-stack,.workspace.chat-fullscreen').count(), 0)
    const chat = page.locator('.chat .transcript')
    const blank = { x: 23, y: 20 }
    assert.ok(
      await chat.evaluate((el, { x, y }) => {
        const box = el.getBoundingClientRect()
        const hit = document.elementFromPoint(box.left + x, box.top + y)
        return el.contains(hit) && !hit.closest('.message, button, a, textarea, input')
      }, blank),
    )
    await chat.click({ position: blank })
    await frames(page)
    assert.equal(await plan.getAttribute('aria-expanded'), 'false')
    assert.equal(await page.locator('.interaction-window-stack,.workspace.chat-fullscreen').count(), 0)
    assert.equal(await page.locator('.chat-heading h2').textContent(), '项目 A')
    assert.ok(await input.isVisible())
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(await position(page), coordinates(ctx))
  }))

for (const scenario of [200, 403, 404, 'new epoch']) {
  test('W07-075/077/098/099 first preference and exact history search · ' + scenario, () =>
    workspace(async (ctx) => {
      const { page } = ctx
      const renewed = scenario === 'new epoch'
      const result = renewed ? 200 : scenario
      const heading = page.getByRole('heading', { name: '历史项目', exact: true })
      await button(page, '加载更多会话 · west').click()
      await ctx.sessionRow('历史项目').locator('.thread-row').click()
      await heading.waitFor()
      const saved = coordinates(ctx, 'west', 'older-id')
      await page.waitForFunction((key) => history.state?.codexRcOpenSession?.account === key, saved.account)
      if (renewed) ctx.versions.west.epoch = 'west-restored'
      const lookup = (url) =>
        url.pathname === '/api/v2/targets/west/threads' && url.searchParams.get('search') === saved.threadId
      const prefs = '**/targets/west/preferences*'
      const releasePrefs = Promise.withResolvers()
      const releaseRow = Promise.withResolvers()
      let searches = 0
      await page.route(prefs, async (route) => {
        await releasePrefs.promise
        await route.fallback()
      })
      await page.route(lookup, async (route) => {
        searches++
        await releaseRow.promise
        if (result === 200) await route.fallback()
        else await route.fulfill({ status: result, json: { detail: 'fixture denied' } })
      })
      try {
        const requested = page.waitForRequest((req) => lookup(new URL(req.url())))
        const first = page.waitForResponse((res) => {
          const url = new URL(res.url())
          return url.pathname === '/api/v2/targets/west/threads' && !url.searchParams.get('search')
        })
        await page.reload()
        assert.equal((await first).status(), 200)
        if (renewed) {
          await frames(page)
          assert.equal(searches, 0)
        } else assert.equal((await requested).method(), 'GET')
        const verified = page.waitForResponse(prefs)
        releasePrefs.resolve()
        const snapshot = await verified
        assert.equal((await snapshot.json()).scope, saved.account)
        if (renewed) assert.equal((await requested).method(), 'GET')
        await frames(page)
        assert.deepEqual(await position(page), saved)
        const response = page.waitForResponse((r) => lookup(new URL(r.url())))
        releaseRow.resolve()
        assert.equal((await response).status(), result)
        if (result === 200) {
          await heading.waitFor()
          assert.deepEqual(await position(page), coordinates(ctx, 'west', 'older-id'))
        } else {
          await page.waitForFunction(() => !history.state?.codexRcOpenSession)
          assert.equal(await heading.count(), 0)
        }
        assert.equal(searches, 1)
      } finally {
        releasePrefs.resolve()
        releaseRow.resolve()
      }
    }),
  )
}

test('W07-069/070/071 only the selected locator reacquires account scope after a target revision', () =>
  workspace(async (ctx) => {
    const { page } = ctx
    await open(ctx)
    const prior = coordinates(ctx)
    await page.waitForFunction((key) => history.state?.codexRcOpenSession?.account === key, prior.account)
    assert.deepEqual(await position(page), prior)
    const path = '**/targets/east/preferences*'
    const gate = Promise.withResolvers()
    await page.route(path, async (route) => {
      await gate.promise
      await route.fallback()
    })
    try {
      ctx.targets.find((target) => target.id === prior.target).configRevision++
      const next = coordinates(ctx)
      const requested = page.waitForRequest(path)
      await button(page, '扫描会话').click()
      await requested
      await page.waitForFunction((v) => history.state?.codexRcOpenSession?.revision === v, next.revision)
      assert.deepEqual(await position(page), { ...next, account: null })
      gate.resolve()
      await page.waitForFunction((key) => history.state?.codexRcOpenSession?.account === key, next.account)
      assert.deepEqual(await position(page), next)
      const other = { ...next, threadId: 'unrelated' }
      await page.evaluate(
        (value) => history.replaceState({ ...history.state, codexRcOpenSession: value }, ''),
        other,
      )
      await button(page, '窗口内全屏').click()
      await page.locator('.workspace.chat-fullscreen').waitFor()
      await frames(page)
      assert.deepEqual(await position(page), other)
    } finally {
      gate.resolve()
    }
  }))

for (const menu of ['row', 'account']) {
  test(
    'W07-004/005 W09-061/068/071 a delayed rail collapse must not move the pressed row action · ' + menu,
    () =>
      workspace(async (ctx) => {
        const { page } = ctx
        await open(ctx)
        const first = ctx.sessionRow('项目 A')
        const second = ctx.sessionRow('项目 B')
        const more = second.locator('.row-more')
        const rail = page.getByRole('complementary', { name: '工作台工具', exact: true })
        const expanded = page.locator('.workspace.rail-expanded')
        const prior =
          menu === 'row'
            ? first.locator('.row-quick-actions')
            : page.getByRole('menu', { name: '用户账户菜单' })
        if (menu === 'row') {
          await first.locator('.row-more').click()
          await prior.waitFor()
        }
        await rail.hover({ position: { x: 25, y: 180 } })
        await expanded.waitFor()
        if (menu === 'account') {
          await rail.locator('.account-trigger').click()
          await prior.waitFor()
        }
        const box = await more.boundingBox()
        await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
        await page.mouse.down()
        try {
          await gone(prior)
          // Hold the same mouse button across the normal 220 ms collapse deadline.
          await page.waitForTimeout(300)
          assert.equal((await more.boundingBox()).x, box.x)
          assert.equal(await page.locator('.row-quick-actions').count(), 0)
        } finally {
          await page.mouse.up()
        }
        await second.locator('.row-quick-actions').waitFor()
        await gone(expanded)
        assert.equal(await page.locator('.row-quick-actions').count(), 1)
        assert.equal(await more.getAttribute('aria-expanded'), 'true')
        assert.equal(await row(ctx).getAttribute('aria-current'), 'true')
        assert.equal(await page.locator('.thread-row[aria-current=true]').count(), 1)
        const actions = second.getByRole('group', { name: '会话快捷功能', exact: true })
        const controls = await more.getAttribute('aria-controls')
        assert.ok(controls)
        assert.equal(controls, await actions.getAttribute('id'))
        const action = actions.locator('button:enabled').first()
        await action.focus()
        assert.ok(await focused(action))
        await page.keyboard.press('Escape')
        await gone(actions)
        assert.equal(await more.getAttribute('aria-expanded'), 'false')
        assert.equal(await more.getAttribute('aria-controls'), null)
        assert.ok(await focused(more))
        assert.deepEqual(ctx.sessionOrderWrites, [])
      }),
  )
}
