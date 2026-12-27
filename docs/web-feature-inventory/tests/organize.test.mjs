import { test, assert, button, active, component, mount, patch } from './harness.mjs'
import { workbench, phone, gone, tick, swipe } from './workbench.mjs'
const desktop = {}
const sorting = (p) => p.getByLabel('会话排序', { exact: true })
const search = (p) => p.getByRole('textbox', { name: '搜索会话', exact: true })
const untilCount = (p, count) =>
  p.waitForFunction((n) => document.querySelectorAll('.thread-row').length === n, count)
const text = (p) => p.locator('.thread-row .session-title-text').allTextContents()
const fixtureError = (status) => (r) =>
  r.fulfill({ status, json: { detail: 'fixture', code: 'HTTP_' + status } })

test('switching criteria, removing a device and changing sort reset the list correctly', () =>
  workbench(
    async ({ page: p, deviceFilter, statusFilter, targets, assertCompactFilters }) => {
      await assertCompactFilters()
      const rows = p.locator('.thread-list')
      const scrolled = () =>
        rows.evaluate((el) => {
          el.style.cssText = 'height:100px;flex:none'
          el.scrollTop = 18
          return el.scrollTop
        })
      await deviceFilter.selectOption('east')
      assert.ok((await scrolled()) > 0)
      await statusFilter.selectOption('active')
      await untilCount(p, 1)
      assert.deepEqual(await text(p), ['项目 A'])
      await statusFilter.selectOption('error')
      assert.deepEqual(await text(p), ['项目 B'])
      await statusFilter.selectOption('all')
      assert.ok((await scrolled()) > 0)
      await sorting(p).selectOption('title-asc')
      await tick(p)
      assert.equal(await rows.evaluate((el) => el.scrollTop), 0)
      assert.ok((await scrolled()) > 0)
      await deviceFilter.selectOption('east')
      assert.equal(await rows.evaluate((el) => el.scrollTop), 0)
      targets.shift()
      await button(p, '扫描会话').click()
      await untilCount(p, 1)
      // CHECK organize-filters
      assert.equal(await p.getByLabel('筛选值', { exact: true }).inputValue(), '')
      assert.deepEqual(await text(p), ['项目 B'])
    },
    { holdVersions: () => true },
    (ctx) => {
      ctx.a.status = 'active'
      ctx.b.status = 'systemError'
    },
  ))

