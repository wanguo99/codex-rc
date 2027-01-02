import { test, assert, button, active } from './harness.mjs'
import { workbench, phone, swipe, tick } from './workbench.mjs'

const desk = { holdVersions: () => true }
const handheld = { ...desk, ...phone }
const pinned = (p) =>
  p.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().endsWith('/preferences'))
const archive = (ctx) =>
  ctx.created.push({ target: 'west', thread: ctx.row('created-1', '归档窗口'), archived: true })
const search = (p) => p.getByRole('textbox', { name: '搜索会话', exact: true })

test('mobile row pin and unpin are distinct from the chat menu and work after a swipe', () =>
  workbench(async ({ page: p, sessionRow, preferences }) => {
    const entry = sessionRow('项目 A')
    for (const selected of [true, false]) {
      await swipe(entry.locator('.thread-row'), 280, -138)
      await Promise.all([pinned(p), button(entry, selected ? '置顶' : '取消置顶').tap()])
      await entry.locator('.row-more[aria-expanded=false]').waitFor()
      // CHECK early-organize-pin
      assert.equal(preferences.east.data.pins.includes('shared'), selected)
      assert.equal(await p.locator('.workspace.mobile-chat').count(), 0)
    }
    await entry.locator('.row-more').tap()
    await sessionRow('项目 B').locator('.row-more').tap()
    // CHECK early-organize-switch
    assert.equal(await entry.locator('.row-more').getAttribute('aria-expanded'), 'false')
    assert.equal(await p.locator('.thread-entry.quick-actions-open').count(), 1)
    await button(p, '批量管理').tap()
    await button(p, '关闭批量管理').tap()
    // CHECK early-organize-batch
    assert.equal(await p.locator('.thread-entry.quick-actions-open').count(), 0)
  }, handheld))

test('mobile archived management menu can change pin independently from row actions', () =>
  workbench(
    async ({ page: p, sessionRow, statusFilter, menu, preferences }) => {
      await statusFilter.selectOption('archived')
      await sessionRow('归档窗口').locator('.thread-row').tap()
      for (const selected of [true, false]) {
        await button(p, '当前会话更多操作').tap()
        await Promise.all([pinned(p), button(menu, selected ? '置顶会话' : '取消置顶').tap()])
        await menu.waitFor({ state: 'hidden' })
        // CHECK early-organize-archive-pin
        assert.equal(preferences.west.data.pins.includes('created-1'), selected)
      }
    },
    handheld,
    archive,
  ))

for (const mobile of [false, true]) {
  test('search archived history and clear it in place ' + (mobile ? 'phone' : 'desktop'), () =>
    workbench(
      async ({ page: p, statusFilter, sessionRow }) => {
        const calls = []
        const activate = (locator) => (mobile ? locator.tap() : locator.click())
        await p.route('**/threads/*/history-search', (r) => {
          const body = r.request().postDataJSON()
          calls.push(body)
          return r.fulfill({
            json: {
              scanned: 1,
              partialCount: 0,
              ...(body.cursor
                ? {
                    matches: [{ turnId: 'turn', itemId: 'item', excerpt: '片段示例' }],
                    nextCursor: 'no-more',
                  }
                : { matches: [], nextCursor: 'older' }),
            },
          })
        })
        await statusFilter.selectOption('archived')
        await sessionRow('归档窗口').waitFor()
        if (!mobile) await button(p, '搜索会话').click()
        const q = search(p)
        await q.fill('  内容 词  ')
        await q.press('Enter')
        await p.getByText('没有匹配的会话').waitFor()
        await activate(button(p, '搜索历史消息'))
        await button(p, '继续搜索').waitFor()
        // CHECK early-organize-archived-search
        assert.deepEqual(calls, [{ query: '内容 词', archived: true, cursor: null, keywords: true }])
        await activate(button(p, '继续搜索'))
        await sessionRow('归档窗口').getByText('消息：片段示例').waitFor()
        // CHECK early-organize-archived-next
        assert.equal(calls[1].cursor, 'older')
        assert.ok(calls[1].archived)
        assert.equal(await button(p, '继续搜索').count(), 0)
        const clear = p.getByTitle('清空搜索', { exact: true })
        await clear.focus()
        await clear.press('Escape')
        await sessionRow('归档窗口').waitFor()
        assert.equal(await statusFilter.inputValue(), 'archived')
        // CHECK early-organize-clear-escape
        if (mobile) assert.equal(await q.inputValue(), '')
        else await active(button(p, '搜索会话'))
        assert.equal(await p.getByText('消息：片段示例').count(), 0)
      },
      mobile ? handheld : desk,
      archive,
    ),
  )
}

test('search eligibility follows the input while the desktop layout retains an active phone query', () =>
  workbench(async ({ page: p, sessionRow }) => {
    const q = search(p)
    await q.fill('项目 A')
    await q.press('Enter')
    await sessionRow('项目 A').waitFor()
    const scan = button(p, '搜索历史消息')
    await scan.waitFor()
    await p.setViewportSize({ width: 1280, height: 800 })
    await button(p, '关闭会话搜索').waitFor()
    // CHECK early-organize-resize
    assert.equal(await q.inputValue(), '项目 A')
    await p.clock.install()
    await p.clock.pauseAt(new Date(Date.now() + 1000))
    await q.fill('项目 B')
    // CHECK early-organize-uncommitted
    assert.equal(await scan.count(), 0)
    await p.clock.fastForward(310)
    await p.clock.resume()
    await sessionRow('项目 B').waitFor()
    await scan.waitFor()
    await p.setViewportSize(phone.viewport)
    await p.getByTitle('清空搜索', { exact: true }).tap()
    // CHECK early-organize-clear-touch
    assert.equal(await q.inputValue(), '')
  }, handheld))

test('row arrows are ignored with the quick actions open and keyboard activation dismisses them', () =>
  workbench(async ({ page: p, sessionRow, preferenceWrites, sessionOrderWrites }) => {
    const entry = sessionRow('项目 A')
    const row = entry.locator('.thread-row')
    const more = entry.locator('.row-more')
    for (const key of ['Enter', 'Space']) {
      await more.click()
      await row.press('ArrowUp')
      await row.press('ArrowDown')
      await tick(p)
      // CHECK early-organize-arrows
      assert.equal(preferenceWrites.length + sessionOrderWrites.length, 0)
      assert.equal(await more.getAttribute('aria-expanded'), 'true')
      await row.press(key)
      // CHECK early-organize-dismiss-key
      assert.equal(await more.getAttribute('aria-expanded'), 'false')
      assert.equal(await row.getAttribute('aria-current'), null)
    }
  }, desk))
