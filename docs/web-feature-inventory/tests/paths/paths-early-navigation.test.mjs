import { assert, button, focused, test } from '../harness.mjs'
import { gone, phone, swipe, tick, workbench } from '../workbench.mjs'

const compact = { ...phone, holdVersions: () => true }
const current = (p) => p.evaluate(() => history.state?.codexRcOpenSession)
const closeDrawer = async (p) => {
  await p.touchscreen.tap(p.viewportSize().width - 4, 180)
  await gone(p.locator('.rail-drawer'))
}

test('a right swipe on empty list space or a row uses the lower of 22 percent and 90px', () =>
  workbench(async ({ page: p, sessionRow }) => {
    await p.emulateMedia({ reducedMotion: 'reduce' })
    const drawer = p.locator('.rail-drawer')
    for (const [width, minimum] of [
      [390, 86],
      [460, 90],
    ]) {
      await p.setViewportSize({ width, height: 800 })
      const row = sessionRow('项目 A').locator('.thread-row')
      for (const target of [p.locator('.thread-list'), row]) {
        await swipe(target, 24, minimum - 1)
        await tick(p)
        // CHECK path-early-nav-below
        assert.equal(await drawer.count(), 0)
        await swipe(target, 24, minimum)
        await drawer.waitFor()
        await tick(p)
        // CHECK path-early-nav-threshold
        assert.ok(await focused(drawer.locator('.rail-version')))
        assert.equal(await p.locator('.workspace.mobile-chat').count(), 0)
        await closeDrawer(p)
      }
    }
  }, compact))

test('moving a second finger cancels the preview and a committed header swipe preserves the draft and selected row', () =>
  workbench(async ({ page: p, open, input, menu, chat, commandWrites }) => {
    await p.emulateMedia({ reducedMotion: 'reduce' })
    await open()
    await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await input.fill('未发送的本页输入')
    await input.blur()
    await p.waitForFunction(() => history.state?.codexRcOpenSession?.account)
    const prior = await current(p)
    const header = p.locator('.chat-header')
    const frame = p.locator('.workspace[data-swipe]')
    await swipe(header, 240, -170, 0, 'hold')
    await frame.waitFor()
    await header.evaluate((el) => {
      const event = new Event('touchmove', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'touches', { value: [{ identifier: 8 }, { identifier: 10 }] })
      el.dispatchEvent(event)
    })
    await gone(frame)
    // CHECK path-early-nav-two
    assert.equal(await p.locator('.session-menu-scrim').count(), 0)
    assert.deepEqual(await current(p), prior)
    assert.equal(await input.inputValue(), '未发送的本页输入')
    await swipe(header, 240, -160)
    await menu.waitFor()
    // CHECK path-early-nav-header
    assert.equal(await menu.locator('.menu-context h2').innerText(), '项目 A')
    assert.deepEqual(await current(p), prior)
    await swipe(menu, 90, 180)
    await gone(menu)
    assert.equal(await input.inputValue(), '未发送的本页输入')
    await swipe(chat, 80, 180, 0, 'hold')
    await frame.waitFor()
    // CHECK path-early-nav-preview
    assert.equal(await frame.getAttribute('data-swipe'), 'back')
    assert.ok(Number(await frame.evaluate((el) => el.style.getPropertyValue('--swipe'))) > 0)
    assert.deepEqual(await current(p), prior)
    await chat.evaluate((el) => {
      const event = new Event('touchend', { bubbles: true, cancelable: true })
      Object.defineProperties(event, {
        touches: { value: [] },
        changedTouches: { value: [{ identifier: 8, clientX: 260, clientY: 180 }] },
        timeStamp: { value: 125 },
      })
      el.dispatchEvent(event)
    })
    await gone(p.locator('.workspace.mobile-chat'))
    await gone(frame)
    // CHECK path-early-nav-back
    assert.equal(await current(p), null)
    assert.equal(await p.locator('.workspace').evaluate((el) => el.style.getPropertyValue('--swipe')), '')
    assert.equal(commandWrites.length, 0)
    await open()
    assert.equal(await input.inputValue(), '未发送的本页输入')
  }, compact))

for (const mobile of [false, true]) {
  test('the desktop preview folds and the full screen phone list stays expanded ' + mobile, () =>
    workbench(
      async ({ page: p, sessionRow, menu, lifecycleWrites }) => {
        const activate = (el) => (mobile ? el.tap() : el.click())
        await activate(sessionRow('示例窗口').locator('.thread-row'))
        const opener = button(p, '当前会话更多操作')
        await activate(opener)
        const group = menu.locator('.all-actions')
        const fold = group.locator('.menu-expand')
        const visible = () =>
          Promise.all(['重命名', '复制会话 ID', '永久删除'].map((name) => button(group, name).isVisible()))
        await group.waitFor()
        if (mobile) {
          await p.setViewportSize({ width: 320, height: 460 })
          await tick(p)
          await button(group, '永久删除').scrollIntoViewIfNeeded()
          assert.ok(await group.locator('.menu-grid').evaluate((el) => el.scrollTop > 0))
          assert.equal(await fold.count(), 0)
          assert.deepEqual(await visible(), [true, true, true])
          await button(group, '重命名').scrollIntoViewIfNeeded()
          assert.deepEqual(await visible(), [true, true, true])
        } else {
          for (const key of ['Enter', 'Space']) {
            // CHECK path-early-menu-fold
            assert.deepEqual(await visible(), [true, true, false])
            assert.equal(await fold.getAttribute('aria-expanded'), 'false')
            await fold.press(key)
            // CHECK path-early-menu-show
            assert.deepEqual(await visible(), [true, true, true])
            assert.equal(await fold.getAttribute('aria-expanded'), 'true')
            await fold.press(key)
            assert.deepEqual(await visible(), [true, true, false])
          }
        }
        assert.equal(await menu.locator('.menu-context h2').innerText(), '示例窗口')

        if (!mobile) return
        for (const method of ['button', 'edgeThenButton']) {
          if (method === 'button') await button(menu, '关闭会话管理').tap()
          else {
            await opener.tap()
            await menu.waitFor()
            await p.touchscreen.tap(3, 3)
            assert.ok(await menu.isVisible())
            await button(menu, '关闭会话管理').tap()
          }
          await gone(menu)
          await tick(p)
          // CHECK path-early-menu-exit
          assert.ok(await focused(opener))
          assert.equal((await current(p)).threadId, 'created-1')
          assert.equal(lifecycleWrites.length, 0)
        }
      },
      mobile ? compact : { holdVersions: () => true },
      (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('created-1', '示例窗口') }),
      { expectedRows: 4 },
    ),
  )
}

test('the inline phone delete prompt has no lifecycle effect before explicit confirmation', () =>
  workbench(
    async ({ page: p, sessionRow, lifecycleWrites }) => {
      const entry = sessionRow('示例窗口')
      await entry.locator('.row-more').tap()
      await button(entry, '删除').tap()
      const modal = p.getByRole('dialog', { name: '永久删除会话', exact: true })
      await modal.getByText(/不可撤销/).waitFor()
      // CHECK path-early-inline-delete
      assert.ok(await button(modal, '确认删除').isVisible())
      assert.deepEqual(lifecycleWrites, [])
      assert.equal(await p.locator('.workspace.mobile-chat').count(), 0)
      await button(modal, '取消').tap()
      await gone(modal)
      assert.ok(await entry.isVisible())
      assert.deepEqual(lifecycleWrites, [])
    },
    compact,
    (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('created-1', '示例窗口') }),
    { expectedRows: 4 },
  ))