for (const opts of [desktop, phone]) {
  const mobile = !!opts.hasTouch
  test('search input, debounce and clear for ' + (mobile ? 'phone' : 'desktop'), () =>
    workbench(async ({ page: p }) => {
      const q = search(p)
      if (!mobile) {
        await button(p, '搜索会话').click()
        await active(q)
      }
      assert.equal(await q.getAttribute('maxlength'), '160')
      const auto = p.waitForRequest((r) => new URL(r.url()).searchParams.get('search') === '辅助')
      await q.fill('  辅助  ')
      await auto
      await untilCount(p, 1)
      await p.getByTitle('清空搜索', { exact: true }).click()
      await untilCount(p, 3)
      assert.equal(await q.inputValue(), '')
      await q.fill('范例')
      await q.press('Escape')
      if (!mobile) {
        await active(button(p, '搜索会话'))
        await button(p, '搜索会话').click()
        await button(p, '关闭会话搜索').click()
        await gone(q)
      } else assert.equal(await q.inputValue(), '')
      // CHECK organize-search
      assert.equal(await q.count(), Number(mobile))
    }, opts),
  )

  test(
    'quick actions close on selection, outside, escape, scope and layout ' + (mobile ? 'phone' : 'desktop'),
    () =>
      workbench(async ({ page: p, sessionRow, deviceFilter, statusFilter }) => {
        const row = sessionRow('项目 A')
        const more = row.locator('.row-more')
        const panel = row.locator('.row-quick-actions')
        const show = async () => {
          await more.click()
          await panel.waitFor()
        }
        await show()
        await more.click()
        await gone(panel)
        await show()
        await row.locator('.thread-row').click()
        await gone(panel)
        assert.equal(await row.locator('.thread-row').getAttribute('aria-current'), null)
        await show()
        await button(panel, '置顶').press('Escape')
        await active(more)
        await show()
        await p.locator('.list-heading').click()
        await gone(panel)
        await show()
        await deviceFilter.selectOption('east')
        await gone(panel)
        await show()
        await statusFilter.selectOption('loaded')
        await gone(panel)
        await show()
        if (mobile) {
          await swipe(row.locator('.thread-row'), 70, 170)
          await gone(panel)
          assert.equal(await p.locator('.rail-drawer').count(), 0)
          for (const name of ['勿扰', '取消勿扰']) {
            await show()
            await button(panel, name).tap()
            await row.getByLabel('已勿扰').waitFor({ state: name === '勿扰' ? 'visible' : 'detached' })
          }
          await show()
        }
        await p.setViewportSize(mobile ? { width: 1280, height: 800 } : phone.viewport)
        await gone(panel)
        // CHECK organize-quick
        assert.equal(await panel.count(), 0)
      }, opts),
  )

  test('management pin and mute switches scoped to one thread ' + (mobile ? 'phone' : 'desktop'), () =>
    workbench(async ({ page: p, open, menu, preferences }) => {
      await open()
      const show = () => button(p, '当前会话更多操作').click()
      await show()
      const toggle = menu.getByRole('switch', { name: '会话勿扰' })
      for (const value of [true, false]) {
        await Promise.all([
          p.waitForResponse((r) => r.request().method() === 'PUT' && r.url().endsWith('/appearance')),
          toggle.click(),
        ])
        await tick(p)
        assert.equal(await toggle.isChecked(), value)
      }
      await button(menu, '置顶会话').click()
      await gone(menu)
      await p.locator('.thread-entry.pinned').waitFor({ state: 'attached' })
      assert.deepEqual(preferences.east.data.pins, ['shared'])
      await show()
      await button(menu, '取消置顶').click()
      await p.locator('.thread-entry.pinned').waitFor({ state: 'detached' })
      // CHECK organize-menu
      assert.deepEqual(preferences.east.data.pins, [])
      assert.deepEqual(preferences.west.data.pins, [])
    }, opts),
  )
}

test('all eight sort modes, saved choice and absence of the conditional reset option', () =>
  workbench(
    async ({ page: p, deviceFilter }) => {
      await deviceFilter.selectOption('east')
      const order = sorting(p)
      assert.deepEqual(await order.locator('option').allTextContents(), [
        '最近输入',
        '最早输入',
        '最近消息',
        '最早消息',
        '标题升序',
        '标题降序',
        '目录名称',
        '手动排序',
      ])
      const first = ['项目 A', '辅助项目']
      for (const [value, reverse] of Object.entries({
        recent: false,
        oldest: true,
        'message-recent': true,
        'message-oldest': false,
        'title-asc': true,
        'title-desc': false,
        directory: true,
        manual: true,
      })) {
        await order.selectOption(value)
        // CHECK organize-sort
        assert.deepEqual(await text(p), reverse ? [...first].reverse() : first)
      }
      await p.reload()
      assert.equal(await sorting(p).inputValue(), 'manual')
      await sorting(p).selectOption('recent')
      assert.equal(await sorting(p).inputValue(), 'recent')
    },
    desktop,
    (ctx) => {
      ctx.a.lastMessageAt = 1
      ctx.a2.lastMessageAt = 2
      ctx.a.cwd = 'D:\\one\\item10'
      ctx.a2.cwd = '/work/item2'
      ctx.preferences.east.data.manualOrder = [ctx.a2.id, ctx.a.id]
    },
  ))

