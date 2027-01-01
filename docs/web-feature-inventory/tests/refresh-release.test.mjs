import { test, assert, button, component, mount, patch, emitted } from './harness.mjs'
import { workbench, phone, gone } from './workbench.mjs'

test('the two desktop button groups dispatch pin and mute from Enter and Space, respecting archive eligibility', async (t) => {
  const p = await component(t)
  const props = {
    thread: { title: '样本', attached: true },
    environment: '样本',
    archived: false,
    mobile: false,
    actions: [],
    busy: false,
    pending: [],
    notice: '',
    error: '',
    canCopy: false,
    canInspect: false,
    settingsReady: true,
    settingsBusy: false,
    settingsError: '',
    muted: false,
    order: ['pin', 'mute'],
    favorites: ['pin', 'mute'],
    preferences: { pinned: false, busy: false, notice: '' },
  }
  await mount(p, 'workspace/SessionManagement.vue', props, ['pin', 'mute'])
  const expected = []
  for (const area of ['.all-actions', '.interactions']) {
    const group = p.locator('.session-menu-dialog ' + area)
    for (const archived of [false, true]) {
      for (const key of ['Enter', 'Space']) {
        for (const on of [false, true]) {
          await patch(p, { archived, muted: on, preferences: { ...props.preferences, pinned: on } })
          const pin = button(group, on ? '取消置顶' : '置顶会话')
          await pin.press(key)
          expected.push(['pin'])
          // CHECK refresh-menu-pin-key
          assert.deepEqual(await emitted(p), expected)
          const mute = button(group, '会话勿扰')
          if (archived) {
            // CHECK refresh-menu-hidden
            assert.equal(await mute.count(), 0)
          } else {
            assert.equal(await mute.getAttribute('aria-pressed'), String(on))
            await mute.press(key)
            expected.push(['mute'])
            // CHECK refresh-menu-mute-key
            assert.deepEqual(await emitted(p), expected)
          }
        }
      }
    }
  }
})
test('the same live notice leaves the mobile list while the drawer and other panels are open', async () => {
  let held = false
  await workbench(
    async ({ page: p, controls }) => {
      const inline = p.locator('.list-header .service-notice')
      const outside = p.locator('.workspace > .service-notice')
      const drawer = p.locator('.rail-drawer')
      held = controls.interruptRead = true
      controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
      await inline.waitFor()
      const node = await inline.elementHandle()
      const same = (where) =>
        node.evaluate((original, where) => document.querySelector(where) === original, where)
      await button(p, '展开导航侧栏').click()
      await drawer.waitFor()
      await outside.waitFor()
      // CHECK refresh-notice-drawer
      assert.ok(await same('.workspace > .service-notice'))
      await button(drawer, '会话列表').click()
      await gone(drawer)
      await inline.waitFor()
      assert.ok(await same('.list-header .service-notice'))
      await button(p, '展开导航侧栏').click()
      await button(drawer, '系统设置').click()
      await gone(drawer)
      await outside.waitFor()
      // CHECK refresh-notice-panel
      assert.ok(await same('.workspace > .service-notice'))
      assert.equal(await p.locator('.service-notice').count(), 1)
    },
    { ...phone, holdVersions: () => held },
  )
})

test('update, restart, network and recovery observe system motion and the local theme', async (t) => {
  const page = await component(t, { viewport: { width: 216, height: 300 } })
  await page.clock.install()
  await page.clock.pauseAt(new Date(Date.now() + 3000))
  await mount(page, 'app/ServiceNotice.vue', { issue: 'restart' })
  const notice = page.locator('.service-notice')
  const inspect = () =>
    notice.evaluate((el) => {
      const style = getComputedStyle(el),
        icon = getComputedStyle(el, '::before')
      return {
        motion: icon.animationName,
        width: icon.width,
        spans: el.querySelectorAll('span').length,
        pass: style.pointerEvents,
        role: el.getAttribute('role'),
        live: el.getAttribute('aria-live'),
        atomic: el.getAttribute('aria-atomic'),
        fits: el.scrollWidth <= el.clientWidth,
      }
    })
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  const base = {
    motion: 'scan-spin',
    width: '14px',
    spans: 2,
    pass: 'none',
    role: 'status',
    live: 'polite',
    atomic: 'true',
    fits: true,
  }
  // CHECK refresh-notice-motion
  assert.deepEqual(await inspect(), base)
  await patch(page, { issue: 'update' })
  assert.deepEqual(await inspect(), base)
  await patch(page, { issue: null })
  // CHECK refresh-notice-checkmark
  assert.deepEqual(await inspect(), { ...base, motion: 'none', width: '7px' })
  await patch(page, { issue: 'network' })
  await page.clock.runFor(700)
  assert.deepEqual(await inspect(), { ...base, spans: 1 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  // CHECK refresh-notice-reduced
  assert.deepEqual(await inspect(), { ...base, spans: 1, motion: 'none' })
})
