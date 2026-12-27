import { test, assert, button, active } from './harness.mjs'
import { workbench, phone, swipe, tick } from './workbench.mjs'

const desk = { holdVersions: () => true }
const handset = { ...phone, ...desk }
const historyIn = (p) => p.evaluate(() => history.state?.codexRcOpenSession)
const gone = (el) => el.waitFor({ state: 'detached' })

test('phone preview is inert, ignores reverse travel and cancellation, and releases background', () =>
  workbench(async ({ page: p, open, menu }) => {
    await p.emulateMedia({ reducedMotion: 'reduce' })
    await open()
    const heading = p.locator('.chat-header')
    const input = button(p, '当前会话更多操作')
    const activeGesture = p.locator('.workspace[data-swipe]')
    await swipe(heading, 260, -154, 0, 'hold')
    const preview = p.locator('.session-layers').filter({ has: p.locator('.session-menu-scrim') })
    await preview.waitFor({ state: 'attached' })
    // CHECK early-nav-preview
    assert.deepEqual(await preview.evaluate((el) => [el.inert, el.getAttribute('aria-hidden')]), [
      true,
      'true',
    ])
    assert.equal(await menu.count(), 0)
    await heading.evaluate((el) =>
      el.dispatchEvent(new Event('touchcancel', { bubbles: true, cancelable: true })),
    )
    await gone(preview)
    await gone(activeGesture)
    await swipe(heading, 260, -154, 0, 'hold')
    await heading.evaluate((el) => {
      const event = new Event('touchmove', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'touches', { value: [{ identifier: 8 }, { identifier: 9 }] })
      el.dispatchEvent(event)
    })
    // CHECK early-nav-multi
    await gone(preview)
    const rejected = async (target, x, dx) => {
      await swipe(target, x, dx)
      await tick(p)
      assert.equal(await menu.count(), 0)
      assert.equal(await activeGesture.count(), 0)
      assert.ok(await input.isVisible())
    }
    // CHECK early-nav-edge
    await rejected(heading, 23, 180)
    await rejected(heading, 367, -170)
    await rejected(input, 270, -170)
    await swipe(heading, 225, -180)
    await menu.waitFor()
    await swipe(menu, 225, -160)
    await tick(p)
    // CHECK early-nav-reverse
    assert.ok(await menu.isVisible())
    await swipe(menu, 100, 170)
    await gone(menu)
    await button(p, '返回会话列表').tap()
    // CHECK early-nav-back
    await gone(p.locator('.workspace.mobile-chat'))
    assert.equal(await historyIn(p), null)
  }, handset))

test('drawer accepts a right swipe from an eligible row, ignores opposite travel and protects its controls', () =>
  workbench(async ({ page: p, sessionRow }) => {
    await p.emulateMedia({ reducedMotion: 'reduce' })
    const entry = sessionRow('项目 A').locator('.thread-row')
    const drawer = p.locator('.rail-drawer')
    await swipe(entry, 23, 132)
    assert.equal(await drawer.count(), 0)
    await swipe(entry, 60, 132, 0, 'touchend', 900)
    // CHECK early-nav-list-slow
    assert.equal(await drawer.count(), 0)
    await swipe(entry, 32, 132)
    await drawer.waitFor()
    await swipe(drawer, 60, 150)
    await tick(p)
    // CHECK early-nav-drawer-direction
    assert.ok(await drawer.isVisible())
    await swipe(drawer.locator('select').first(), 200, -130)
    await tick(p)
    // CHECK early-nav-drawer-select
    assert.ok(await drawer.isVisible())
    await p.locator('.rail-scrim').tap({ position: { x: 380, y: 180 } })
    // CHECK early-nav-drawer-tap
    await gone(drawer)
    await active(button(p, '展开导航侧栏'))
  }, handset))

test('desktop account menu and panel navigation preserve return targets across actions', () =>
  workbench(async ({ page: p }) => {
    const trigger = button(p, /用户账户菜单$/)
    await trigger.click()
    await p.getByRole('menuitem', { name: '用户资料' }).click()
    await button(p, '关闭用户资料').click()
    await active(trigger)
    await button(p, '系统设置').click()
    const settings = p.getByRole('dialog', { name: '系统设置' })
    await settings.waitFor()
    await button(p, '连接管理').click()
    // CHECK early-nav-to-connections
    await gone(settings)
    const connections = p.getByRole('dialog', { name: '连接管理' })
    await connections.waitFor()
    await button(p, '会话列表').click()
    // CHECK early-nav-to-list
    await gone(connections)
    assert.equal(await p.locator('.sessions').evaluate((el) => el.inert), false)
  }, desk))

for (const status of [403, 404, 400]) {
  test('history locator rejection ' + status, () =>
    workbench(async ({ page: p, open, lifecycleWrites }) => {
      await button(p, /加载更多会话/).click()
      await open('历史项目')
      await p.route('**/api/v2/targets/**', (r) =>
        new URL(r.request().url()).searchParams.get('search') === 'older-id'
          ? r.fulfill({ status, json: { detail: 'fixture locator refusal' } })
          : r.fallback(),
      )
      const loaded = p.waitForResponse((r) => new URL(r.url()).searchParams.get('search') === 'older-id')
      await p.reload()
      await loaded
      await p.locator('.thread-row').first().waitFor()
      if (status === 400) {
        await tick(p)
        // CHECK early-nav-recoverable
        assert.equal((await historyIn(p)).threadId, 'older-id')
      } else {
        // CHECK early-nav-rejected
        await p.waitForFunction(() => !history.state?.codexRcOpenSession)
      }
      assert.equal(lifecycleWrites.length, 0)
      assert.equal(await p.locator('.chat-heading h2').textContent(), 'Codex RC')
    }, desk),
  )
}