test('pin in list without opening chat and archive menu pin are separate controls', () =>
  workbench(
    async ({ page: p, sessionRow, statusFilter, open, menu, preferences }) => {
      const row = sessionRow('项目 A')
      for (const [name, state] of [
        ['置顶', 'attached'],
        ['取消置顶', 'detached'],
      ]) {
        await row.locator('.row-more').click()
        await button(row, name).click()
        await p.locator('.thread-entry.pinned').waitFor({ state })
        // CHECK organize-pin
        assert.equal(await p.locator('.chat-heading h2').textContent(), 'Codex RC')
      }
      await statusFilter.selectOption('archived')
      await open('归档样例')
      for (const name of ['置顶会话', '取消置顶']) {
        await button(p, '当前会话更多操作').click()
        assert.equal(await menu.getByRole('switch', { name: '会话勿扰' }).count(), 0)
        await Promise.all([
          p.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().endsWith('/preferences')),
          button(menu, name).click(),
        ])
        // CHECK organize-archived
        assert.deepEqual(preferences.west.data.pins, name === '置顶会话' ? ['created-1'] : [])
      }
    },
    desktop,
    (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('created-1', '归档样例'), archived: true }),
  ))

test('mute failure keeps old switch and shows a menu, list and transient error', () =>
  workbench(async ({ page: p, open, menu }) => {
    await open()
    await button(p, '当前会话更多操作').click()
    await p.route('**/appearance', (r) =>
      r.request().method() === 'PUT' ? fixtureError(409)(r) : r.fallback(),
    )
    const toggle = menu.getByRole('switch', { name: '会话勿扰' })
    await toggle.click()
    const error = '其他设备已修改设置，请重新打开设置。'
    await menu.getByText(error, { exact: true }).waitFor()
    await p.locator('.thread-list').getByText(error, { exact: true }).waitFor()
    const toast = p.locator('.workspace > .toast')
    await toast.waitFor()
    await gone(toast)
    // CHECK organize-mute-error
    assert.equal(await toggle.isChecked(), false)
  }))

test('native title index, normalized filename, last summary and independent cursors', () =>
  workbench(
    async ({ page: p }) => {
      await button(p, '搜索会话').click()
      const q = search(p)
      const look = async (text, count, title) => {
        await q.fill(text)
        await q.press('Enter')
        await untilCount(p, count)
        if (title) assert.deepEqual(await p.locator('.session-title-text').allTextContents(), [title])
      }
      for (const term of ['Ａ 项', 'ＥＡＳ', 'liary', 'ＦＩＸｔ Proj', 'bRIEF', '辅助 east']) {
        const counts = [1, 2, 1, 3, 1, 0]
        const i = ['Ａ 项', 'ＥＡＳ', 'liary', 'ＦＩＸｔ Proj', 'bRIEF', '辅助 east'].indexOf(term)
        await look(term, counts[i], ['项目 A', null, '辅助项目', null, '辅助项目', null][i])
      }
      const calls = []
      await p.route('**/targets/west/threads?*', async (r) => {
        const u = new URL(r.request().url())
        calls.push([u.searchParams.get('search'), u.searchParams.get('cursor')])
        return r.fulfill({
          json: {
            targetId: 'west',
            epoch: 'west-epoch',
            loadedIds: [],
            loadedComplete: true,
            nextCursor: calls.at(-1)[0] || calls.at(-1)[1] ? null : 'last',
            threads: [],
          },
        })
      })
      await Promise.all([
        p.waitForResponse(
          (r) =>
            new URL(r.url()).searchParams.get('search') === 'longerword' &&
            r.url().includes('/west/threads?'),
        ),
        look('x longerword', 0),
      ])
      await tick(p)
      await button(p, /加载更多会话/).click()
      await gone(button(p, /加载更多会话/))
      // CHECK organize-fields
      assert.deepEqual(
        calls.sort(),
        [
          ['', 'last'],
          ['', null],
          ['longerword', null],
        ].sort(),
      )
    },
    { holdVersions: () => true },
    (ctx) => {
      ctx.a2.lastMessage = { role: 'agent', preview: 'ＢＲＩＥＦ' }
    },
  ))
